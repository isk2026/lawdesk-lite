"""LawDesk Lite MCP 서버 (stdio JSON-RPC, 표준 라이브러리만).

Claude Code 에서 로컬 DB(마스킹 저장본)와 법제처 Open API 를 도구로 사용한다. 등록: .mcp.json
※ Claude Code 는 외부 서비스이므로 외부망 PC에서만, 그리고 민원·소송 원문 대신 요약·공개자료 위주로 사용할 것.
"""
import json
import os
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("LITE_MODE", "online")

from lite import advise, db, lawdata  # noqa: E402
from lite.lawapi import LawClient  # noqa: E402

TOOLS = [
    {"name": "search_local", "description": "LawDesk Lite 로컬 DB 통합검색. kinds(쉼표): 판례,가처분결정,적격심사기준,법령,자문,민원,소장·신청서",
     "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}, "kinds": {"type": "string", "default": ""},
                                                      "n": {"type": "integer", "default": 10}}, "required": ["query"]}},
    {"name": "list_cases", "description": "등록된 건(민원·소송·가처분) 목록",
     "inputSchema": {"type": "object", "properties": {"status": {"type": "string"}}}},
    {"name": "get_case", "description": "건 상세: 첨부자료 요약(마스킹본), 쟁점, 기한, 생성된 자문 목록",
     "inputSchema": {"type": "object", "properties": {"case_id": {"type": "integer"}}, "required": ["case_id"]}},
    {"name": "get_doc", "description": "자료 원문(마스킹본)과 요약", "inputSchema": {
        "type": "object", "properties": {"doc_id": {"type": "integer"}, "max_chars": {"type": "integer", "default": 20000}},
        "required": ["doc_id"]}},
    {"name": "build_advice", "description": "건의 대응방안·자문 초안을 규칙기반으로 조립해 DB에 저장하고 본문 반환",
     "inputSchema": {"type": "object", "properties": {"case_id": {"type": "integer"}}, "required": ["case_id"]}},
    {"name": "save_advice", "description": "다듬은 자문 본문(Markdown)을 건에 저장 (DB 축적)",
     "inputSchema": {"type": "object", "properties": {"case_id": {"type": "integer"}, "title": {"type": "string"},
                                                      "body": {"type": "string"}}, "required": ["case_id", "title", "body"]}},
    {"name": "get_article", "description": "법령 조문: 로컬 캐시 → 없으면 법제처. 예 law='국가를 당사자로 하는 계약에 관한 법률 시행령', article='76'",
     "inputSchema": {"type": "object", "properties": {"law": {"type": "string"}, "article": {"type": "string"}},
                     "required": ["law", "article"]}},
    {"name": "search_precedents", "description": "법제처 판례(prec)/법령해석례(expc) 키워드 검색 (LAW_OC 필요)",
     "inputSchema": {"type": "object", "properties": {"query": {"type": "string"},
                                                      "target": {"type": "string", "enum": ["prec", "expc"], "default": "prec"},
                                                      "n": {"type": "integer", "default": 10}}, "required": ["query"]}},
    {"name": "get_precedent", "description": "법제처 판례 본문(판시사항·판결요지·참조조문). search_precedents 의 src_id",
     "inputSchema": {"type": "object", "properties": {"src_id": {"type": "string"},
                                                      "target": {"type": "string", "default": "prec"}}, "required": ["src_id"]}},
]


def call(name, a):
    if name == "search_local":
        kinds = [k for k in (a.get("kinds") or "").split(",") if k] or None
        return [{k: h.get(k) for k in ("label", "title", "heading", "doc_id", "case_id", "link")} | {"text": h["body"][:600]}
                for h in db.search(a["query"], kinds=kinds, limit=int(a.get("n", 10)))]
    if name == "list_cases":
        return db.list_cases(a.get("status"))
    if name == "get_case":
        return db.get_case(int(a["case_id"]))
    if name == "get_doc":
        d = db.get_doc(int(a["doc_id"]))
        if d:
            d["text"] = d["text"][:int(a.get("max_chars", 20000))]
        return d
    if name == "build_advice":
        r = advise.build(int(a["case_id"]))
        return {"advice_id": r["advice_id"], "body": r["body"], "log": r["log"]}
    if name == "save_advice":
        return {"advice_id": db.save_advice(int(a["case_id"]), a["title"], a["body"], {}, "Claude Code")}
    if name == "get_article":
        no = str(a["article"]).replace("제", "").replace("조", "").strip()
        row = db.get_article(a["law"], no)
        if row:
            return row
        log = []
        found = lawdata.ensure_articles([{"law": a["law"], "article": "제%s조" % no}], log)
        return found[0] if found else {"found": False, "log": log}
    if name == "search_precedents":
        return LawClient().search_cases(a["query"], target=a.get("target", "prec"), display=int(a.get("n", 10)))
    if name == "get_precedent":
        c = LawClient().get_case(a["src_id"], a.get("target", "prec"))
        c["full_text"] = (c.get("full_text") or "")[:8000]
        return c
    raise ValueError("unknown tool: " + name)


def reply(id_, result=None, error=None):
    msg = {"jsonrpc": "2.0", "id": id_}
    msg.update({"error": error} if error else {"result": result})
    sys.stdout.write(json.dumps(msg, ensure_ascii=False, default=str) + "\n")
    sys.stdout.flush()


def main():
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except ValueError:
            continue
        method, id_ = req.get("method"), req.get("id")
        if id_ is None:
            continue
        try:
            if method == "initialize":
                reply(id_, {"protocolVersion": req.get("params", {}).get("protocolVersion", "2025-06-18"),
                            "capabilities": {"tools": {}}, "serverInfo": {"name": "lawdesk-lite", "version": "0.1.0"}})
            elif method == "tools/list":
                reply(id_, {"tools": TOOLS})
            elif method == "tools/call":
                p = req.get("params", {})
                try:
                    res = call(p.get("name"), p.get("arguments") or {})
                    reply(id_, {"content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False, indent=1, default=str)}]})
                except Exception as e:  # noqa
                    reply(id_, {"content": [{"type": "text", "text": "오류: %s" % e}], "isError": True})
            elif method == "ping":
                reply(id_, {})
            else:
                reply(id_, error={"code": -32601, "message": "method not found: %s" % method})
        except Exception as e:  # noqa
            traceback.print_exc(file=sys.stderr)
            reply(id_, error={"code": -32603, "message": str(e)})


if __name__ == "__main__":
    main()
