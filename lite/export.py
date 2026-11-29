"""자문서 내보내기: Markdown → .docx (표준 라이브러리 zipfile 로 최소 OOXML 생성) / .md / DB 백업."""
import re
import shutil
import sqlite3
import zipfile
from datetime import datetime
from xml.sax.saxutils import escape

from . import config, db

_CT = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
       '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
       '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
       '<Default Extension="xml" ContentType="application/xml"/>'
       '<Override PartName="/word/document.xml" '
       'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
_RELS = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
         '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
         '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
         'officeDocument" Target="word/document.xml"/></Relationships>')
_FONT = '<w:rFonts w:ascii="맑은 고딕" w:eastAsia="맑은 고딕" w:hAnsi="맑은 고딕"/>'


def _run(text, bold=False, size=None):
    rpr = _FONT + ("<w:b/>" if bold else "") + ('<w:sz w:val="%d"/>' % size if size else "")
    return '<w:r><w:rPr>%s</w:rPr><w:t xml:space="preserve">%s</w:t></w:r>' % (rpr, escape(text))


def _para(line):
    size, bold, indent = None, False, 0
    m = re.match(r"^(#{1,3})\s+(.*)", line)
    if m:
        size, bold, line = {1: 32, 2: 26, 3: 22}[len(m.group(1))], True, m.group(2)
    elif line.startswith(("- [ ] ", "- ")):
        line = ("☐ " + line[6:]) if line.startswith("- [ ] ") else ("• " + line[2:])
        indent = 300
    elif line.startswith("  - "):
        line, indent = "◦ " + line[4:], 600
    elif line.startswith("> "):
        line = line[2:]
    runs = []
    for i, part in enumerate(re.split(r"\*\*", line)):  # **굵게**
        if part:
            runs.append(_run(part, bold or i % 2 == 1, size))
    ppr = '<w:pPr><w:spacing w:after="80"/>%s</w:pPr>' % ('<w:ind w:left="%d"/>' % indent if indent else "")
    return "<w:p>%s%s</w:p>" % (ppr, "".join(runs))


def to_docx(markdown, path):
    body = "".join(_para(ln) for ln in markdown.splitlines())
    doc = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>%s'
           '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1440" w:right="1200" w:bottom="1440" '
           'w:left="1200"/></w:sectPr></w:body></w:document>' % body)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", _CT)
        z.writestr("_rels/.rels", _RELS)
        z.writestr("word/document.xml", doc)
    return path


def export_advice(advice_id, fmt="docx"):
    a = db.get_advice(advice_id)
    if not a:
        raise ValueError("자문이 없습니다")
    case = db.one("SELECT ai_answer FROM cases WHERE id=?", (a["case_id"],)) or {}
    if case.get("ai_answer"):  # Gemini 검토의견을 6항 앞에 끼워 넣는다
        extra = "## 5-1. 검토의견 (Gemini)\n\n" + case["ai_answer"].strip() + "\n\n"
        if "## 6. 대응방안" in a["body"]:
            a["body"] = a["body"].replace("## 6. 대응방안", extra + "## 6. 대응방안", 1)
        else:
            a["body"] += "\n\n" + extra
    config.ensure_dirs()
    name = re.sub(r'[\\/:*?"<>|\s]+', "_", a["title"])[:80]
    path = config.EXPORT_DIR / ("%s.%s" % (name, fmt))
    if fmt == "md":
        path.write_text(a["body"], encoding="utf-8")
    else:
        to_docx(a["body"], path)
    return path


def case_report(case_id):
    """건 검토기록(Word): 최종 대응방안 + Gemini 대화 기록 + 자료 목록."""
    c = db.get_case(case_id)
    if not c:
        raise ValueError("건이 없습니다")
    L = ["# %s" % c["title"], "",
         "- 구분: %s / 상태: %s / 기한: %s" % (c["kind"], c["status"], c["due_date"] or "-"),
         "- 사건자료: " + (", ".join(d["title"] for d in c["docs"]) or "없음"),
         "- 관련문서: " + (", ".join(d["title"] for d in c["related"]) or "없음"), "",
         "## 최종 대응방안", ""] + ((c.get("response") or "(미작성)").splitlines()) + [""]
    if c.get("memo"):
        L += ["## 담당자 메모", "", c["memo"], ""]
    L += ["## Gemini 대화 기록", ""]
    for i, x in enumerate(c.get("ai_log") or [], 1):
        L += ["### %d회 (%s)" % (i, x.get("at", "")), "**질문**"] + x.get("q", "").splitlines() + \
             ["", "**Gemini 답변**"] + x.get("a", "").splitlines() + [""]
    if not c.get("ai_log"):
        L.append("(기록 없음)")
    name = re.sub(r'[\\/:*?"<>|\s]+', "_", "%s_검토기록" % c["title"])[:80] + ".docx"
    config.ensure_dirs()
    return to_docx("\n".join(L), config.EXPORT_DIR / name)


def backup():
    """DB 온라인 백업(sqlite backup API) → data/backup/lite_YYYYmmdd_HHMM.sqlite3"""
    config.ensure_dirs()
    dst = config.BACKUP_DIR / ("lite_%s.sqlite3" % datetime.now().strftime("%Y%m%d_%H%M"))
    with sqlite3.connect(str(dst)) as out:
        db.conn().backup(out)
    olds = sorted(config.BACKUP_DIR.glob("lite_*.sqlite3"))[:-20]  # 최근 20개 보관
    for o in olds:
        o.unlink()
    return dst


def restore(src):
    shutil.copy2(src, config.DB_PATH)
