"""업로드 문서 개인정보 자동 마스킹 (개인정보 보호법 대응 1차 필터).

정규식 기반이므로 성명·주소 등은 걸러지지 않는다. 업로드 전 담당자 확인이 원칙이다.
사업자등록번호·법인등록번호는 개인정보가 아니고 업체 식별에 필요하므로 마스킹하지 않는다.
"""
import re

RULES = [
    ("주민등록번호", re.compile(r"(?<!\d)(\d{6})\s?-\s?([1-4]\d{6})(?!\d)"), r"\1-*******"),
    ("외국인등록번호", re.compile(r"(?<!\d)(\d{6})\s?-\s?([5-8]\d{6})(?!\d)"), r"\1-*******"),
    ("휴대전화", re.compile(r"(?<!\d)(01[016789])[-.\s]?(\d{3,4})[-.\s]?(\d{4})(?!\d)"), r"\1-****-\3"),
    ("전화번호", re.compile(r"(?<!\d)(0(?:2|[3-6]\d))[-.)\s]\s?(\d{3,4})[-.\s](\d{4})(?!\d)"), r"\1-****-\3"),
    ("이메일", re.compile(r"([A-Za-z0-9._%+-]{1,3})[A-Za-z0-9._%+-]*@([A-Za-z0-9.-]+\.[A-Za-z]{2,})"), r"\1***@\2"),
    ("계좌번호", re.compile(r"(?:계좌|입금|예금)[^\n\d]{0,10}(\d{2,6}-\d{2,6}-\d{2,8}(?:-\d{1,4})?)"), None),
]


def _mask_account(m):
    acc = m.group(1)
    return m.group(0).replace(acc, re.sub(r"\d", "*", acc[:-4]) + acc[-4:])


def mask(text):
    """반환: (마스킹된 텍스트, {유형: 건수})"""
    counts = {}
    for name, rx, repl in RULES:
        if repl is None:
            text, n = rx.subn(_mask_account, text)
        else:
            text, n = rx.subn(repl, text)
        if n:
            counts[name] = counts.get(name, 0) + n
    return text, counts
