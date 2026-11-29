"""최소 XLSX 쓰기/읽기 (표준 라이브러리 zipfile + XML).

write(sheets)  : [(시트명, [[셀, ...], ...]), ...] → xlsx bytes. 첫 행은 머리글(굵게·배경), 긴 글은 줄바꿈.
read(data)     : xlsx bytes → [(시트명, [[셀...]...])]  (공유문자열·인라인문자열·숫자 모두)
"""
import io
import re
import zipfile
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
MAX_CELL = 32000  # 엑셀 셀 최대 32,767자
_BAD = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _col(n):
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def _cell(ref, v, style):
    if v is None or v == "":
        return '<c r="%s" s="%d"/>' % (ref, style)
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return '<c r="%s" s="%d"><v>%s</v></c>' % (ref, style, v)
    t = _BAD.sub("", str(v))
    if len(t) > MAX_CELL:
        t = t[:MAX_CELL] + "…(이하 생략)"
    return '<c r="%s" s="%d" t="inlineStr"><is><t xml:space="preserve">%s</t></is></c>' % (ref, style, escape(t))


def _sheet(rows, widths=None):
    ncol = max((len(r) for r in rows), default=1)
    widths = widths or [18] + [60] * (ncol - 1)
    cols = "".join('<col min="%d" max="%d" width="%d" customWidth="1"/>' % (i + 1, i + 1, w)
                   for i, w in enumerate(widths[:ncol]))
    out = []
    for ri, row in enumerate(rows, 1):
        style = 1 if ri == 1 else 2
        out.append('<row r="%d">%s</row>' % (ri, "".join(_cell("%s%d" % (_col(ci), ri), v, style)
                                                       for ci, v in enumerate(row, 1))))
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="%s">'
            '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" '
            'state="frozen"/></sheetView></sheetViews><cols>%s</cols><sheetData>%s</sheetData></worksheet>'
            % (NS, cols, "".join(out)))


_STYLES = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><styleSheet xmlns="%s">'
           '<fonts count="2"><font><sz val="10"/><name val="맑은 고딕"/></font>'
           '<font><b/><sz val="10"/><name val="맑은 고딕"/></font></fonts>'
           '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
           '<fill><patternFill patternType="solid"><fgColor rgb="FFDCE6F7"/></patternFill></fill></fills>'
           '<borders count="2"><border/><border><left style="thin"><color rgb="FFC9CED6"/></left>'
           '<right style="thin"><color rgb="FFC9CED6"/></right><top style="thin"><color rgb="FFC9CED6"/></top>'
           '<bottom style="thin"><color rgb="FFC9CED6"/></bottom></border></borders>'
           '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
           '<cellXfs count="3"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
           '<xf numFmtId="0" fontId="1" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1">'
           '<alignment vertical="center" wrapText="1"/></xf>'
           '<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>'
           '</cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>' % NS)


def write(sheets, widths=None):
    """sheets: [(name, rows)], widths: {name: [폭...]}"""
    widths = widths or {}
    buf = io.BytesIO()
    names = [re.sub(r"[\[\]:*?/\\]", "_", n)[:31] for n, _ in sheets]
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                   '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
                   + "".join('<Override PartName="/xl/worksheets/sheet%d.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' % (i + 1)
                             for i in range(len(sheets))) + "</Types>")
        z.writestr("_rels/.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr("xl/workbook.xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="%s" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>%s</sheets></workbook>'
                   % (NS, "".join('<sheet name="%s" sheetId="%d" %sr:id="rId%d"/>' % (escape(n), i + 1, 'state="hidden" ' if n.startswith("_") else "", i + 1)
                                  for i, n in enumerate(names))))
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   + "".join('<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet%d.xml"/>' % (i + 1, i + 1)
                             for i in range(len(sheets)))
                   + '<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>' % (len(sheets) + 1))
        z.writestr("xl/styles.xml", _STYLES)
        for i, (n, rows) in enumerate(sheets):
            z.writestr("xl/worksheets/sheet%d.xml" % (i + 1), _sheet(rows, widths.get(n)))
    return buf.getvalue()


def _q(tag):
    return "{%s}%s" % (NS, tag)


def read(data):
    """모든 시트를 [(이름, 행 목록)] 으로. 엑셀에서 다시 저장한 파일(공유문자열)도 읽는다."""
    out = []
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = z.namelist()
        shared = []
        if "xl/sharedStrings.xml" in names:
            root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            shared = ["".join(t.text or "" for t in si.iter(_q("t"))) for si in root.iter(_q("si"))]
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        target = {r.get("Id"): r.get("Target") for r in rels}
        rid = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
        for sh in wb.iter(_q("sheet")):
            path = target.get(sh.get(rid), "")
            path = path.lstrip("/") if path.startswith("/") else "xl/" + path
            if path not in names:
                continue
            rows = []
            for row in ET.fromstring(z.read(path)).iter(_q("row")):
                cells = {}
                for c in row.iter(_q("c")):
                    ref = re.match(r"([A-Z]+)", c.get("r", "A")).group(1)
                    idx = sum((ord(ch) - 64) * 26 ** i for i, ch in enumerate(reversed(ref))) - 1
                    t = c.get("t")
                    if t == "inlineStr":
                        v = "".join(x.text or "" for x in c.iter(_q("t")))
                    else:
                        ve = c.find(_q("v"))
                        v = ve.text if ve is not None else ""
                        if t == "s" and v:
                            v = shared[int(v)]
                    cells[idx] = v or ""
                if cells:
                    rows.append([cells.get(i, "") for i in range(max(cells) + 1)])
            out.append((sh.get("name"), rows))
    return out


def to_text(data):
    """시트 → 검색·요약용 텍스트. '항목 | 내용' 줄로 펼친다."""
    lines = []
    for name, rows in read(data):
        if name.startswith("_"):
            continue
        lines.append("[%s]" % name)
        for r in rows:
            vals = [str(v).strip() for v in r if str(v).strip()]
            if vals:
                lines.append(" | ".join(vals))
        lines.append("")
    return "\n".join(lines).strip()


def is_case_db(data):
    try:
        return any(n == "_meta" for n, _ in read(data))
    except Exception:  # noqa
        return False
