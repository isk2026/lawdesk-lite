"""규칙 기반 요약·구조 추출 (오프라인, 외부 전송 없음).

판결문·가처분 결정·소장·민원서에서
  사건번호 / 법원 / 당사자 / 날짜 / 금액 / 인용 조문 / 주문·청구취지 등 핵심 섹션 / 결과(인용·기각…)
  쟁점 분류(config/watch.json issues) / 핵심 문장 5개
를 뽑는다. 선택적으로 llm.py 가 켜져 있으면 이 결과 위에 LLM 요약을 덧붙인다.
"""
import re

from . import config
from .textutil import STOP

CASE_NO = re.compile(r"(?<![\d가-힣])((?:19|20)?\d{2}\s?[가-힣]{1,3}\s?\d{1,7})(?![\d])")
CASE_NO_OK = re.compile(r"(가합|가단|가소|나|다|카합|카단|카기|구합|구단|누|두|아|라|마|그|머|재|헌[가나다라마바사아]|"
                        r"행[가나]|고합|고단|노|도|구|부|재결|조|차|타)$")
COURT = re.compile(r"((?:대법원|헌법재판소|[가-힣]{2,6}(?:고등|지방|행정|가정|회생)법원(?:\s?[가-힣]{2,5}지원)?))")
DATE = re.compile(r"((?:19|20)\d{2})\s?[.\-년]\s?(\d{1,2})\s?[.\-월]\s?(\d{1,2})\s?일?")
MONEY = re.compile(r"(?:금\s?)?([\d,]{4,})\s?원")
ARTICLE = re.compile(r"((?:[가-힣·ㆍ\s]{2,40}?(?:법률|법|시행령|시행규칙|규칙|규정|기준|예규|요령|지침))\s?)?"
                     r"(제\s?\d+\s?조(?:의\s?\d+)?(?:\s?제\s?\d+\s?항)?(?:\s?제\s?\d+\s?호)?)")
PARTY = re.compile(r"(?m)^\s*(원\s?고|피\s?고|채\s?권\s?자|채\s?무\s?자|신\s?청\s?인|피\s?신\s?청\s?인|청\s?구\s?인|피\s?청\s?구\s?인|"
                   r"민\s?원\s?인|참\s?가\s?인)(?:\s*[:：]\s*|\s+)([^\n]{2,40})")
SECTIONS = ["주문", "신청취지", "청구취지", "결정요지", "판결요지", "판시사항", "청구원인", "신청이유", "이유",
            "결론", "민원내용", "민원 요지", "요청사항", "요구사항", "질의내용"]
CUES = ["따라서", "그러므로", "결국", "인정된다", "인정되지", "위법", "적법", "재량권", "일탈", "남용", "이유 있다",
        "이유 없다", "기각", "인용", "각하", "보전의 필요성", "피보전권리", "소명", "효력을 정지", "취소한다",
        "요청합니다", "바랍니다", "요구합니다", "부당", "이의"]
RESULT = [("일부인용", r"일부\s?인용|나머지\s?(?:신청|청구)을?\s?기각"), ("인용", r"인용한다|효력을\s?정지한다|취소한다|지급하라"),
          ("기각", r"기각한다"), ("각하", r"각하한다")]

DOC_TYPES = [
    ("가처분결정", r"(카합|카단|카기)|가처분|채권자.*채무자|효력정지|보전의\s?필요성"),
    ("판례", r"선고|판결|대법원|상고|항소|원심"),
    ("소장·신청서", r"청구취지|신청취지|소\s?장|가처분\s?신청서|청구원인"),
    ("입찰공고문", r"입찰\s?공고|공고번호|입찰참가\s?등록|개찰|입찰서\s?제출|낙찰자\s?결정\s?방법|추정가격"),
    ("적격심사기준", r"심사항목|배점|세부기준|입찰참가자격사전심사|제\s?\d+\s?조\s?\("),
    ("민원", r"민원|국민신문고|질의|회신|요청합니다|요청사항|바랍니다|이의\s?신청|부당하므로"),
]


def guess_category(text, filename=""):
    """분류별 신호 개수로 판정 (가장 많이 맞는 분류)."""
    head = filename + "\n" + text[:4000]
    best, score = "기타", 0
    for cat, pat in DOC_TYPES:
        n = len(re.findall(pat, head))
        if n > score:
            best, score = cat, n
    return best


def _sentences(text):
    text = re.sub(r"\s*\n\s*", "\n", text)
    parts = re.split(r"(?<=[다요음함됨])\.\s+|(?<=[.?!])\s+(?=[가-힣])|\n", text)
    return [p.strip(" -·") for p in parts if 15 <= len(p.strip()) <= 400]


def _sections(text):
    """'주문', '이유' 등 제목 줄 뒤의 본문을 다음 제목 전까지 잘라낸다."""
    lines = text.splitlines()
    heads = []
    for i, ln in enumerate(lines):
        s = re.sub(r"[\s\[\]【】<>〈〉:：0-9.ⅠⅡⅢⅣ가나다라]", "", ln)
        for name in SECTIONS:
            key = name.replace(" ", "")
            if s == key or (s.startswith(key) and len(s) <= len(key) + 2):
                heads.append((i, name))
                break
    out = {}
    for n, (i, name) in enumerate(heads):
        end = heads[n + 1][0] if n + 1 < len(heads) else len(lines)
        body = "\n".join(lines[i + 1:end]).strip()
        if body and name not in out:
            out[name] = body[:1200] + ("…" if len(body) > 1200 else "")
    return out


def classify_issues(text):
    """config/watch.json 의 issues(쟁점: [키워드…])로 점수화 → 상위 쟁점."""
    flat = re.sub(r"\s+", "", text)
    scored = []
    for issue, kws in config.issues().items():
        n = sum(flat.count(k.replace(" ", "")) for k in kws)
        if n:
            scored.append((issue, n))
    scored.sort(key=lambda x: -x[1])
    return [i for i, _ in scored[:4]]


def _norm_law(name):
    name = re.sub(r"\s+", " ", (name or "")).strip(" ·ㆍ")
    for short, full in sorted(config.aliases().items(), key=lambda x: -len(x[0])):
        if name == short or name.endswith(" " + short) or name.endswith(short) and len(name) - len(short) <= 2:
            return full
    return name


def cited_articles(text, limit=25):
    out, seen, last_law = [], set(), ""
    for m in ARTICLE.finditer(text):
        law = _norm_law(m.group(1)) if m.group(1) else ""
        if law in ("같은 법", "같은법", "동법", "법", "이 법"):
            law = last_law
        law = law or last_law
        art = re.sub(r"\s", "", m.group(2))
        if law:
            last_law = law
        key = (law, art)
        if key in seen:
            continue
        seen.add(key)
        out.append({"law": law, "article": art})
        if len(out) >= limit:
            break
    return out


def key_sentences(text, issues=(), n=5):
    kws = [k for i in issues for k in config.issues().get(i, [])]
    sents = _sentences(text)
    scored = []
    for idx, s in enumerate(sents):
        score = sum(2 for c in CUES if c in s) + sum(1.5 for k in kws if k in s)
        score += 1 if ARTICLE.search(s) else 0
        score += 0.8 if idx < 5 else 0
        if score > 0:
            scored.append((score, idx, s))
    top = sorted(scored, key=lambda x: -x[0])[:n]
    return [s for _, _, s in sorted(top, key=lambda x: x[1])]


def summarize(text, category=None):
    sec = _sections(text)
    case_nos = []
    for m in CASE_NO.finditer(text[:6000]):
        v = re.sub(r"\s", "", m.group(1))
        if CASE_NO_OK.search(re.sub(r"\d+$", "", v)) and v not in case_nos:
            case_nos.append(v)
    courts = list(dict.fromkeys(m.group(1) for m in COURT.finditer(text[:4000])))
    parties = []
    for m in PARTY.finditer(text[:4000]):
        role = re.sub(r"\s", "", m.group(1))
        who = re.split(r"\s{2,}|\(|소송대리인|대표", m.group(2))[0].strip(" :：")
        if who and (role, who) not in parties and len(parties) < 8:
            parties.append((role, who))
    dates = list(dict.fromkeys("%s-%02d-%02d" % (y, int(mo), int(d)) for y, mo, d in DATE.findall(text)
                               if 1 <= int(mo) <= 12 and 1 <= int(d) <= 31))
    amounts = list(dict.fromkeys(m.group(1) + "원" for m in MONEY.finditer(text)))[:6]
    result = ""
    tail = sec.get("주문", "") or text[:3000]
    for name, pat in RESULT:
        if re.search(pat, tail):
            result = name
            break
    issues = classify_issues(text)
    return {
        "category": category or guess_category(text),
        "case_nos": case_nos[:5], "courts": courts[:3],
        "parties": [{"role": r, "name": w} for r, w in parties],
        "dates": dates[:8], "amounts": amounts, "result": result,
        "issues": issues, "articles": cited_articles(text),
        "sections": {k: v for k, v in sec.items() if k in ("주문", "신청취지", "청구취지", "결정요지", "판결요지",
                                                           "판시사항", "결론", "민원내용", "민원 요지", "요청사항",
                                                           "요구사항", "질의내용")},
        "key_sentences": key_sentences(text, issues),
        "length": len(text),
    }


def summary_text(s):
    """요약 dict → 사람이 읽는 짧은 문단 (자문서·화면 공용)."""
    lines = []
    if s.get("case_nos") or s.get("courts"):
        lines.append("· 사건: %s %s" % (", ".join(s.get("courts", [])[:1]), ", ".join(s.get("case_nos", [])[:2])))
    if s.get("parties"):
        lines.append("· 당사자: " + ", ".join("%s %s" % (p["role"], p["name"]) for p in s["parties"][:4]))
    if s.get("result"):
        lines.append("· 결과: " + s["result"])
    if s.get("issues"):
        lines.append("· 쟁점: " + ", ".join(s["issues"]))
    for k, v in (s.get("sections") or {}).items():
        lines.append("· %s: %s" % (k, re.sub(r"\s+", " ", v)[:300]))
    if s.get("articles"):
        lines.append("· 인용 조문: " + ", ".join(("%s %s" % (a["law"], a["article"])).strip()
                                              for a in s["articles"][:8]))
    if s.get("key_sentences"):
        lines.append("· 핵심 문장:")
        lines += ["   - " + re.sub(r"\s+", " ", x)[:220] for x in s["key_sentences"]]
    if s.get("llm"):
        lines.append("· AI 요약: " + s["llm"])
    return "\n".join(lines)


# ------------------------------------------------------------------ 조각(chunk) 나누기
ART_HEAD = re.compile(r"^\s*(제\s?\d+\s?조(?:의\s?\d+)?\s*(?:\([^)]{1,40}\))?)")
NUM_HEAD = re.compile(r"^\s*((?:[0-9]{1,2}|[IVX]{1,4}|[ⅠⅡⅢⅣⅤⅥ]|[가-하])[.)]\s+\S.{0,40})$")
SCORE = re.compile(r"(\d+(?:\.\d+)?)\s?점")


def chunk(text, category, max_len=900):
    """적격심사기준·법규류는 '제N조'·번호 제목 단위로, 그 외는 문단 묶음 단위로 나눈다."""
    lines = [ln for ln in text.splitlines()]
    structured = category in ("적격심사기준",) or len([ln for ln in lines if ART_HEAD.match(ln)]) >= 3
    chunks, head, buf = [], "", []

    def flush():
        body = "\n".join(buf).strip()
        if body:
            while len(body) > max_len * 1.6:
                cut = body.rfind("\n", 0, max_len) if body.rfind("\n", 0, max_len) > max_len // 2 else max_len
                chunks.append((head, body[:cut].strip()))
                body = body[cut:].strip()
            chunks.append((head, body))

    for ln in lines:
        m = ART_HEAD.match(ln) or (NUM_HEAD.match(ln) if structured else None)
        if structured and m:
            flush()
            head, buf = m.group(1).strip(), [ln]
            continue
        buf.append(ln)
        if not structured and sum(len(x) for x in buf) >= max_len and not ln.strip():
            flush()
            head, buf = "", []
    flush()
    chunks = [(h or ("머리말" if structured else ""), b) for h, b in chunks]
    if not structured:  # 문단 조각에 순번 제목
        chunks = [(h or "부분 %d" % (i + 1), b) for i, (h, b) in enumerate(chunks)]
    return chunks or [("전문", text[:max_len])]


def criteria_items(text):
    """적격심사기준에서 배점이 있는 심사항목 줄을 뽑는다 (화면 표시용)."""
    items, head = [], ""
    for ln in text.splitlines():
        s = ln.strip()
        if not s:
            continue
        m = ART_HEAD.match(s) or NUM_HEAD.match(s)
        if m:
            head = m.group(1).strip()
        sc = SCORE.findall(s)
        if sc and len(s) <= 160:
            items.append({"section": head, "line": s, "points": sc[:3]})
    return items[:120]


def keywords_for(s, text):
    """근거 검색용 키워드: 쟁점 키워드 + 인용 조문 + 본문 고빈도 2글자."""
    from .textutil import top_bigrams
    kws = []
    for i in s.get("issues", []):
        kws += config.issues().get(i, [])[:6]
    kws += [t for t in top_bigrams(text, 20) if t not in STOP]
    return list(dict.fromkeys(kws))
