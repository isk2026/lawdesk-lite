"""건별 대응: 근거 매칭 → 대응방안 초안 → Gemini 프롬프트 → 엑셀 사례DB.

근거 우선순위
  ① 이 건에 올린 관련문서(입찰공고문·적격심사기준·판례·가처분결정·사례DB 엑셀)
  ② 자료실 전체(다른 건에 올렸던 관련문서 포함)
  ③ 법령: 인용 조문 → 로컬 캐시 → 없으면 법제처에서 국가계약법령 검색 후 반영
  ④ 내 판례 DB 에 없으면 법제처 판례 검색(링크)
  ⑤ 과거 자문·사례DB
LLM 은 회사 규정상 Chrome 의 Gemini 만 사용 → 앱은 '프롬프트'를 만들어 주고, 사용자가 붙여넣은 답변을 저장한다.
"""
import re
from datetime import date

from . import config, db, lawdata, summarize, xlsx
from .lawapi import LawApiError, LawClient
from .privacy import mask
from .textutil import terms_query

PRECEDENT = ["판례", "가처분결정"]
RULES = ["입찰공고문", "적격심사기준"]


def _playbook():
    return config.load_json(config.CONFIG_DIR / "playbook.json", {}) or {}


def _clip(t, n=260):
    t = re.sub(r"\s+", " ", t or "").strip()
    return t[:n] + ("…" if len(t) > n else "")


def case_docs(case):
    return [db.get_doc(d["id"]) for d in case["docs"]]


def gather(case):
    docs = case_docs(case)
    text = "\n\n".join(d["text"] for d in docs)
    s = summarize.summarize(text) if text else {"issues": [], "articles": []}
    s["issues"] = list(dict.fromkeys((case.get("issues") or []) + s.get("issues", [])))
    kws = summarize.keywords_for(s, text + " " + case.get("title", "") + " " + case.get("memo", ""))
    return docs, text, s, kws


def _merge(first, rest, limit):
    seen, out = set(), []
    for h in first + rest:
        key = h.get("chunk_id") or h.get("law_id") or h.get("advice_id")
        if key in seen:
            continue
        seen.add(key)
        out.append(h)
    return out[:limit]


def find_basis(case, s, kws, online_lookup=True):
    log = []
    match = terms_query(kws[:30])
    rel_ids = {d["id"] for d in case.get("related", [])}
    basis = {"precedents": [], "criteria": [], "laws": [], "past": [], "external": []}
    if match:
        def two(kinds, limit):
            mine = db.search(match=match, kinds=kinds, limit=limit, doc_ids=rel_ids) if rel_ids else []
            return _merge(mine, db.search(match=match, kinds=kinds, limit=limit, exclude_case=case["id"]), limit)
        basis["precedents"] = two(PRECEDENT, 6)
        basis["criteria"] = two(RULES, 8)
        basis["past"] = _merge(two(["사례DB"], 3),
                               [p for p in db.search(match=match, kinds=["자문"], limit=5) if p.get("case_id") != case["id"]],
                               4)
    # 이 건에 붙인 관련문서인데 키워드가 안 맞아 빠진 것도 최소 1조각은 보이게
    for d in case.get("related", []):
        bucket = "precedents" if d["category"] in PRECEDENT else "criteria" if d["category"] in RULES else "past"
        if not any(h.get("doc_id") == d["id"] for h in basis[bucket]):
            ch = db.one("SELECT id FROM chunks WHERE doc_id=? ORDER BY no LIMIT 1", (d["id"],))
            if ch:
                r = db._resolve("chunk:%d" % ch["id"])
                if r:
                    basis[bucket].append(r)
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
    if online_lookup and not basis["precedents"] and config.is_online() and s.get("issues") \
            and config.settings().get("law_oc"):
        try:
            client = LawClient()
            for issue in s["issues"][:2]:
                kw = (config.issues().get(issue) or [issue])[0]
                for r in client.search_cases(kw, display=4):
                    basis["external"].append({"title": "%s %s %s" % (r["court"], r["case_no"], r["title"]),
                                              "date": r["decided"], "link": r["link"], "query": kw})
            log.append("관련 판례가 없어 법제처 판례 %d건을 검색했습니다." % len(basis["external"]))
        except LawApiError as e:
            log.append("법제처 판례 검색 생략: %s" % e)
    return basis, log


def build(case_id, use_llm=False, online_lookup=True):
    case = db.get_case(case_id)
    if not case:
        raise ValueError("건이 없습니다")
    docs, text, s, kws = gather(case)
    basis, log = find_basis(case, s, kws, online_lookup)
    body = compose(case, docs, s, basis, log)
    title = "%s 대응검토(%s)" % (case["title"], date.today().isoformat())
    slim = {k: [{kk: vv for kk, vv in x.items() if kk in ("title", "heading", "doc_id", "link", "category", "date")}
                for x in v] for k, v in basis.items()}
    adv_id = db.save_advice(case_id, title, body, slim, "규칙기반")
    if case["status"] == "접수":
        db.save_case({"status": "검토중"}, case_id)
    return {"advice_id": adv_id, "title": title, "body": body, "basis": slim, "log": log}


def compose(case, docs, s, basis, log):
    pb = _playbook()
    kind = case.get("kind", "민원")
    L = ["# %s" % case["title"], "",
         "- 구분: %s / 상태: %s / 상대방: %s" % (kind, case.get("status", ""), case.get("party") or "-"),
         "- 사건번호: %s %s / 기한: %s" % (case.get("court") or "", case.get("case_no") or "-", case.get("due_date") or "-"),
         "- 쟁점: %s" % (", ".join(s.get("issues", [])) or "(자동 분류 없음 — 직접 입력)"),
         "- 작성일: %s (초안 — 담당자 검토 전)" % date.today().isoformat(), ""]
    L += ["## 1. 사안 개요(사건자료 요약)", ""]
    if not docs:
        L.append("※ 사건자료가 없습니다. ①단계에서 민원서·소장·신청서를 올리세요.")
    for d in docs:
        L += ["### [%s] %s" % (d["category"], d["title"]), summarize.summary_text(d["summary"]) or "(요약 없음)", ""]
    L += ["## 2. 쟁점", ""]
    for i in s.get("issues", []) or ["(쟁점 직접 기재)"]:
        L.append("- **%s**: %s" % (i, pb.get("issue_points", {}).get(i, "검토 포인트를 기재")))
    L += ["", "## 3. 관련 규정", "", "### 3-1. 입찰공고문·적격심사기준"]
    if basis["criteria"]:
        for c in basis["criteria"]:
            hd = c.get("heading") or ""
            body = c["body"].strip()
            body = body[len(hd):] if hd and body.startswith(hd) else body
            L.append("- [%s] %s — %s" % (c["title"], hd, _clip(body, 220) or "(제목만)"))
    else:
        L.append("- (관련 기준 미발견 — ②단계에서 입찰공고문·적격심사기준을 올리세요)")
    L += ["", "### 3-2. 법령"]
    if basis["laws"]:
        for a in basis["laws"]:
            L.append("- %s%s %s — %s" % ("★" if a.get("cited") else "", a["title"],
                                         "(%s)" % a["heading"] if a.get("heading") else "", _clip(a["body"], 260)))
        L.append("  (★ 사건자료에서 직접 인용된 조문. 현행 여부는 국가법령정보센터에서 최종 확인)")
    else:
        L.append("- (법령 캐시 없음 — 설정에서 '법령 받기')")
    L += ["", "## 4. 관련 판례·결정례", ""]
    for p in basis["precedents"]:
        sm = (db.get_doc(p["doc_id"]) or {}).get("summary", {})
        res = ("[%s] " % sm["result"]) if sm.get("result") else ""
        L.append("- %s**%s** (%s) — %s" % (res, p["title"], p["category"], _clip(p["body"], 220)))
    if basis["external"]:
        L.append("- 법제처 검색 결과(원문 확인 후 필요하면 ②단계에 업로드):")
        L += ["  - %s (%s) %s" % (e["title"], e["date"], e["link"]) for e in basis["external"]]
    if not basis["precedents"] and not basis["external"]:
        L.append("- (관련 판례 미발견 — ②단계에서 판례·가처분 결정문을 올리세요)")
    if basis["past"]:
        L += ["", "**과거 유사 사례·자문**"] + ["- %s %s — %s" % (p["title"], p.get("heading", ""), _clip(p["body"], 160))
                                          for p in basis["past"]]
    L += ["", "## 5. 검토의견", "",
          "- 사실관계: (확인된 사실 / 다툼 있는 사실 구분)",
          "- 당사 조치의 근거: (3항 중 적용 조항과 공고문 기재 내용 대조)",
          "- 상대방 주장의 타당성: (4항 판례의 판단기준 적용 — 유리/불리 요소)",
          "- 결론(안): 수용 / 일부 수용 / 불수용",
          "  ※ ③단계 'Gemini 검토의견'을 받으면 엑셀·Word 에 함께 저장됩니다.", "",
          "## 6. 대응방안", ""]
    for step in pb.get("by_kind", {}).get(kind, pb.get("by_kind", {}).get("민원", [])):
        L.append("- [ ] " + step)
    for i in s.get("issues", []):
        L += ["- [ ] (%s) %s" % (i, step) for step in pb.get("issue_actions", {}).get(i, [])]
    if log:
        L += ["", "## 7. 처리 로그", ""] + ["- " + x for x in log]
    L += ["", "> 자동 조립된 초안입니다. 조문·판례는 원문 확인 후 인용하십시오."]
    return "\n".join(L)


# ------------------------------------------------------------------ Gemini 프롬프트 (가명처리)
def _anonymize(text, parties):
    """당사자명을 역할 라벨로 바꾸고(예: 원고A), 남은 개인정보를 마스킹."""
    labels = {}
    for p in parties:
        name = p["name"].strip()
        if len(name) < 2 or name in labels:
            continue
        role = p["role"]
        n = sum(1 for v in labels.values() if v.startswith(role)) + 1
        labels[name] = "%s%s" % (role, "ABCDEFGHIJ"[min(n, 10) - 1])
    for name in sorted(labels, key=len, reverse=True):
        text = text.replace(name, labels[name])
    text = mask(text)[0]
    # 마스킹된 연락처·계좌 조각과 그것만 남은 줄은 외부 전송 전 아예 뺀다
    text = re.sub(r"(연락처|전화|휴대폰|이메일|계좌)\s*[:：]?\s*\S*\*+\S*", "", text)
    text = re.sub(r"\S*\*{3,}\S*", "", text)
    text = re.sub(r"(?m)^\s*-\s*$\n?", "", text)
    for lab in set(labels.values()):  # '민원인 민원인A' → '민원인A'
        text = re.sub(r"%s\s+%s" % (re.escape(re.sub(r"[A-J]$", "", lab)), re.escape(lab)), lab, text)
    return text


# ------------------------------------------------------------------ 간단 프롬프트 + Gemini 첨부 자료 파일
def _parties(case, docs):
    ps = [p for d in docs for p in (d.get("summary") or {}).get("parties", [])]
    if case.get("party"):
        ps.append({"role": "상대방", "name": case["party"]})
    return ps


def _all_docs(case):
    return ([("사건자료", db.get_doc(d["id"])) for d in case["docs"]] +
            [("관련문서", db.get_doc(d["id"])) for d in case["related"]])


def simple_prompt(case_id):
    """Gemini 대화창에 붙여넣을 짧은 프롬프트. 자료 본문은 '첨부 자료 파일'로 따로 올린다."""
    case = db.get_case(case_id)
    if not case:
        raise ValueError("건이 없습니다")
    items = _all_docs(case)
    L = ["너는 공기업 계약부서의 법무 검토를 돕는 조력자야. 첨부한 파일의 자료만 근거로 검토해줘.", "",
         "[건] %s (%s)%s" % (case["title"], case["kind"], " / 기한 %s" % case["due_date"] if case.get("due_date") else ""),
         "[첨부 자료] 파일 1개에 아래 자료가 순서대로 들어 있어"]
    L += ["%d. %s · %s · %s" % (i, role, d["category"], d["title"]) for i, (role, d) in enumerate(items, 1)] or ["(자료 없음)"]
    if case.get("memo"):
        L += ["[담당자 메모] " + case["memo"].strip()]
    L += ["", "[요청]",
          "1) 사건자료(민원·소장 등)의 주장과 요구사항을 요약해줘",
          "2) 관련문서(입찰공고문·적격심사기준·판례 등)에 비추어 쟁점별로 검토해줘 — 근거가 된 자료 번호와 조항을 표시",
          "3) 결론(수용 / 일부 수용 / 불수용)과 회신·대응 방안을 제시해줘",
          "자료에 없는 조문 번호·판례·사실은 만들지 말고 '추가 확인 필요'로 표시해줘. 한국어로 답해줘."]
    return _anonymize("\n".join(L), _parties(case, [d for _, d in items]))


def materials(case_id):
    """Gemini 대화창에 올릴 첨부 파일(.txt): 사건자료·관련문서 본문(개인정보 마스킹 + 당사자 가명처리)."""
    case = db.get_case(case_id)
    if not case:
        raise ValueError("건이 없습니다")
    items = _all_docs(case)
    if not items:
        raise ValueError("①·②단계에 올린 자료가 없습니다")
    L = ["[%s] Gemini 검토용 자료 — 개인정보 마스킹·당사자 가명처리본 (%s)" % (case["title"], date.today().isoformat()), ""]
    for i, (role, d) in enumerate(items, 1):
        L += ["=" * 60, "[자료 %d] %s · %s · %s" % (i, role, d["category"], d["title"]), "=" * 60, d["text"].strip(), ""]
    text = _anonymize("\n".join(L), _parties(case, [d for _, d in items]))
    name = re.sub(r'[\\/:*?"<>|\s]+', "_", "%s_Gemini첨부자료" % case["title"])[:80] + ".txt"
    return name, ("\ufeff" + text).encode("utf-8")


# ------------------------------------------------------------------ 엑셀 사례DB (1건 = 1파일, 단계별 시트)
def _sum_rows(docs):
    rows = [["분류", "제목(파일)", "사건번호", "법원", "당사자", "결과", "쟁점", "인용 조문", "주요 내용(주문·취지·요지)", "핵심 문장"]]
    for d in docs:
        s = d.get("summary") or {}
        rows.append([d["category"], "%s (%s)" % (d["title"], d.get("filename") or ""),
                     ", ".join(s.get("case_nos", [])), ", ".join(s.get("courts", [])),
                     ", ".join("%s %s" % (p["role"], p["name"]) for p in s.get("parties", [])),
                     s.get("result", ""), ", ".join(s.get("issues", [])),
                     ", ".join(("%s %s" % (a["law"], a["article"])).strip() for a in s.get("articles", [])),
                     "\n".join("[%s] %s" % (k, re.sub(r"\s+", " ", v)) for k, v in (s.get("sections") or {}).items()),
                     "\n".join("· " + re.sub(r"\s+", " ", x) for x in s.get("key_sentences", []))])
    return rows


def case_workbook(case_id):
    case = db.get_case(case_id)
    if not case:
        raise ValueError("건이 없습니다")
    docs = case_docs(case)
    related = [db.get_doc(d["id"]) for d in case["related"]]
    adv = db.get_advice(case["advices"][0]["id"]) if case["advices"] else None
    if not docs and not related and not case.get("ai_log") and not case.get("response"):
        raise ValueError("저장할 내용이 없습니다 — ①·②단계 자료나 Gemini 대화 기록을 먼저 넣으세요")
    overview = [["항목", "내용"],
                ["건명", case["title"]], ["구분", case["kind"]], ["상태", case["status"]],
                ["상대방", case["party"]], ["법원·사건번호", ("%s %s" % (case["court"], case["case_no"])).strip()],
                ["기한", case["due_date"]], ["쟁점", ", ".join(case["issues"])], ["메모", case["memo"]],
                ["사건자료", "%d건" % len(docs)], ["관련문서", "%d건" % len(related)],
                ["Gemini 대화", "%d회" % len(case.get("ai_log") or [])],
                ["저장일", date.today().isoformat()]]
    step3 = [["구분", "내용"], ["최종 대응방안", case.get("response") or "(미작성)"]]
    if adv:
        for sec in re.split(r"\n(?=## )", adv["body"]):
            lines = sec.strip().splitlines()
            if lines:
                step3.append([lines[0].lstrip("# ").strip(), "\n".join(lines[1:]).strip()])
    if adv:  # 자동 초안은 참고용으로 뒤에
        step3[2:] = [["(참고 초안) " + r[0], r[1]] for r in step3[2:]]
    talk = [["순번", "일시", "질문(프롬프트)", "Gemini 답변"]] + [[i, x.get("at", ""), x.get("q", ""), x.get("a", "")]
                                                         for i, x in enumerate(case.get("ai_log") or [], 1)]
    sheets = [("개요", overview), ("1_사건자료", _sum_rows(docs)), ("2_관련문서", _sum_rows(related)),
              ("3_대응방안", step3), ("4_Gemini대화", talk),
              ("_meta", [["key", "value"], ["format", "lawdesk-lite-casedb"], ["version", "1"], ["case_id", case_id]])]
    w = [14, 40, 16, 16, 24, 10, 20, 30, 60, 60]
    data = xlsx.write(sheets, {"개요": [18, 90], "3_대응방안": [24, 110], "4_Gemini대화": [6, 17, 60, 90], "1_사건자료": w, "2_관련문서": w})
    name = re.sub(r'[\\/:*?"<>|\s]+', "_", "%s_%s" % (case["title"], date.today().strftime("%Y%m%d")))[:80] + ".xlsx"
    return name, data
