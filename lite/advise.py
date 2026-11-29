"""건별 대응방안·자문 초안 조립.

근거 우선순위
  ① 내가 올린 판례·가처분 결정  ② 회사 적격심사기준·공고문  ③ 법령 조문 캐시
  ④ (①~③에 없으면) 온라인일 때 법제처에서 국가계약법령 조문·판례 검색 후 반영
  ⑤ 과거 자문(같은 쟁점) 재활용
LLM 이 켜져 있으면 '검토의견' 문단만 LLM 이 근거 범위 안에서 작성하고, 아니면 작성 틀을 채워 둔다.
"""
import re
from datetime import date

from . import config, db, lawdata, llm, summarize
from .lawapi import LawApiError, LawClient
from .textutil import terms_query


def _playbook():
    return config.load_json(config.CONFIG_DIR / "playbook.json", {}) or {}


def _clip(t, n=260):
    t = re.sub(r"\s+", " ", t or "").strip()
    return t[:n] + ("…" if len(t) > n else "")


def gather(case):
    """건에 붙은 자료를 합쳐 요약·키워드·인용조문을 만든다."""
    docs = [db.get_doc(d["id"]) for d in case["docs"]]
    text = "\n\n".join(d["text"] for d in docs)
    s = summarize.summarize(text) if text else {"issues": [], "articles": []}
    issues = list(dict.fromkeys((case.get("issues") or []) + s.get("issues", [])))
    s["issues"] = issues
    kws = summarize.keywords_for(s, text + " " + case.get("title", "") + " " + case.get("memo", ""))
    return docs, text, s, kws


def build(case_id, use_llm=False, online_lookup=True):
    case = db.get_case(case_id)
    if not case:
        raise ValueError("건이 없습니다")
    docs, text, s, kws = gather(case)
    log = []
    match = terms_query(kws[:30])
    basis = {"precedents": [], "criteria": [], "laws": [], "past": [], "external": []}
    if match:
        basis["precedents"] = db.search(match=match, kinds=["판례", "가처분결정"], limit=6, exclude_case=case_id)
        basis["criteria"] = db.search(match=match, kinds=["적격심사기준"], limit=6)
        basis["past"] = [p for p in db.search(match=match, kinds=["자문"], limit=5) if p.get("case_id") != case_id][:3]
    # 법령: 인용 조문 → 로컬 캐시 → (없으면) 법제처
    arts = lawdata.ensure_articles(s.get("articles", []), log) if online_lookup else []
    if online_lookup and (not basis["criteria"] or not basis["precedents"]):
        lawdata.ensure_core_laws(log)
    law_hits = db.search(match=match, kinds=["법령"], limit=6) if match else []
    seen = set()
    for a in arts:
        seen.add(a["id"])
        basis["laws"].append({"title": "%s 제%s조" % (a["law"], a["article_no"]), "heading": a["title"],
                              "body": a["content"], "link": a.get("link", ""), "cited": True})
    for h in law_hits:
        if h.get("law_id") not in seen:
            basis["laws"].append({"title": h["title"], "heading": h.get("heading", ""), "body": h["body"],
                                  "link": h.get("link", "")})
    basis["laws"] = basis["laws"][:8]
    # 내 판례 DB 에 없으면 → 법제처 판례 검색(링크만, 저장은 사용자가 선택)
    if online_lookup and not basis["precedents"] and config.is_online() and s.get("issues"):
        try:
            client = LawClient()
            for issue in s["issues"][:2]:
                q = (config.issues().get(issue) or [issue])[0]
                for r in client.search_cases(q, display=4):
                    basis["external"].append({"title": "%s %s %s" % (r["court"], r["case_no"], r["title"]),
                                              "date": r["decided"], "link": r["link"], "query": q})
            log.append("내 판례 DB에 관련 자료가 없어 법제처 판례 %d건을 검색했습니다." % len(basis["external"]))
        except LawApiError as e:
            log.append("법제처 판례 검색 생략: %s" % e)

    body = compose(case, docs, s, basis, use_llm, log)
    title = "%s 대응검토(%s)" % (case["title"], date.today().isoformat())
    slim = {k: [{kk: vv for kk, vv in x.items() if kk in ("title", "heading", "doc_id", "link", "category", "date")}
                for x in v] for k, v in basis.items()}
    engine = "규칙기반" + ("+LLM" if "[LLM]" in body else "")
    adv_id = db.save_advice(case_id, title, body, slim, engine)
    if case["status"] == "접수":
        db.save_case({"status": "검토중"}, case_id)
    return {"advice_id": adv_id, "title": title, "body": body, "basis": slim, "log": log}


def compose(case, docs, s, basis, use_llm, log):
    pb = _playbook()
    kind = case.get("kind", "민원")
    L = ["# %s" % case["title"], "",
         "- 구분: %s / 상태: %s / 상대방: %s" % (kind, case.get("status", ""), case.get("party") or "-"),
         "- 사건번호: %s %s / 기한: %s" % (case.get("court") or "", case.get("case_no") or "-", case.get("due_date") or "-"),
         "- 쟁점: %s" % (", ".join(s.get("issues", [])) or "(자동 분류 없음 — 직접 입력)"),
         "- 작성일: %s (초안 — 담당자 검토 전)" % date.today().isoformat(), ""]

    L += ["## 1. 사안 개요(제출 자료 요약)", ""]
    if not docs:
        L.append("※ 건에 첨부된 자료가 없습니다. 민원서·소장·신청서를 업로드하세요.")
    for d in docs:
        L += ["### [%s] %s" % (d["category"], d["title"]), summarize.summary_text(d["summary"]) or "(요약 없음)", ""]

    L += ["## 2. 쟁점", ""]
    for i in s.get("issues", []) or ["(쟁점 직접 기재)"]:
        L.append("- **%s**: %s" % (i, pb.get("issue_points", {}).get(i, "검토 포인트를 기재")))
    L.append("")

    L += ["## 3. 관련 규정", "", "### 3-1. 회사 적격심사기준·내부기준"]
    if basis["criteria"]:
        for c in basis["criteria"]:
            body = c["body"].strip()
            hd = c.get("heading") or ""
            body = body[len(hd):] if hd and body.startswith(hd) else body
            L.append("- [%s] %s — %s  (자료 #%s)" % (c["title"], c.get("heading", ""), _clip(body, 220) or "(제목만)", c["doc_id"]))
    else:
        L.append("- (관련 기준 미발견 — 적격심사기준·공고문을 '자료실'에 업로드하면 자동 매칭)")
    L += ["", "### 3-2. 법령"]
    if basis["laws"]:
        for a in basis["laws"]:
            L.append("- %s%s %s — %s" % ("★" if a.get("cited") else "", a["title"],
                                         "(%s)" % a["heading"] if a.get("heading") else "", _clip(a["body"], 260)))
        L.append("  (★ 제출자료에서 직접 인용된 조문. 현행 여부는 국가법령정보센터에서 최종 확인)")
    else:
        L.append("- (법령 캐시 없음 — 설정 화면에서 laws.json 반입 또는 온라인 모드에서 '법령 받기')")
    L.append("")

    L += ["## 4. 관련 판례·결정례", ""]
    if basis["precedents"]:
        for p in basis["precedents"]:
            sm = (db.get_doc(p["doc_id"]) or {}).get("summary", {})
            res = ("[%s] " % sm["result"]) if sm.get("result") else ""
            L.append("- %s**%s** (%s) — %s" % (res, p["title"], p["category"], _clip(p["body"], 220)))
    if basis["external"]:
        L.append("- 법제처 검색 결과(내 DB 미등록, 원문 확인 후 필요 시 업로드):")
        for e in basis["external"]:
            L.append("  - %s (%s) %s" % (e["title"], e["date"], e["link"]))
    if not basis["precedents"] and not basis["external"]:
        L.append("- (관련 판례 미발견 — 판례·가처분 결정문을 자료실에 업로드)")
    if basis["past"]:
        L += ["", "**과거 유사 자문**"] + ["- %s (건 #%s)" % (p["title"], p["case_id"]) for p in basis["past"]]
    L.append("")

    L += ["## 5. 검토의견", ""]
    opinion = ""
    if use_llm:
        try:
            opinion = llm.complete(_llm_prompt(case, docs, s, basis))
            L += ["[LLM] 아래는 AI 초안입니다. 근거 대조 후 사용하십시오.", "", opinion]
        except llm.LLMError as e:
            log.append("LLM 생략: %s" % e)
    if not opinion:
        L += ["- 사실관계: (제출자료 기준 확인된 사실 / 다툼 있는 사실 구분)",
              "- 당사 처분·조치의 근거: (3항 규정 중 적용 조항과 공고문 기재 내용 대조)",
              "- 상대방 주장의 타당성: (4항 판례의 판단기준 적용 — 유리/불리 요소)",
              "- 결론(안): 수용 / 일부 수용 / 불수용", ""]

    L += ["## 6. 대응방안", ""]
    for step in pb.get("by_kind", {}).get(kind, pb.get("by_kind", {}).get("민원", [])):
        L.append("- [ ] " + step)
    for i in s.get("issues", []):
        for step in pb.get("issue_actions", {}).get(i, []):
            L.append("- [ ] (%s) %s" % (i, step))
    L += ["", "## 7. 처리 로그", ""] + ["- " + x for x in log] + ["", "> 본 문서는 자동 조립된 초안입니다. 조문·판례는 원문 확인 후 인용하십시오."]
    return "\n".join(L)


def _llm_prompt(case, docs, s, basis):
    parts = ["[건] %s / 구분 %s / 쟁점 %s" % (case["title"], case.get("kind"), ", ".join(s.get("issues", [])))]
    for d in docs:
        parts.append("[제출자료 요약: %s]\n%s" % (d["category"], summarize.summary_text(d["summary"])))
    for c in basis["criteria"]:
        parts.append("[회사기준] %s %s\n%s" % (c["title"], c.get("heading", ""), _clip(c["body"], 800)))
    for a in basis["laws"]:
        parts.append("[법령] %s %s\n%s" % (a["title"], a.get("heading", ""), _clip(a["body"], 800)))
    for p in basis["precedents"]:
        parts.append("[판례] %s\n%s" % (p["title"], _clip(p["body"], 800)))
    parts.append("위 자료만 근거로 '검토의견'을 작성하세요. 형식: 사실관계 / 쟁점별 판단(근거 표시) / 결론(수용·일부수용·불수용) "
                 "/ 리스크. 1,500자 이내.")
    return "\n\n".join(parts)
