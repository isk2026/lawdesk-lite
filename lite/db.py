"""SQLite 단일 파일 DB (data/lite.sqlite3) — PC에 자료가 축적된다.

테이블
  cases    건(민원·피소·가처분·자문요청) 단위 관리
  docs     업로드 자료 (판례·가처분결정·적격심사기준·민원·소장 등) + 요약(JSON)
  chunks   자료를 조·항목·문단 단위로 쪼갠 조각 (근거 매칭 단위)
  laws     법령 조문 캐시 (번들 반입 또는 법제처 조회 결과 저장)
  advices  생성한 대응방안·자문 초안 (다음 건의 참고자료로 재검색됨)
  feed     최신 법령 개정·판례 링크 피드
  fts      통합 검색 색인 (한글 2글자 겹침)
"""
import hashlib
import json
import re
import sqlite3
import threading
from datetime import datetime

from . import config
from .textutil import index_text, match_query, snippet

SCHEMA = """
CREATE TABLE IF NOT EXISTS cases(
  id INTEGER PRIMARY KEY, title TEXT NOT NULL, kind TEXT DEFAULT '민원', status TEXT DEFAULT '접수',
  party TEXT DEFAULT '', case_no TEXT DEFAULT '', court TEXT DEFAULT '', due_date TEXT DEFAULT '',
  memo TEXT DEFAULT '', issues TEXT DEFAULT '[]', ai_prompt TEXT DEFAULT '', ai_answer TEXT DEFAULT '',
  ai_log TEXT DEFAULT '[]', response TEXT DEFAULT '', created TEXT, updated TEXT);
CREATE TABLE IF NOT EXISTS docs(
  id INTEGER PRIMARY KEY, case_id INTEGER REFERENCES cases(id) ON DELETE SET NULL,
  category TEXT NOT NULL, role TEXT DEFAULT '사건', title TEXT, filename TEXT, path TEXT, sha256 TEXT UNIQUE,
  text TEXT, summary TEXT DEFAULT '{}', masked TEXT DEFAULT '{}', created TEXT);
CREATE TABLE IF NOT EXISTS chunks(
  id INTEGER PRIMARY KEY, doc_id INTEGER REFERENCES docs(id) ON DELETE CASCADE,
  no INTEGER, heading TEXT, body TEXT);
CREATE TABLE IF NOT EXISTS laws(
  id INTEGER PRIMARY KEY, law TEXT, article_no TEXT, title TEXT, content TEXT,
  effective TEXT, link TEXT, source TEXT, fetched TEXT, UNIQUE(law, article_no));
CREATE TABLE IF NOT EXISTS advices(
  id INTEGER PRIMARY KEY, case_id INTEGER REFERENCES cases(id) ON DELETE CASCADE,
  title TEXT, body TEXT, basis TEXT DEFAULT '{}', engine TEXT, created TEXT);
CREATE TABLE IF NOT EXISTS feed(
  id INTEGER PRIMARY KEY, kind TEXT, title TEXT, date TEXT, link TEXT, meta TEXT DEFAULT '{}',
  fetched TEXT, UNIQUE(kind, title, date));
CREATE TABLE IF NOT EXISTS case_links(
  case_id INTEGER REFERENCES cases(id) ON DELETE CASCADE, doc_id INTEGER REFERENCES docs(id) ON DELETE CASCADE,
  PRIMARY KEY(case_id, doc_id));
CREATE VIRTUAL TABLE IF NOT EXISTS fts USING fts5(kind UNINDEXED, ref UNINDEXED, title, body);
"""

_lock = threading.RLock()
_conn = None


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def conn():
    global _conn
    if _conn is None:
        config.ensure_dirs()
        _conn = sqlite3.connect(str(config.DB_PATH), check_same_thread=False)
        _conn.row_factory = sqlite3.Row
        _conn.execute("PRAGMA foreign_keys=ON")
        _conn.execute("PRAGMA journal_mode=WAL")
        _conn.executescript(SCHEMA)
        _migrate(_conn)
        try:
            fix_links()
        except Exception:  # noqa — 링크 보정 실패는 무시
            pass
    return _conn


def _migrate(c):
    """구버전 DB 에 새 컬럼 추가."""
    have = {t: {r[1] for r in c.execute("PRAGMA table_info(%s)" % t)} for t in ("cases", "docs")}
    for t, col, ddl in (("cases", "ai_prompt", "TEXT DEFAULT ''"), ("cases", "ai_answer", "TEXT DEFAULT ''"), ("cases", "ai_log", "TEXT DEFAULT '[]'"),
                        ("cases", "response", "TEXT DEFAULT ''"),
                        ("docs", "role", "TEXT DEFAULT '사건'")):
        if col not in have[t]:
            c.execute("ALTER TABLE %s ADD COLUMN %s %s" % (t, col, ddl))
    c.commit()


def q(sql, args=()):
    with _lock:
        return [dict(r) for r in conn().execute(sql, args).fetchall()]


def one(sql, args=()):
    r = q(sql, args)
    return r[0] if r else None


def run(sql, args=()):
    with _lock:
        c = conn()
        cur = c.execute(sql, args)
        c.commit()
        return cur.lastrowid


# ------------------------------------------------------------------ 색인
def _index(kind, ref, title, body):
    with _lock:
        c = conn()
        c.execute("DELETE FROM fts WHERE ref=?", (ref,))
        c.execute("INSERT INTO fts(kind, ref, title, body) VALUES(?,?,?,?)",
                  (kind, ref, index_text(title), index_text(body)))
        c.commit()


def _unindex(prefix_refs):
    with _lock:
        c = conn()
        for ref in prefix_refs:
            c.execute("DELETE FROM fts WHERE ref=?", (ref,))
        c.commit()


# ------------------------------------------------------------------ 건(case)
CASE_FIELDS = ("title", "kind", "status", "party", "case_no", "court", "due_date", "memo", "issues", "ai_prompt",
               "ai_answer", "ai_log", "response")


def save_case(data, case_id=None):
    vals = {k: data[k] for k in CASE_FIELDS if k in data}
    for k in ("issues", "ai_log"):
        if k in vals and not isinstance(vals[k], str):
            vals[k] = json.dumps(vals[k], ensure_ascii=False)
    if "ai_log" in data and isinstance(data["ai_log"], list):  # 마지막 Gemini 답변 = 대표 검토의견
        vals["ai_answer"] = (data["ai_log"][-1].get("a", "") if data["ai_log"] else "")
    if case_id:
        if vals:
            sets = ", ".join("%s=?" % k for k in vals)
            run("UPDATE cases SET %s, updated=? WHERE id=?" % sets, (*vals.values(), now(), case_id))
        if "response" in vals or "title" in vals:
            _index_response(case_id)
        return case_id
    vals.setdefault("title", "새 건")
    cols = ", ".join(vals) + ", created, updated"
    return run("INSERT INTO cases(%s) VALUES(%s)" % (cols, ",".join("?" * (len(vals) + 2))),
               (*vals.values(), now(), now()))


def _index_response(case_id):
    """최종 대응방안은 다음 건의 '과거 자문'으로 검색되도록 색인."""
    c = one("SELECT title, response FROM cases WHERE id=?", (case_id,))
    if c and (c["response"] or "").strip():
        _index("자문", "resp:%d" % case_id, c["title"] + " 최종 대응방안", c["response"])
    else:
        _unindex(["resp:%d" % case_id])


def get_case(case_id):
    c = one("SELECT * FROM cases WHERE id=?", (case_id,))
    if not c:
        return None
    c["issues"] = json.loads(c.get("issues") or "[]")
    c["ai_log"] = json.loads(c.get("ai_log") or "[]")
    c["docs"] = q("SELECT id, category, role, title, filename, summary, masked, created FROM docs WHERE case_id=? "
                  "ORDER BY id", (case_id,))
    for d in c["docs"]:
        d["summary"] = json.loads(d["summary"] or "{}")
        d["masked"] = json.loads(d["masked"] or "{}")
    c["related"] = related_docs(case_id)
    c["advices"] = q("SELECT id, title, engine, created FROM advices WHERE case_id=? ORDER BY id DESC", (case_id,))
    return c


def list_cases(status=None):
    sql = ("SELECT c.*, (SELECT COUNT(*) FROM docs d WHERE d.case_id=c.id) AS n_docs, "
           "(SELECT COUNT(*) FROM advices a WHERE a.case_id=c.id) AS n_adv FROM cases c")
    args = ()
    if status:
        sql += " WHERE status=?"
        args = (status,)
    return q(sql + " ORDER BY CASE WHEN due_date='' THEN 1 ELSE 0 END, due_date, updated DESC", args)


def delete_case(case_id):
    for d in q("SELECT id FROM docs WHERE case_id=?", (case_id,)):
        delete_doc(d["id"])
    for a in q("SELECT id FROM advices WHERE case_id=?", (case_id,)):
        _unindex(["adv:%d" % a["id"]])
    _unindex(["resp:%d" % case_id])
    run("DELETE FROM cases WHERE id=?", (case_id,))


# ------------------------------------------------------------------ 자료(doc)
def sha(data):
    return hashlib.sha256(data).hexdigest()


def find_doc_by_sha(h):
    return one("SELECT id, title, category, case_id FROM docs WHERE sha256=?", (h,))


def save_doc(category, title, filename, path, digest, text, summary, masked, chunks, case_id=None, role="사건"):
    doc_id = run("INSERT INTO docs(case_id, category, role, title, filename, path, sha256, text, summary, masked, created) "
                 "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                 (case_id, category, role, title, filename, path, digest, text,
                  json.dumps(summary, ensure_ascii=False), json.dumps(masked, ensure_ascii=False), now()))
    for i, (heading, body) in enumerate(chunks, 1):
        cid = run("INSERT INTO chunks(doc_id, no, heading, body) VALUES(?,?,?,?)", (doc_id, i, heading, body))
        _index(category, "chunk:%d" % cid, "%s %s" % (title, heading), body)
    return doc_id


def link_doc(case_id, doc_id, on=True):
    """관련문서(공고문·기준·판례·사례DB)는 여러 건에서 공유 → case_links 로 연결."""
    if on:
        run("INSERT OR IGNORE INTO case_links(case_id, doc_id) VALUES(?,?)", (case_id, doc_id))
    else:
        run("DELETE FROM case_links WHERE case_id=? AND doc_id=?", (case_id, doc_id))


def related_docs(case_id):
    rows = q("SELECT d.id, d.category, d.title, d.filename, d.summary, d.created FROM case_links l "
             "JOIN docs d ON d.id=l.doc_id WHERE l.case_id=? ORDER BY l.rowid", (case_id,))
    for r in rows:
        r["summary"] = json.loads(r["summary"] or "{}")
    return rows


def update_doc(doc_id, **fields):
    allowed = {k: v for k, v in fields.items() if k in ("case_id", "category", "title", "summary")}
    if "summary" in allowed and not isinstance(allowed["summary"], str):
        allowed["summary"] = json.dumps(allowed["summary"], ensure_ascii=False)
    if allowed:
        run("UPDATE docs SET %s WHERE id=?" % ", ".join("%s=?" % k for k in allowed), (*allowed.values(), doc_id))
    if "category" in allowed or "title" in allowed:  # 색인 kind/title 갱신
        d = one("SELECT category, title FROM docs WHERE id=?", (doc_id,))
        for ch in q("SELECT id, heading, body FROM chunks WHERE doc_id=?", (doc_id,)):
            _index(d["category"], "chunk:%d" % ch["id"], "%s %s" % (d["title"], ch["heading"]), ch["body"])


def get_doc(doc_id):
    d = one("SELECT * FROM docs WHERE id=?", (doc_id,))
    if d:
        d["summary"] = json.loads(d["summary"] or "{}")
        d["masked"] = json.loads(d["masked"] or "{}")
    return d


def list_docs(category=None, case_id=None, limit=300):
    sql, args, where = "SELECT id, case_id, category, title, filename, summary, created FROM docs", [], []
    if category:
        where.append("category=?")
        args.append(category)
    if case_id is not None:
        where.append("case_id=?")
        args.append(case_id)
    if where:
        sql += " WHERE " + " AND ".join(where)
    rows = q(sql + " ORDER BY id DESC LIMIT ?", (*args, limit))
    for r in rows:
        r["summary"] = json.loads(r["summary"] or "{}")
    return rows


def delete_doc(doc_id):
    _unindex(["chunk:%d" % c["id"] for c in q("SELECT id FROM chunks WHERE doc_id=?", (doc_id,))])
    run("DELETE FROM docs WHERE id=?", (doc_id,))


# ------------------------------------------------------------------ 법령 조문
def upsert_law_article(law, article_no, title, content, effective="", link="", source="법제처"):
    run("INSERT INTO laws(law, article_no, title, content, effective, link, source, fetched) VALUES(?,?,?,?,?,?,?,?) "
        "ON CONFLICT(law, article_no) DO UPDATE SET title=excluded.title, content=excluded.content, "
        "effective=excluded.effective, link=excluded.link, source=excluded.source, fetched=excluded.fetched",
        (law, article_no, title, content, effective, link, source, now()))
    row = one("SELECT id FROM laws WHERE law=? AND article_no=?", (law, article_no))
    _index("법령", "law:%d" % row["id"], "%s 제%s조 %s" % (law, article_no, title), content)
    return row["id"]


def law_stats():
    return q("SELECT law, COUNT(*) AS n, MAX(effective) AS effective, MAX(fetched) AS fetched FROM laws GROUP BY law")


def get_article(law, article_no):
    return one("SELECT * FROM laws WHERE law=? AND article_no=?", (law, str(article_no)))


# ------------------------------------------------------------------ 자문
def save_advice(case_id, title, body, basis, engine, advice_id=None):
    if advice_id:
        run("UPDATE advices SET title=?, body=? WHERE id=?", (title, body, advice_id))
    else:
        advice_id = run("INSERT INTO advices(case_id, title, body, basis, engine, created) VALUES(?,?,?,?,?,?)",
                        (case_id, title, body, json.dumps(basis, ensure_ascii=False), engine, now()))
    _index("자문", "adv:%d" % advice_id, title, body)
    return advice_id


def get_advice(advice_id):
    a = one("SELECT * FROM advices WHERE id=?", (advice_id,))
    if a:
        a["basis"] = json.loads(a["basis"] or "{}")
    return a


def delete_advice(advice_id):
    _unindex(["adv:%d" % advice_id])
    run("DELETE FROM advices WHERE id=?", (advice_id,))


# ------------------------------------------------------------------ 피드
def save_feed(items):
    n = 0
    for it in items:
        with _lock:
            cur = conn().execute(
                "INSERT INTO feed(kind, title, date, link, meta, fetched) VALUES(?,?,?,?,?,?) "
                "ON CONFLICT(kind, title, date) DO UPDATE SET link=excluded.link, meta=excluded.meta, fetched=excluded.fetched",
                (it.get("kind", ""), it.get("title", ""), it.get("date", ""), it.get("link", ""),
                 json.dumps(it.get("meta", {}), ensure_ascii=False), now()))
            conn().commit()
            n += cur.rowcount
    return n


def fix_links():
    """예전에 저장된 DRF 주소(OC 필요)를 공개 화면 주소로 바꾼다."""
    from .lawapi import public_link
    n = 0
    for r in q("SELECT id, kind, title, link, meta FROM feed WHERE link LIKE '%/DRF/%'"):
        m = re.search(r"[?&](?:ID|MST)=(\d+)", r["link"])
        tgt = re.search(r"target=(\w+)", r["link"])
        new = ""
        if r["kind"] == "법령":
            new = public_link("law", name=r["title"])
        elif m and tgt:
            new = public_link(tgt.group(1), m.group(1))
        if new:
            run("UPDATE feed SET link=? WHERE id=?", (new, r["id"]))
            n += 1
    for r in q("SELECT DISTINCT law FROM laws WHERE link LIKE '%/DRF/%'"):
        run("UPDATE laws SET link=? WHERE law=?", (public_link("law", name=r["law"]), r["law"]))
        n += 1
    return n


def list_feed(limit=60):
    rows = q("SELECT * FROM feed ORDER BY date DESC, id DESC LIMIT ?", (limit,))
    for r in rows:
        r["meta"] = json.loads(r["meta"] or "{}")
    return rows


# ------------------------------------------------------------------ 검색
def _resolve(ref):
    """fts ref → 화면에 보여줄 원문 정보"""
    typ, _, rid = ref.partition(":")
    rid = int(rid)
    if typ == "chunk":
        r = one("SELECT c.id AS chunk_id, c.heading, c.body, d.id AS doc_id, d.title, d.category, d.case_id "
                "FROM chunks c JOIN docs d ON d.id=c.doc_id WHERE c.id=?", (rid,))
        if r:
            r.update(type="doc", label=r["category"])
        return r
    if typ == "law":
        r = one("SELECT id AS law_id, law, article_no, title AS heading, content AS body, effective, link FROM laws "
                "WHERE id=?", (rid,))
        if r:
            r.update(type="law", label="법령", title="%s 제%s조" % (r["law"], r["article_no"])
                     if not r["article_no"].startswith(("별표", "본문")) else "%s %s" % (r["law"], r["article_no"]))
        return r
    if typ == "resp":
        r = one("SELECT id AS case_id, title, response AS body FROM cases WHERE id=?", (rid,))
        if r:
            r.update(type="advice", label="대응방안", heading="최종 대응방안", advice_id="r%d" % rid,
                     title=r["title"] + " — 최종 대응방안")
        return r
    if typ == "adv":
        r = one("SELECT id AS advice_id, case_id, title, body FROM advices WHERE id=?", (rid,))
        if r:
            r.update(type="advice", label="자문", heading="")
        return r
    return None


def search(query=None, match=None, kinds=None, limit=20, mode="and", exclude_case=None, doc_ids=None):
    """query: 사용자 검색어 / match: 미리 만든 FTS 식. kinds: ['판례','법령',...]"""
    expr = match or match_query(query, mode)
    if not expr:
        return []
    sql = "SELECT kind, ref, bm25(fts, 0, 0, 3.0, 1.0) AS score FROM fts WHERE fts MATCH ?"
    args = [expr]
    if kinds:
        sql += " AND kind IN (%s)" % ",".join("?" * len(kinds))
        args += list(kinds)
    sql += " ORDER BY score LIMIT ?"
    args.append(limit * 3 if exclude_case else 400 if doc_ids is not None else limit)
    try:
        hits = q(sql, args)
    except sqlite3.OperationalError:
        return []
    out = []
    for h in hits:
        r = _resolve(h["ref"])
        if not r:
            continue
        if exclude_case and r.get("case_id") == exclude_case:
            continue
        if doc_ids is not None and r.get("doc_id") not in doc_ids:
            continue
        r["score"] = round(-h["score"], 2)
        r["snippet"] = snippet(r.get("body", ""), query or "")
        out.append(r)
        if len(out) >= limit:
            break
    return out


def stats():
    g = lambda sql: one(sql)["n"]  # noqa
    return {
        "cases_open": g("SELECT COUNT(*) AS n FROM cases WHERE status NOT IN ('대응완료','종결')"),
        "cases": g("SELECT COUNT(*) AS n FROM cases"),
        "docs": g("SELECT COUNT(*) AS n FROM docs"),
        "precedents": g("SELECT COUNT(*) AS n FROM docs WHERE category IN ('판례','가처분결정')"),
        "criteria": g("SELECT COUNT(*) AS n FROM docs WHERE category='적격심사기준'"),
        "laws": g("SELECT COUNT(*) AS n FROM laws"),
        "advices": g("SELECT COUNT(*) AS n FROM advices"),
        "by_category": q("SELECT category, COUNT(*) AS n FROM docs GROUP BY category"),
    }
