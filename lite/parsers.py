"""업로드 문서 텍스트 추출.

표준 라이브러리만으로: txt / md / csv / json / html / docx / hwpx / xlsx(문자열)
선택 패키지가 있으면 추가 지원 (vendor/wheels 에 오프라인 wheel 반입 후 설치):
  - pdf : pypdf
  - hwp : olefile  (HWP 5.0 바이너리)
"""
import io
import re
import struct
import zipfile
import zlib
from xml.etree import ElementTree as ET

from .textutil import strip_html


class ParseError(Exception):
    pass


def _decode(data):
    for enc in ("utf-8-sig", "cp949", "euc-kr", "utf-16"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _xml_paragraph_text(xml_bytes, para_tag, text_tag):
    root = ET.fromstring(xml_bytes)
    lines = []
    for p in root.iter():
        if p.tag.endswith("}" + para_tag) or p.tag == para_tag:
            buf = []
            for t in p.iter():
                if (t.tag.endswith("}" + text_tag) or t.tag == text_tag) and t.text:
                    buf.append(t.text)
            line = "".join(buf).strip()
            if line:
                lines.append(line)
    return lines


def parse_docx(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        xml = z.read("word/document.xml")
    return "\n".join(_xml_paragraph_text(xml, "p", "t"))


def parse_hwpx(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = sorted(n for n in z.namelist() if re.match(r"Contents/section\d+\.xml", n))
        lines = []
        for n in names:
            lines.extend(_xml_paragraph_text(z.read(n), "p", "t"))
    # 중첩 문단(표 안 문단)으로 중복이 생길 수 있어 연속 중복 제거
    out = []
    for ln in lines:
        if not out or out[-1] != ln:
            out.append(ln)
    return "\n".join(out)


def parse_xlsx(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        if "xl/sharedStrings.xml" not in z.namelist():
            return ""
        root = ET.fromstring(z.read("xl/sharedStrings.xml"))
    vals = ["".join(t.text or "" for t in si.iter() if t.tag.endswith("}t")) for si in root if si.tag.endswith("}si")]
    return "\n".join(v for v in vals if v.strip())


def parse_pdf(data):
    try:
        from pypdf import PdfReader  # type: ignore
    except ImportError:
        raise ParseError("PDF 처리에는 pypdf 가 필요합니다. vendor/wheels 의 오프라인 설치 안내(README)를 참고하거나, "
                         "텍스트(.txt)/HWPX/DOCX 로 변환해 업로드하세요.")
    try:
        reader = PdfReader(io.BytesIO(data))
        text = "\n".join((pg.extract_text() or "") for pg in reader.pages)
    except Exception as e:  # noqa
        raise ParseError("PDF 를 읽을 수 없습니다(손상·암호화): %s" % e)
    if not text.strip():
        raise ParseError("PDF 에서 텍스트를 찾지 못했습니다(스캔 이미지 PDF). OCR 후 업로드하세요.")
    return text


# HWP 5.0: 제어문자 중 8 wchar(16byte)를 차지하는 확장/인라인 컨트롤
_HWP_LONG_CTRL = {1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 12, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23}


def _hwp_para_text(raw):
    chars, i, n = [], 0, len(raw) // 2
    while i < n:
        c = struct.unpack_from("<H", raw, i * 2)[0]
        if c < 32:
            if c in _HWP_LONG_CTRL:
                i += 8
                continue
            if c in (10, 13):
                chars.append("\n")
            i += 1
            continue
        chars.append(chr(c))
        i += 1
    return "".join(chars)


def parse_hwp(data):
    try:
        import olefile  # type: ignore
    except ImportError:
        raise ParseError("HWP(5.0) 처리에는 olefile 이 필요합니다. 한글에서 'HWPX' 또는 'PDF'로 저장해 업로드하거나 "
                         "vendor/wheels 로 olefile 을 반입·설치하세요.")
    ole = olefile.OleFileIO(io.BytesIO(data))
    header = ole.openstream("FileHeader").read()
    props = struct.unpack_from("<I", header, 36)[0]
    if props & 0x02:
        raise ParseError("암호가 설정된 HWP 문서입니다. 암호 해제 후 업로드하세요.")
    compressed = bool(props & 0x01)
    sections = sorted((e for e in ole.listdir() if len(e) == 2 and e[0] == "BodyText"),
                      key=lambda e: int(re.sub(r"\D", "", e[1]) or 0))
    out = []
    for sec in sections:
        buf = ole.openstream(sec).read()
        if compressed:
            buf = zlib.decompress(buf, -15)
        pos = 0
        while pos + 4 <= len(buf):
            h = struct.unpack_from("<I", buf, pos)[0]
            pos += 4
            tag, size = h & 0x3FF, (h >> 20) & 0xFFF
            if size == 0xFFF:
                size = struct.unpack_from("<I", buf, pos)[0]
                pos += 4
            if tag == 67:  # HWPTAG_PARA_TEXT
                t = _hwp_para_text(buf[pos:pos + size]).strip()
                if t:
                    out.append(t)
            pos += size
    return "\n".join(out)


def extract_text(filename, data):
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if ext in ("txt", "md", "csv", "tsv", "json", "log"):
        text = _decode(data)
    elif ext in ("html", "htm"):
        text = strip_html(_decode(data))
    elif ext == "docx":
        text = parse_docx(data)
    elif ext == "hwpx":
        text = parse_hwpx(data)
    elif ext == "xlsx":
        text = parse_xlsx(data)
    elif ext == "pdf":
        text = parse_pdf(data)
    elif ext == "hwp":
        text = parse_hwp(data)
    else:
        raise ParseError("지원하지 않는 형식입니다: .%s (지원: txt, md, csv, html, docx, hwpx, xlsx, pdf*, hwp*)" % ext)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()
