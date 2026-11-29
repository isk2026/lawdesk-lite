"""자료 업로드 처리: 텍스트 추출 → 개인정보 마스킹 → 요약 → 조각 나누기 → DB 저장."""
import re
from pathlib import Path

from . import config, db, llm, summarize, xlsx
from .parsers import ParseError, extract_text
from .privacy import mask

CATEGORIES = ["민원", "소장·신청서", "준비서면·의견서", "입찰공고문", "적격심사기준", "판례", "가처분결정", "사례DB", "기타"]
CASE_CATEGORIES = ["민원", "소장·신청서", "준비서면·의견서", "기타"]            # ① 사건자료
RELATED_CATEGORIES = ["입찰공고문", "적격심사기준", "판례", "가처분결정", "사례DB", "기타"]  # ② 관련문서


def _safe(name):
    return re.sub(r'[\\/:*?"<>|]+', "_", name)[:120]


def ingest(filename, data, category="", case_id=None, title="", use_llm=False, text=None, role="사건"):
    """role='사건': 이 건의 민원·소송자료(case_id 소속) / role='관련': 공유 자료(공고문·기준·판례·사례DB)를 건에 연결.
    반환: {"ok", "doc_id", "duplicate", "summary", ...}"""
    digest = db.sha(data if data else (text or "").encode("utf-8"))
    dup = db.find_doc_by_sha(digest)
    if dup:
        if case_id and role == "관련":
            db.link_doc(case_id, dup["id"])
        elif case_id and not dup["case_id"]:
            db.update_doc(dup["id"], case_id=case_id)
        return {"ok": True, "duplicate": True, "doc_id": dup["id"], "title": dup["title"], "category": dup["category"]}
    if data and filename.lower().endswith(".xlsx") and xlsx.is_case_db(data):
        category = "사례DB"
    if text is None:
        try:
            text = extract_text(filename, data)
        except ParseError as e:
            return {"ok": False, "error": str(e)}
    if not text.strip():
        return {"ok": False, "error": "텍스트가 없습니다(스캔 이미지일 수 있음)."}
    text, masked = mask(text)
    if category not in CATEGORIES:
        category = summarize.guess_category(text, filename)
        allowed = CASE_CATEGORIES if role == "사건" else RELATED_CATEGORIES
        if category not in allowed:  # 예: 상대방이 낸 가처분 신청서가 '가처분결정'으로 잡히는 경우
            category = {"판례": "소장·신청서", "가처분결정": "소장·신청서", "민원": "기타",
                        "소장·신청서": "판례"}.get(category, "기타")
    s = summarize.summarize(text, category)
    if category == "적격심사기준":
        s["criteria_items"] = summarize.criteria_items(text)
    if use_llm:
        try:
            s["llm"] = llm.summarize(text, category)
        except llm.LLMError as e:
            s["llm_error"] = str(e)
    path = ""
    if data:
        folder = config.FILES_DIR / ("case_%d" % case_id if case_id and role == "사건" else category)
        folder.mkdir(parents=True, exist_ok=True)
        p = folder / ("%s_%s" % (digest[:8], _safe(filename)))
        p.write_bytes(data)
        path = str(p.relative_to(config.DATA_DIR))
    title = title or Path(filename).stem
    own = case_id if role == "사건" else None
    doc_id = db.save_doc(category, title, filename, path, digest, text, s, masked,
                         summarize.chunk(text, category), own, role)
    if case_id and role == "관련":
        db.link_doc(case_id, doc_id)
    if own and s.get("issues"):  # 건의 쟁점 자동 보강
        c = db.get_case(case_id)
        merged = list(dict.fromkeys((c.get("issues") or []) + s["issues"]))[:6]
        upd = {"issues": merged}
        if not c.get("case_no") and s.get("case_nos"):
            upd["case_no"] = s["case_nos"][0]
        if not c.get("court") and s.get("courts"):
            upd["court"] = s["courts"][0]
        db.save_case(upd, case_id)
    return {"ok": True, "doc_id": doc_id, "category": category, "title": title, "summary": s, "masked": masked}
