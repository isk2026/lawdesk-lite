"""한국어 검색용 텍스트 처리 (FTS5 + 한글 2글자 겹침 색인).

"실적인정" -> "실적 적인 인정". 저장·검색 모두 tokens() 로 같은 방식으로 쪼개므로
띄어쓰기·조사 차이에 강하고 BM25 순위도 그대로 쓸 수 있다.
"""
import html
import re

_WS_HANGUL = re.compile(r"(?<=[가-힣])\s+(?=[가-힣])")
_RUN = re.compile(r"[가-힣]+|[A-Za-z0-9]+")
_TAG = re.compile(r"<[^>]+>")

STOP = {"있다", "없다", "하는", "하여", "한다", "것이", "으로", "에서", "에게", "이다", "하고", "되어", "또는",
        "그리", "리고", "있는", "없는", "따라", "라서", "대하", "하여", "경우", "같은", "이를", "위하", "하였",
        "였다", "있음", "니다", "습니", "합니", "입니", "하지", "않는", "에대", "대한"}


def strip_html(text):
    if not text:
        return ""
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    return html.unescape(_TAG.sub("", text)).strip()


def tokens(text):
    text = _WS_HANGUL.sub("", text or "")
    out = []
    for m in _RUN.finditer(text):
        w = m.group().lower()
        if w[0].isascii() or len(w) == 1:
            out.append(w)
        else:
            out.extend(w[i:i + 2] for i in range(len(w) - 1))
    return out


def index_text(text):
    return " ".join(tokens(text))


def _phrase(term):
    toks = tokens(term)
    return '"' + " ".join(toks) + '"' if toks else None


def match_query(query, mode="and"):
    """사용자 검색어 → FTS5 MATCH 식. 공백으로 나눈 각 단어는 구(phrase)."""
    terms, run = [], ""
    for t in re.findall(r'"[^"]+"|\S+', query or ""):  # '적 격 심 사' 처럼 한 글자씩 띄운 입력은 붙인다
        if len(t) == 1 and re.match(r"[가-힣]", t):
            run += t
            continue
        if run:
            terms.append(run)
            run = ""
        terms.append(t)
    if run:
        terms.append(run)
    parts = [p for p in (_phrase(t.strip('"')) for t in terms) if p]
    if not parts:
        return None
    return (" AND " if mode == "and" else " OR ").join(parts)


def terms_query(terms):
    """여러 키워드(구) 중 하나라도 맞으면 → OR 식."""
    parts = [p for p in (_phrase(t) for t in terms if t) if p]
    return " OR ".join(dict.fromkeys(parts)) if parts else None


def top_bigrams(text, limit=30):
    """본문에서 자주 나온 2글자 토큰 (유사자료 검색용)."""
    freq = {}
    for t in tokens(text):
        if len(t) != 2 or t in STOP or t.isdigit() or t.isascii():
            continue
        freq[t] = freq.get(t, 0) + 1
    return [t for t, _ in sorted(freq.items(), key=lambda x: -x[1])[:limit]]


def snippet(text, query, width=80):
    """검색어 주변 발췌 + <mark> 하이라이트 (HTML escape 처리)."""
    text = text or ""
    words = [w for w in re.findall(r"\S+", query or "") if w]
    pats = [r"\s*".join(re.escape(c) for c in w) for w in words]
    rx = re.compile("(" + "|".join(sorted(pats, key=len, reverse=True)) + ")", re.I) if pats else None
    start = 0
    if rx:
        m = rx.search(text)
        if m:
            start = max(0, m.start() - width)
    seg = text[start:start + width * 2 + 40]
    pre, suf = ("…" if start else ""), ("…" if start + len(seg) < len(text) else "")
    if not rx:
        return pre + html.escape(seg) + suf
    out, last = [], 0
    for m in rx.finditer(seg):
        out += [html.escape(seg[last:m.start()]), "<mark>" + html.escape(m.group()) + "</mark>"]
        last = m.end()
    out.append(html.escape(seg[last:]))
    return pre + "".join(out) + suf
