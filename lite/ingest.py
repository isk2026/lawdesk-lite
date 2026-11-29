"""자료 업로드 처리: 텍스트 추출 → 개인정보 마스킹 → 요약 → 조각 나누기 → DB 저장."""
import re
from pathlib import Path

from . import config, db, llm, summarize
from .parsers import ParseError, extract_text
from .privacy import mask

CATEGORIES = ["판례", "가처분결정", "적격심사기준", "민원", "소장·신청서", "준비서면·의견서", "기타"]
CASE_CATEGORIES = {"민원", "소장·신청서", "준비서면·의견서", "기타"}  # 건에 붙는 자료


def _safe(name):
    return re.sub(r'[\\/:*?"<>|]+', "_", name)[:120]


def ingest(filename, data, category="", case_id=None, title="", use_llm=False, text=None):
    """반환: {"ok", "doc_id", "duplicate", "summary", ...}"""
    digest = db.sha(data if data else (text or "").encode("utf-8"))
    dup = db.find_doc_by_sha(digest)
    if dup:
        if case_id and not dup["case_id"]:
            db.update_doc(dup["id"], case_id=case_id)
        return {"ok": True, "duplicate": True, "doc_id": dup["id"], "title": dup["title"], "category": dup["category"]}
    if text is None:
        try:
            text = extract_text(filename, data)
        except ParseError as e:
            return {"ok": False, "error": str(e)}
    if not text.strip():
        return {"ok": False, "error": "텍스트가 없습니다(스캔 이미지일 수 있음)."}
    text, masked = mask(text)
    category = category if category in CATEGORIES else summarize.guess_category(text, filename)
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
        folder = config.FILES_DIR / ("case_%d" % case_id if case_id else category)
        folder.mkdir(parents=True, exist_ok=True)
        p = folder / ("%s_%s" % (digest[:8], _safe(filename)))
        p.write_bytes(data)
        path = str(p.relative_to(config.DATA_DIR))
    title = title or Path(filename).stem
    doc_id = db.save_doc(category, title, filename, path, digest, text, s, masked,
                         summarize.chunk(text, category), case_id)
    if case_id and s.get("issues"):  # 건의 쟁점 자동 보강
        c = db.get_case(case_id)
        merged = list(dict.fromkeys((c.get("issues") or []) + s["issues"]))[:6]
        upd = {"issues": merged}
        if not c.get("case_no") and s.get("case_nos"):
            upd["case_no"] = s["case_nos"][0]
        if not c.get("court") and s.get("courts"):
            upd["court"] = s["courts"][0]
        db.save_case(upd, case_id)
    return {"ok": True, "doc_id": doc_id, "category": category, "title": title, "summary": s, "masked": masked}
