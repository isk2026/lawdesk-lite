"""[GitHub Actions / 외부망 PC] 공개 법령·판례 피드 생성 → site/ (GitHub Pages 로 배포).

  site/feed.json   감시 법령 링크·시행일 + 최근 판례·해석례 링크
  site/laws.json   핵심 국가계약법령 전 조문 (근거 매칭용, 내부망 반입용)
  site/index.html  피드 열람 페이지 (누구나 볼 수 있는 공개정보만)

LAW_OC 환경변수(법제처 Open API 인증ID)가 없으면 링크만 있는 피드를 만든다.
회사 자료·민원·소송 자료는 절대 이 경로에 들어가지 않는다.
"""
import html
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("LITE_MODE", "online")

from lite import lawdata  # noqa: E402
from lite.lawapi import LawApiError, LawClient  # noqa: E402

SITE = ROOT / "site"


def page(feed):
    rows = []
    for it in feed["items"]:
        m = it.get("meta", {})
        rows.append("<tr><td>%s</td><td>%s</td><td><a href=\"%s\" target=\"_blank\" rel=\"noopener\">%s</a></td><td>%s</td></tr>" % (
            html.escape(it["kind"]), html.escape(it.get("group", "")), html.escape(it.get("link", "")),
            html.escape(it["title"]), html.escape(m.get("시행일") or it.get("date", ""))))
    return """<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>계약 법령·판례 피드</title><style>body{font-family:"맑은 고딕",sans-serif;max-width:1100px;margin:24px auto;padding:0 16px;color:#1d2330}
table{border-collapse:collapse;width:100%%}td,th{border-bottom:1px solid #e3e6eb;padding:6px 8px;text-align:left;font-size:14px}
th{color:#667085}a{color:#1f4fa8}small{color:#667085}</style></head><body>
<h1>국가계약 법령·판례 피드</h1><p><a href="app/" style="font-size:16px"><b>▶ LawDesk Lite 웹앱 열기</b></a> <small>(자료는 각 PC의 Chrome 안에만 저장)</small></p><small>갱신 %s · 출처: 국가법령정보센터(법제처) · 데이터: <a href="feed.json">feed.json</a> / <a href="laws.json">laws.json</a></small>
<table><tr><th>구분</th><th>분류</th><th>제목</th><th>시행일/선고일</th></tr>%s</table></body></html>""" % (
        html.escape(feed["generated"]), "".join(rows))


def main():
    SITE.mkdir(exist_ok=True)
    client = None
    if os.environ.get("LAW_OC"):
        try:
            client = LawClient()
        except LawApiError as e:
            print("법제처 클라이언트 생성 실패:", e)
    else:
        print("LAW_OC 미설정 → 링크만 있는 피드를 생성합니다.")
    feed = lawdata.build_feed(client)
    (SITE / "feed.json").write_text(json.dumps(feed, ensure_ascii=False, indent=1), encoding="utf-8")
    (SITE / "index.html").write_text(page(feed), encoding="utf-8")
    print("feed.json: %d건, 오류 %d" % (len(feed["items"]), len(feed["errors"])))
    for e in feed["errors"][:10]:
        print("  -", e)
    if client:
        laws = lawdata.build_laws_bundle(client)
        if laws["laws"]:
            (SITE / "laws.json").write_text(json.dumps(laws, ensure_ascii=False), encoding="utf-8")
        print("laws.json: %d개 법령, %d조, 오류 %s" % (len(laws["laws"]), sum(len(l["articles"]) for l in laws["laws"]),
                                                laws["errors"]))


if __name__ == "__main__":
    main()
