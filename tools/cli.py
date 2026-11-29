"""LawDesk Lite CLI — 화면 없이 빠르게 처리 (배치·스크립트·Claude Code 스킬용).

예)
  python tools/cli.py status
  python tools/cli.py search "적격심사 배점" --kinds 적격심사기준,판례
  python tools/cli.py add 결정문.hwpx --category 가처분결정
  python tools/cli.py add-dir 자료폴더 --category 판례            # 폴더 일괄 업로드
  python tools/cli.py new-case "OO업체 적격심사 이의 민원" --kind 민원 --due 2026-12-10 --file 민원.hwpx
  python tools/cli.py advise 3 --export docx
  python tools/cli.py summarize 소장.pdf                          # DB 저장 없이 요약만
  python tools/cli.py import data/transfer/laws.json              # 망연계 반입 파일 적재
  python tools/cli.py pull | laws-fetch | backup
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lite import advise, config, db, export, ingest, lawdata, summarize  # noqa: E402
from lite.lawapi import LawClient  # noqa: E402
from lite.parsers import extract_text  # noqa: E402

EXTS = {".txt", ".md", ".docx", ".hwpx", ".hwp", ".pdf", ".xlsx", ".html", ".htm"}


def out(x):
    print(json.dumps(x, ensure_ascii=False, indent=1, default=str))


def main():
    ap = argparse.ArgumentParser(description="LawDesk Lite CLI")
    sp = ap.add_subparsers(dest="cmd", required=True)
    sp.add_parser("status")
    p = sp.add_parser("search"); p.add_argument("q"); p.add_argument("--kinds", default=""); p.add_argument("-n", type=int, default=15)  # noqa
    p = sp.add_parser("add"); p.add_argument("file"); p.add_argument("--category", default=""); p.add_argument("--case", type=int)  # noqa
    p = sp.add_parser("add-dir"); p.add_argument("dir"); p.add_argument("--category", default="")  # noqa
    p = sp.add_parser("summarize"); p.add_argument("file")  # noqa
    p = sp.add_parser("new-case"); p.add_argument("title"); p.add_argument("--kind", default="민원")  # noqa
    p.add_argument("--due", default=""); p.add_argument("--party", default=""); p.add_argument("--file", action="append", default=[])
    p = sp.add_parser("cases"); p.add_argument("--status")  # noqa
    p = sp.add_parser("advise"); p.add_argument("case_id", type=int); p.add_argument("--llm", action="store_true")  # noqa
    p.add_argument("--export", choices=["docx", "md"])
    p = sp.add_parser("import"); p.add_argument("file")  # noqa
    sp.add_parser("pull")
    sp.add_parser("laws-fetch")
    sp.add_parser("backup")
    a = ap.parse_args()

    if a.cmd == "status":
        out({"mode": config.settings()["mode"], "online": config.is_online(), "db": str(config.DB_PATH), **db.stats()})
    elif a.cmd == "search":
        kinds = [k for k in a.kinds.split(",") if k] or None
        for h in db.search(a.q, kinds=kinds, limit=a.n):
            print("[%s] %s %s\n    %s" % (h["label"], h["title"], h.get("heading", ""),
                                         h["body"][:160].replace("\n", " ")))
    elif a.cmd == "add":
        f = Path(a.file)
        r = ingest.ingest(f.name, f.read_bytes(), a.category, a.case)
        r.pop("summary", None)
        out(r)
    elif a.cmd == "add-dir":
        for f in sorted(Path(a.dir).rglob("*")):
            if f.suffix.lower() in EXTS:
                r = ingest.ingest(f.name, f.read_bytes(), a.category)
                print(("중복 " if r.get("duplicate") else "등록 " if r["ok"] else "실패 ") + f.name, r.get("error", ""))
    elif a.cmd == "summarize":
        f = Path(a.file)
        text = extract_text(f.name, f.read_bytes())
        print(summarize.summary_text(summarize.summarize(text)))
    elif a.cmd == "new-case":
        cid = db.save_case({"title": a.title, "kind": a.kind, "due_date": a.due, "party": a.party})
        for fp in a.file:
            f = Path(fp)
            ingest.ingest(f.name, f.read_bytes(), "", cid)
        print("건 #%d 등록" % cid)
    elif a.cmd == "cases":
        for c in db.list_cases(a.status):
            print("#%-4d %-6s %-10s %s  (기한 %s)" % (c["id"], c["status"], c["kind"], c["title"], c["due_date"] or "-"))
    elif a.cmd == "advise":
        r = advise.build(a.case_id, use_llm=a.llm)
        print(r["body"])
        if a.export:
            print("\n→ 저장:", export.export_advice(r["advice_id"], a.export))
    elif a.cmd == "import":
        data = json.loads(Path(a.file).read_text(encoding="utf-8-sig"))
        res = {}
        if "items" in data:
            res["feed"] = lawdata.import_feed(data)
        if "laws" in data:
            res["laws"] = lawdata.import_laws(data)
        out(res)
    elif a.cmd == "pull":
        out(lawdata.pull_online())
    elif a.cmd == "laws-fetch":
        b = lawdata.build_laws_bundle(LawClient())
        out({"laws": lawdata.import_laws(b), "errors": b["errors"]})
    elif a.cmd == "backup":
        print(export.backup())


if __name__ == "__main__":
    main()
