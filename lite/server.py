"""웹서버 + REST API (http.server, 표준 라이브러리). 기본 127.0.0.1 바인딩 — 본인 PC에서만 접속.

실행: python -m lite.server [--port 8770] [--mode offline|online|auto]
"""
import argparse
import base64
import json
import os
import re
import traceback
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import __version__, advise, config, db, export, ingest, lawdata, llm
from .lawapi import LawApiError, LawClient

MAX_BODY = 40 * 1024 * 1024


def _json_load_bytes(b):
    return json.loads(b.decode("utf-8-sig"))


class API:
    """경로 → 함수. 각 함수는 (status, payload) 또는 payload 반환."""

    def __init__(self):
        self.routes = []
        r = self.add
        r("GET", r"/api/status", self.status)
        r("GET", r"/api/cases", self.cases)
        r("POST", r"/api/cases", lambda q, b: {"id": db.save_case(b)})
        r("GET", r"/api/cases/(\d+)", lambda q, b, i: db.get_case(int(i)) or (404, {"error": "없음"}))
        r("PUT", r"/api/cases/(\d+)", lambda q, b, i: {"id": db.save_case(b, int(i))})
        r("DELETE", r"/api/cases/(\d+)", lambda q, b, i: db.delete_case(int(i)) or {"ok": True})
        r("POST", r"/api/cases/(\d+)/advise", self.advise)
        r("POST", r"/api/cases/(\d+)/prompt", self.make_prompt)
        r("POST", r"/api/cases/(\d+)/link", lambda q, b, i: db.link_doc(int(i), int(b["doc_id"]), b.get("on", True))
          or {"ok": True})
        r("POST", r"/api/upload", self.upload)
        r("GET", r"/api/docs", self.docs)
        r("GET", r"/api/docs/(\d+)", lambda q, b, i: db.get_doc(int(i)) or (404, {"error": "없음"}))
        r("PUT", r"/api/docs/(\d+)", lambda q, b, i: db.update_doc(int(i), **b) or {"ok": True})
        r("DELETE", r"/api/docs/(\d+)", lambda q, b, i: db.delete_doc(int(i)) or {"ok": True})
        r("GET", r"/api/search", self.search)
        r("GET", r"/api/advices/(\d+)", lambda q, b, i: db.get_advice(int(i)) or (404, {"error": "없음"}))
        r("PUT", r"/api/advices/(\d+)", self.save_advice)
        r("DELETE", r"/api/advices/(\d+)", lambda q, b, i: db.delete_advice(int(i)) or {"ok": True})
        r("GET", r"/api/feed", lambda q, b: {"items": db.list_feed(200)})
        r("POST", r"/api/feed/pull", self.pull)
        r("POST", r"/api/import", self.import_file)
        r("GET", r"/api/laws", lambda q, b: {"laws": db.law_stats()})
        r("POST", r"/api/laws/fetch", self.fetch_laws)
        r("GET", r"/api/settings", self.get_settings)
        r("POST", r"/api/settings", self.set_settings)
        r("POST", r"/api/backup", lambda q, b: {"path": str(export.backup())})

    def add(self, method, pattern, fn):
        self.routes.append((method, re.compile("^" + pattern + "$"), fn))

    # ---------------------------------------------------------------- handlers
    def status(self, q, b):
        s = config.settings()
        return {"version": __version__, "org": s.get("org_name", ""), "mode": s["mode"], "online": config.is_online(s),
                "llm": llm.status(), "stats": db.stats(), "categories": ingest.CATEGORIES,
                "case_categories": ingest.CASE_CATEGORIES, "related_categories": ingest.RELATED_CATEGORIES,
                "gemini_urls": s.get("gemini_urls", {}),
                "issues": list(config.issues().keys()), "case_kinds": ["민원", "소송(피소)", "가처분", "자문요청"],
                "statuses": ["접수", "검토중", "대응완료", "종결"], "feed_base_url": s.get("feed_base_url", "")}

    def cases(self, q, b):
        return {"items": db.list_cases(q.get("status"))}

    def docs(self, q, b):
        cid = q.get("case_id")
        return {"items": db.list_docs(q.get("category") or None, int(cid) if cid else None)}

    def upload(self, q, b):
        """JSON: {filename, data(base64) | text, category, case_id, title, use_llm}"""
        data = base64.b64decode(b["data"]) if b.get("data") else b""
        cid = int(b["case_id"]) if b.get("case_id") else None
        return ingest.ingest(b.get("filename") or "붙여넣기.txt", data, b.get("category", ""), cid,
                             b.get("title", ""), False, b.get("text") if not data else None,
                             "관련" if b.get("role") == "관련" else "사건")

    def search(self, q, b):
        kinds = [k for k in (q.get("kinds") or "").split(",") if k]
        return {"items": db.search(q.get("q", ""), kinds=kinds or None, limit=int(q.get("limit", 30)),
                                   mode=q.get("mode", "and"))}

    def advise(self, q, b, i):
        return advise.build(int(i), use_llm=bool(b.get("use_llm")), online_lookup=b.get("online_lookup", True))

    def make_prompt(self, q, b, i):
        p = advise.simple_prompt(int(i))
        db.save_case({"ai_prompt": p}, int(i))
        return {"prompt": p}

    def save_advice(self, q, b, i):
        a = db.get_advice(int(i))
        db.save_advice(a["case_id"], b.get("title", a["title"]), b.get("body", a["body"]), a["basis"], a["engine"],
                       int(i))
        return {"ok": True}

    def pull(self, q, b):
        try:
            return lawdata.pull_online()
        except (LawApiError, OSError, ValueError) as e:
            return 400, {"error": str(e)}

    def import_file(self, q, b):
        """망연계로 반입한 feed.json / laws.json 적재 (내용으로 자동 판별)."""
        data = _json_load_bytes(base64.b64decode(b["data"]))
        res = {}
        if data.get("items") is not None:
            res["feed"] = lawdata.import_feed(data)
        if data.get("laws") is not None:
            res["laws"] = lawdata.import_laws(data)
        if not res:
            return 400, {"error": "feed.json 또는 laws.json 형식이 아닙니다."}
        return res

    def fetch_laws(self, q, b):
        try:
            bundle = lawdata.build_laws_bundle(LawClient())
            res = {"laws": lawdata.import_laws(bundle), "errors": bundle["errors"]}
            if b.get("with_feed"):
                res["feed"] = lawdata.import_feed(lawdata.build_feed(LawClient()))
            return res
        except LawApiError as e:
            return 400, {"error": str(e)}

    def get_settings(self, q, b):
        s = config.settings()
        s["law_oc"] = "●●●" if s.get("law_oc") else ""
        if s.get("llm", {}).get("api_key"):
            s["llm"]["api_key"] = "●●●"
        return s

    def set_settings(self, q, b):
        allowed = {k: v for k, v in b.items() if k in ("mode", "law_oc", "feed_base_url", "org_name", "llm",
                                                       "gemini_urls")}
        if allowed.get("law_oc") == "●●●":
            allowed.pop("law_oc")
        if isinstance(allowed.get("llm"), dict) and allowed["llm"].get("api_key") == "●●●":
            allowed["llm"].pop("api_key")
        if allowed.get("mode") and allowed["mode"] not in config.MODES:
            return 400, {"error": "mode 는 offline/online/auto"}
        config.save_settings(allowed)
        return {"ok": True}


API_ = API()


class Handler(BaseHTTPRequestHandler):
    server_version = "LawDeskLite/" + __version__

    def log_message(self, fmt, *args):  # 조용히 (오류만 출력)
        pass

    def _send(self, status, payload, ctype="application/json; charset=utf-8", headers=None):
        body = payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False, default=str).encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _host_ok(self):
        """DNS 리바인딩 방지: 공유 모드가 아니면 localhost 로 들어온 요청만 허용."""
        if config.settings().get("host", "127.0.0.1") != "127.0.0.1":
            return True
        host = (self.headers.get("Host") or "").split(":")[0]
        return host in ("127.0.0.1", "localhost")

    def _dispatch(self, method):
        if not self._host_ok():
            return self._send(403, {"error": "forbidden host"})
        url = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(url.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()}
        if method == "GET" and not path.startswith("/api/"):
            return self._static(path)
        m = re.match(r"^/api/cases/(\d+)/xlsx$", path)
        if m and method == "GET":
            try:
                name, data = advise.case_workbook(int(m.group(1)))
            except ValueError as e:
                return self._send(400, {"error": str(e)})
            return self._send(200, data, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                              {"Content-Disposition": "attachment; filename*=UTF-8''" + urllib.parse.quote(name)})
        m = re.match(r"^/api/cases/(\d+)/(materials|docx)$", path)
        if m and method == "GET":
            try:
                if m.group(2) == "materials":
                    name, data = advise.materials(int(m.group(1)))
                else:
                    p = export.case_report(int(m.group(1)))
                    name, data = p.name, p.read_bytes()
            except ValueError as e:
                return self._send(400, {"error": str(e)})
            return self._send(200, data, "application/octet-stream",
                              {"Content-Disposition": "attachment; filename*=UTF-8''" + urllib.parse.quote(name)})
        m = re.match(r"^/api/advices/(\d+)/export$", path)
        if m and method == "GET":
            try:
                p = export.export_advice(int(m.group(1)), q.get("fmt", "docx"))
            except ValueError as e:
                return self._send(404, {"error": str(e)})
            fname = urllib.parse.quote(p.name)
            return self._send(200, p.read_bytes(), "application/octet-stream",
                              {"Content-Disposition": "attachment; filename*=UTF-8''" + fname})
        body = {}
        if method in ("POST", "PUT"):
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_BODY:
                return self._send(413, {"error": "파일이 너무 큽니다(최대 약 30MB)."})
            if n:
                try:
                    body = _json_load_bytes(self.rfile.read(n))
                except ValueError:
                    return self._send(400, {"error": "JSON(UTF-8) 형식이 아닙니다."})
            # 다른 사이트에서 보낸 요청 차단 (CSRF): 같은 출처의 fetch 만 허용
            if self.headers.get("X-Requested-With") != "lite":
                return self._send(403, {"error": "bad origin"})
        for mth, rx, fn in API_.routes:
            mm = rx.match(path)
            if mth == method and mm:
                try:
                    res = fn(q, body, *mm.groups())
                except Exception as e:  # noqa
                    traceback.print_exc()
                    return self._send(500, {"error": "%s: %s" % (type(e).__name__, e)})
                if isinstance(res, tuple):
                    return self._send(res[0], res[1])
                return self._send(200, res if res is not None else {"ok": True})
        self._send(404, {"error": "not found"})

    def _static(self, path):
        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        f = (config.STATIC_DIR / rel).resolve()
        if config.STATIC_DIR.resolve() not in f.parents or not f.is_file():
            return self._send(404, {"error": "not found"})
        ctype = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
                 ".css": "text/css; charset=utf-8"}.get(f.suffix, "application/octet-stream")
        self._send(200, f.read_bytes(), ctype)

    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def do_PUT(self):
        self._dispatch("PUT")

    def do_DELETE(self):
        self._dispatch("DELETE")


def main():
    ap = argparse.ArgumentParser(description="LawDesk Lite 대시보드")
    ap.add_argument("--port", type=int)
    ap.add_argument("--mode", choices=config.MODES)
    a = ap.parse_args()
    if a.mode:
        os.environ["LITE_MODE"] = a.mode
    s = config.settings()
    db.conn()
    host, port = s.get("host", "127.0.0.1"), a.port or s.get("port", 8770)
    print("LawDesk Lite %s  http://localhost:%d  (모드: %s, DB: %s)" % (__version__, port, s["mode"], config.DB_PATH))
    print("종료: Ctrl+C")
    try:
        ThreadingHTTPServer((host, port), Handler).serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
