"""법령·판례 데이터: (1) 최신 피드 생성/반입  (2) 법령 조문 캐시 반입·조회.

공개정보만 다룬다. GitHub Actions(tools/update_feed.py)가 매일 site/feed.json, site/laws.json 을 만들고
각 PC는 온라인이면 URL 로 받아오고, 내부망이면 파일을 망연계로 반입해 적재한다.
"""
import json
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

from . import config, db
from .lawapi import LawApiError, LawClient, norm_date


def law_link(name):
    """API 없이도 항상 '현행' 법령으로 연결되는 국가법령정보센터 링크."""
    return "https://www.law.go.kr/법령/" + urllib.parse.quote(name.replace(" ", ""))


def admrul_link(name):
    return "https://www.law.go.kr/행정규칙/" + urllib.parse.quote(name.replace(" ", ""))


# ------------------------------------------------------------------ 피드 생성 (외부망·Actions)
def build_feed(client=None, days=120):
    """감시 법령의 최신 시행일·링크 + 키워드별 최근 판례 링크."""
    w = config.watch()
    items, errors = [], []
    for law in w.get("laws", []):
        name, target = law["name"], law.get("target", "law")
        item = {"kind": "법령", "title": name, "date": "", "group": law.get("group", ""),
                "link": law_link(name) if target == "law" else admrul_link(name), "meta": {}}
        if client:
            try:
                hit, tgt = client.find_law(name)
                if hit:
                    item["date"] = norm_date(hit.get("effective") or hit.get("promulgated"))
                    item["meta"] = {"공포일": norm_date(hit.get("promulgated")), "시행일": norm_date(hit.get("effective")),
                                    "소관": hit.get("ministry", ""), "구분": hit.get("kind", "")}
                    if target == "admrul" and hit.get("link"):  # 행정규칙은 일련번호 화면이 정확
                        item["link"] = hit["link"]
            except LawApiError as e:
                errors.append("%s: %s" % (name, e))
        items.append(item)
    if client:
        since = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
        seen = set()
        for kw in w.get("case_keywords", []):
            for target in ("prec", "expc"):
                try:
                    rows = client.search_cases(kw, target=target, display=20)
                except LawApiError as e:
                    errors.append("%s(%s): %s" % (kw, target, e))
                    continue
                for r in rows:
                    d = norm_date(r.get("decided"))
                    key = (r.get("case_no"), r.get("title"))
                    if not d or d < since or key in seen:
                        continue
                    seen.add(key)
                    items.append({"kind": r["kind"], "title": "%s %s %s" % (r.get("court", ""), r.get("case_no", ""),
                                                                           r.get("title", "")),
                                  "date": d, "link": r.get("link") or "", "group": kw,
                                  "meta": {"사건번호": r.get("case_no"), "법원": r.get("court"), "키워드": kw}})
    items.sort(key=lambda x: (x["kind"] != "법령", x["date"] or ""), reverse=False)
    return {"version": 1, "generated": datetime.now().strftime("%Y-%m-%d %H:%M"), "items": items, "errors": errors[:30]}


def build_laws_bundle(client):
    """핵심 법령(config/watch.json core_laws) 전 조문 번들."""
    out = {"version": 1, "generated": datetime.now().strftime("%Y-%m-%d %H:%M"), "laws": [], "errors": []}
    for name in config.watch().get("core_laws", []):
        try:
            hit, target = client.find_law(name)
            if not hit:
                out["errors"].append("%s: 찾지 못함" % name)
                continue
            law, arts = client.get_law(mst=hit["mst"], law_id=hit["law_id"], target=target)
            out["laws"].append({"name": law["name"] or hit["name"], "effective": norm_date(law["effective"]),
                                "link": hit.get("link") or (law_link(name) if target == "law" else admrul_link(name)),
                                "articles": arts})
        except LawApiError as e:
            out["errors"].append("%s: %s" % (name, e))
    return out


# ------------------------------------------------------------------ 반입 (PC)
def import_feed(data):
    items = data.get("items", []) if isinstance(data, dict) else data
    return db.save_feed([{"kind": i["kind"], "title": i["title"], "date": i.get("date", ""), "link": i.get("link", ""),
                          "meta": dict(i.get("meta", {}), group=i.get("group", ""))} for i in items])


def import_laws(data):
    n = 0
    for law in data.get("laws", []):
        for a in law.get("articles", []):
            db.upsert_law_article(law["name"], a["article_no"], a.get("title", ""), a.get("content", ""),
                                  law.get("effective", ""), law.get("link", ""), "번들 " + data.get("generated", ""))
            n += 1
    return n


def _fetch_json(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": "LawDeskLite/0.1"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def pull_online():
    """온라인 PC: GitHub Pages(또는 raw) 의 feed.json / laws.json 을 받아 적재."""
    s = config.settings()
    if not config.is_online(s):
        raise LawApiError("오프라인 모드 — 피드 파일을 반입하세요 (설정 화면 → 파일 반입).")
    base = (s.get("feed_base_url") or "").rstrip("/")
    if not base:
        raise LawApiError("settings.json 의 feed_base_url 이 비어 있습니다 (예: https://<계정>.github.io/<저장소>).")
    res = {"feed": 0, "laws": 0}
    res["feed"] = import_feed(_fetch_json(base + "/feed.json"))
    try:
        res["laws"] = import_laws(_fetch_json(base + "/laws.json", timeout=90))
    except Exception as e:  # noqa — laws.json 은 OC 미설정 시 없을 수 있음
        res["laws_error"] = str(e)
    return res


# ------------------------------------------------------------------ 근거 조문 확보 ("없으면 국가계약법령 검색 후 반영")
def ensure_articles(cited, log):
    """인용 조문이 로컬에 없으면 온라인일 때 법제처에서 가져와 캐시."""
    found = []
    client = None
    for c in cited:
        law, art = c.get("law"), c.get("article", "")
        no = art.replace("제", "").split("조")[0] + ("의" + art.split("의")[1].split("제")[0] if "조의" in art else "")
        if not law or not no:
            continue
        row = db.get_article(law, no)
        if not row and config.is_online():
            try:
                client = client or LawClient()
                r = client.fetch_article(law, no)
                if r.get("found"):
                    db.upsert_law_article(r["law"], r["article_no"], r["title"], r["content"], r.get("effective", ""),
                                          law_link(r["law"]), "법제처(실시간)")
                    row = db.get_article(r["law"], r["article_no"])
                    log.append("법제처 조회: %s 제%s조" % (r["law"], no))
            except LawApiError as e:
                log.append("법제처 조회 실패(%s 제%s조): %s" % (law, no, e))
                if "오프라인" in str(e) or "OC" in str(e):
                    break
        if row:
            found.append(row)
    return found


def ensure_core_laws(log):
    """로컬에 국가계약법령이 하나도 없고 온라인이면 핵심 법령 전체를 받아 캐시."""
    if db.one("SELECT COUNT(*) AS n FROM laws")["n"]:
        return 0
    if not config.is_online():
        log.append("법령 캐시 없음(오프라인 모드)")
        return 0
    if not config.settings().get("law_oc"):
        log.append("법제처 인증ID(OC) 미설정 — 설정에서 입력하면 국가계약법령·판례를 자동 검색해 반영합니다")
        return 0
    try:
        n = import_laws(build_laws_bundle(LawClient()))
        log.append("국가계약법령 %d개 조문을 법제처에서 받아 저장했습니다." % n)
        return n
    except LawApiError as e:
        log.append("법제처 법령 수집 실패: %s" % e)
        return 0
