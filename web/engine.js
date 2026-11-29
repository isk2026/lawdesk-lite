// LawDesk Lite 웹앱 엔진 — 브라우저 안에서만 동작 (서버·외부 전송 없음).
// lite/*.py 의 요약·검색·대응방안·엑셀 로직을 그대로 옮겼다. 자료는 이 PC Chrome 의 IndexedDB 에만 저장된다.
"use strict";
const Engine = (() => {
  const VERSION = "web-0.1";
  const CATEGORIES = ["민원", "소장·신청서", "준비서면·의견서", "입찰공고문", "적격심사기준", "판례", "가처분결정", "사례DB", "기타"];
  const CASE_CATEGORIES = ["민원", "소장·신청서", "준비서면·의견서", "기타"];
  const RELATED_CATEGORIES = ["입찰공고문", "적격심사기준", "판례", "가처분결정", "사례DB", "기타"];
  const CASE_KINDS = ["민원", "소송(피소)", "가처분", "자문요청"], STATUSES = ["접수", "검토중", "대응완료", "종결"];
  const GEMINI = {"Gemini": "https://gemini.google.com/app", "Google AI 모드": "https://www.google.com/search?udm=50"};
  let WATCH = {issues: {}, law_aliases: {}}, PLAYBOOK = {};
  const issuesCfg = () => WATCH.issues || {}, aliases = () => WATCH.law_aliases || {};

  // ================================================================ 공통
  const pad = n => String(n).padStart(2, "0");
  const now = () => { const d = new Date(); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`; };
  const today = () => now().slice(0, 10);
  const uniq = a => [...new Set(a)];
  const ws = t => String(t || "").replace(/\s+/g, " ");
  const clip = (t, n = 260) => { t = ws(t).trim(); return t.length > n ? t.slice(0, n) + "…" : t; };
  const escHtml = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const reEsc = s => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  class UserError extends Error {}

  // ================================================================ 저장소 (IndexedDB 한 덩어리)
  const EMPTY = () => ({seq: {case: 0, doc: 0, chunk: 0, law: 0, adv: 0, feed: 0}, cases: [], docs: [], chunks: [], laws: [],
    advices: [], feed: [], links: [], settings: {org_name: "", gemini_urls: GEMINI}});
  let S = EMPTY();
  const idb = () => new Promise((ok, no) => {
    const r = indexedDB.open("lawdesk-lite", 1);
    r.onupgradeneeded = () => r.result.createObjectStore("kv");
    r.onsuccess = () => ok(r.result); r.onerror = () => no(r.error);
  });
  async function load() {
    const db = await idb();
    const v = await new Promise((ok, no) => { const q = db.transaction("kv").objectStore("kv").get("state"); q.onsuccess = () => ok(q.result); q.onerror = () => no(q.error); });
    if (v) S = Object.assign(EMPTY(), v);
    S.settings = Object.assign({org_name: "", gemini_urls: GEMINI}, S.settings);
    dirtyIndex = true;
  }
  async function save() {
    const db = await idb();
    await new Promise((ok, no) => { const t = db.transaction("kv", "readwrite"); t.objectStore("kv").put(S, "state"); t.oncomplete = ok; t.onerror = () => no(t.error); });
  }
  const nextId = k => ++S.seq[k];
  const byId = (arr, id) => arr.find(x => x.id === +id);

  // ================================================================ 한글 2글자 색인 + BM25 검색
  const WS_HANGUL = /(?<=[가-힣])\s+(?=[가-힣])/g, RUN = /[가-힣]+|[A-Za-z0-9]+/g;
  const STOP = new Set(["있다", "없다", "하는", "하여", "한다", "것이", "으로", "에서", "에게", "이다", "하고", "되어", "또는", "그리", "리고", "있는", "없는",
    "따라", "라서", "대하", "경우", "같은", "이를", "위하", "하였", "였다", "있음", "니다", "습니", "합니", "입니", "하지", "않는", "에대", "대한"]);
  function tokens(text) {
    text = String(text || "").replace(WS_HANGUL, "");
    const out = [];
    for (const m of text.matchAll(RUN)) {
      const w = m[0].toLowerCase();
      if (/^[\x00-\x7f]/.test(w) || w.length === 1) out.push(w);
      else for (let i = 0; i < w.length - 1; i++) out.push(w.slice(i, i + 2));
    }
    return out;
  }
  function splitTerms(query) { // '적 격 심 사' 처럼 한 글자씩 띄운 입력은 붙인다
    const terms = []; let run = "";
    for (const t of String(query || "").match(/"[^"]+"|\S+/g) || []) {
      if (t.length === 1 && /[가-힣]/.test(t)) { run += t; continue; }
      if (run) { terms.push(run); run = ""; }
      terms.push(t.replace(/"/g, ""));
    }
    if (run) terms.push(run);
    return terms.map(tokens).filter(t => t.length);
  }
  function topBigrams(text, limit = 30) {
    const f = new Map();
    for (const t of tokens(text)) { if (t.length !== 2 || STOP.has(t) || /^[\x00-\x7f]+$/.test(t)) continue; f.set(t, (f.get(t) || 0) + 1); }
    return [...f.entries()].sort((a, b) => b[1] - a[1]).slice(0, limit).map(x => x[0]);
  }
  let IDX = null, dirtyIndex = true;
  function entries() {
    const out = [];
    const docs = new Map(S.docs.map(d => [d.id, d]));
    for (const c of S.chunks) { const d = docs.get(c.doc_id); if (d) out.push({kind: d.category, ref: "chunk:" + c.id, title: d.title + " " + c.heading, body: c.body}); }
    for (const l of S.laws) out.push({kind: "법령", ref: "law:" + l.id, title: `${l.law} 제${l.article_no}조 ${l.title}`, body: l.content});
    for (const a of S.advices) out.push({kind: "자문", ref: "adv:" + a.id, title: a.title, body: a.body});
    for (const c of S.cases) if ((c.response || "").trim()) out.push({kind: "자문", ref: "resp:" + c.id, title: c.title + " 최종 대응방안", body: c.response});
    return out;
  }
  function buildIndex() {
    const E = entries(), inv = new Map(); let total = 0;
    E.forEach((e, i) => {
      const tf = new Map();
      for (const t of tokens(e.title)) tf.set(t, (tf.get(t) || 0) + 3);
      const bt = tokens(e.body); for (const t of bt) tf.set(t, (tf.get(t) || 0) + 1);
      e.tf = tf; e.len = bt.length + 1; total += e.len;
      for (const t of tf.keys()) { if (!inv.has(t)) inv.set(t, []); inv.get(t).push(i); }
    });
    IDX = {E, inv, avg: total / Math.max(1, E.length)}; dirtyIndex = false;
  }
  function phraseOk(e, toks) { // 구(phrase) 근사: 2글자 토큰 모두 포함 + 원문(공백 제거)에 연속 포함
    if (!toks.every(t => e.tf.has(t))) return false;
    if (toks.length < 2) return true;
    const flat = (e._flat ||= (e.title + " " + e.body).replace(WS_HANGUL, "").toLowerCase());
    const s = toks[0] + toks.slice(1).map(t => t.slice(-1)).join("");
    return /^[가-힣]+$/.test(s) ? flat.includes(s) : true;
  }
  // groups: [[tok..],[tok..]] / mode and|or
  function rawSearch(groups, mode, kinds) {
    if (dirtyIndex || !IDX) buildIndex();
    if (!groups.length) return [];
    const cand = new Set();
    for (const g of groups) for (const i of (IDX.inv.get(g[0]) || [])) cand.add(i);
    const N = IDX.E.length, res = [];
    for (const i of cand) {
      const e = IDX.E[i];
      if (kinds && kinds.length && !kinds.includes(e.kind)) continue;
      const ok = groups.map(g => phraseOk(e, g));
      if (mode === "and" ? !ok.every(Boolean) : !ok.some(Boolean)) continue;
      let sc = 0;
      groups.forEach((g, gi) => { if (!ok[gi]) return; for (const t of g) {
        const df = (IDX.inv.get(t) || []).length, tf = e.tf.get(t) || 0;
        sc += Math.log(1 + (N - df + 0.5) / (df + 0.5)) * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * e.len / IDX.avg));
      } });
      res.push({ref: e.ref, score: sc});
    }
    return res.sort((a, b) => b.score - a.score);
  }
  function resolve(ref) {
    const [typ, rid] = ref.split(":"); const id = +rid;
    if (typ === "chunk") {
      const c = byId(S.chunks, id); if (!c) return null; const d = byId(S.docs, c.doc_id); if (!d) return null;
      return {chunk_id: c.id, heading: c.heading, body: c.body, doc_id: d.id, title: d.title, category: d.category, case_id: d.case_id, type: "doc", label: d.category};
    }
    if (typ === "law") {
      const l = byId(S.laws, id); if (!l) return null;
      return {law_id: l.id, law: l.law, article_no: l.article_no, heading: l.title, body: l.content, effective: l.effective, link: l.link, type: "law", label: "법령",
        title: /^(별표|본문)/.test(l.article_no) ? `${l.law} ${l.article_no}` : `${l.law} 제${l.article_no}조`};
    }
    if (typ === "resp") { const c = byId(S.cases, id); return c ? {advice_id: "r" + c.id, case_id: c.id, title: c.title + " — 최종 대응방안", body: c.response || "", type: "advice", label: "대응방안", heading: "최종 대응방안"} : null; }
    if (typ === "adv") { const a = byId(S.advices, id); return a ? {advice_id: a.id, case_id: a.case_id, title: a.title, body: a.body, type: "advice", label: "자문", heading: ""} : null; }
    return null;
  }
  function snippet(text, query, width = 80) {
    text = text || "";
    const pats = (String(query || "").match(/\S+/g) || []).map(w => [...w].map(reEsc).join("\\s*"));
    const rx = pats.length ? new RegExp("(" + pats.sort((a, b) => b.length - a.length).join("|") + ")", "gi") : null;
    let start = 0;
    if (rx) { const m = text.search(rx); if (m >= 0) start = Math.max(0, m - width); }
    const seg = text.slice(start, start + width * 2 + 40);
    const pre = start ? "…" : "", suf = start + seg.length < text.length ? "…" : "";
    if (!rx) return pre + escHtml(seg) + suf;
    let out = "", last = 0;
    for (const m of seg.matchAll(rx)) { out += escHtml(seg.slice(last, m.index)) + "<mark>" + escHtml(m[0]) + "</mark>"; last = m.index + m[0].length; }
    return pre + out + escHtml(seg.slice(last)) + suf;
  }
  function search({query = "", groups = null, mode = "and", kinds = null, limit = 20, excludeCase = null, docIds = null}) {
    groups = groups || splitTerms(query);
    const out = [];
    for (const h of rawSearch(groups, groups === null ? mode : mode, kinds)) {
      const r = resolve(h.ref); if (!r) continue;
      if (excludeCase && r.case_id === excludeCase) continue;
      if (docIds && !docIds.has(r.doc_id)) continue;
      r.score = Math.round(h.score * 100) / 100; r.snippet = snippet(r.body, query);
      out.push(r); if (out.length >= limit) break;
    }
    return out;
  }

  // ================================================================ 개인정보 마스킹
  const MASK = [
    ["주민등록번호", /(?<!\d)(\d{6})\s?-\s?([1-4]\d{6})(?!\d)/g, "$1-*******"],
    ["외국인등록번호", /(?<!\d)(\d{6})\s?-\s?([5-8]\d{6})(?!\d)/g, "$1-*******"],
    ["휴대전화", /(?<!\d)(01[016789])[-.\s]?(\d{3,4})[-.\s]?(\d{4})(?!\d)/g, "$1-****-$3"],
    ["전화번호", /(?<!\d)(0(?:2|[3-6]\d))[-.)\s]\s?(\d{3,4})[-.\s](\d{4})(?!\d)/g, "$1-****-$3"],
    ["이메일", /([A-Za-z0-9._%+-]{1,3})[A-Za-z0-9._%+-]*@([A-Za-z0-9.-]+\.[A-Za-z]{2,})/g, "$1***@$2"],
    ["계좌번호", /(?:계좌|입금|예금)[^\n\d]{0,10}(\d{2,6}-\d{2,6}-\d{2,8}(?:-\d{1,4})?)/g, null],
  ];
  function mask(text) {
    const counts = {};
    for (const [name, rx, repl] of MASK) {
      let n = 0;
      text = text.replace(rx, (...m) => {
        n++;
        if (repl === null) { const acc = m[1]; return m[0].replace(acc, acc.slice(0, -4).replace(/\d/g, "*") + acc.slice(-4)); }
        return repl.replace(/\$(\d)/g, (_, k) => m[+k]);
      });
      if (n) counts[name] = (counts[name] || 0) + n;
    }
    return [text, counts];
  }

  // ================================================================ 규칙 기반 요약
  const CASE_NO = /(?<![\d가-힣])((?:19|20)?\d{2}\s?[가-힣]{1,3}\s?\d{1,7})(?!\d)/g;
  const CASE_NO_OK = /(가합|가단|가소|나|다|카합|카단|카기|구합|구단|누|두|아|라|마|그|머|재|헌[가나다라마바사아]|행[가나]|고합|고단|노|도|구|부|재결|조|차|타)$/;
  const COURT = /((?:대법원|헌법재판소|[가-힣]{2,6}(?:고등|지방|행정|가정|회생)법원(?:\s?[가-힣]{2,5}지원)?))/g;
  const DATE = /((?:19|20)\d{2})\s?[.\-년]\s?(\d{1,2})\s?[.\-월]\s?(\d{1,2})\s?일?/g;
  const MONEY = /(?:금\s?)?([\d,]{4,})\s?원/g;
  const ARTICLE_SRC = "((?:[가-힣·ㆍ\\s]{2,40}?(?:법률|법|시행령|시행규칙|규칙|규정|기준|예규|요령|지침))\\s?)?(제\\s?\\d+\\s?조(?:의\\s?\\d+)?(?:\\s?제\\s?\\d+\\s?항)?(?:\\s?제\\s?\\d+\\s?호)?)";
  const PARTY = /^\s*(원\s?고|피\s?고|채\s?권\s?자|채\s?무\s?자|신\s?청\s?인|피\s?신\s?청\s?인|청\s?구\s?인|피\s?청\s?구\s?인|민\s?원\s?인|참\s?가\s?인)(?:\s*[:：]\s*|[ \t]+)([^\n]{2,40})/gm;
  const SECTIONS = ["주문", "신청취지", "청구취지", "결정요지", "판결요지", "판시사항", "청구원인", "신청이유", "이유", "결론", "민원내용", "민원 요지", "요청사항", "요구사항", "질의내용"];
  const SHOW_SECTIONS = ["주문", "신청취지", "청구취지", "결정요지", "판결요지", "판시사항", "결론", "민원내용", "민원 요지", "요청사항", "요구사항", "질의내용"];
  const CUES = ["따라서", "그러므로", "결국", "인정된다", "인정되지", "위법", "적법", "재량권", "일탈", "남용", "이유 있다", "이유 없다", "기각", "인용", "각하",
    "보전의 필요성", "피보전권리", "소명", "효력을 정지", "취소한다", "요청합니다", "바랍니다", "요구합니다", "부당", "이의"];
  const RESULT = [["일부인용", /일부\s?인용|나머지\s?(?:신청|청구)을?\s?기각/], ["인용", /인용한다|효력을\s?정지한다|취소한다|지급하라/], ["기각", /기각한다/], ["각하", /각하한다/]];
  const DOC_TYPES = [
    ["가처분결정", /(카합|카단|카기)|가처분|채권자.*채무자|효력정지|보전의\s?필요성/g],
    ["판례", /선고|판결|대법원|상고|항소|원심/g],
    ["소장·신청서", /청구취지|신청취지|소\s?장|가처분\s?신청서|청구원인/g],
    ["입찰공고문", /입찰\s?공고|공고번호|입찰참가\s?등록|개찰|입찰서\s?제출|낙찰자\s?결정\s?방법|추정가격/g],
    ["적격심사기준", /심사항목|배점|세부기준|입찰참가자격사전심사|제\s?\d+\s?조\s?\(/g],
    ["민원", /민원|국민신문고|질의|회신|요청합니다|요청사항|바랍니다|이의\s?신청|부당하므로/g],
  ];
  function guessCategory(text, filename = "") {
    const head = filename + "\n" + text.slice(0, 4000); let best = "기타", score = 0;
    for (const [cat, pat] of DOC_TYPES) { const n = (head.match(pat) || []).length; if (n > score) { best = cat; score = n; } }
    return best;
  }
  function sentences(text) {
    text = text.replace(/\s*\n\s*/g, "\n");
    return text.split(/(?<=[다요음함됨])\.\s+|(?<=[.?!])\s+(?=[가-힣])|\n/).map(p => p.trim().replace(/^[ \-·]+|[ \-·]+$/g, ""))
      .filter((p, i, a) => p.length >= 15 && p.length <= 400);
  }
  function sectionsOf(text) {
    const lines = text.split("\n"), heads = [];
    lines.forEach((ln, i) => {
      const s = ln.replace(/[\s\[\]【】<>〈〉:：0-9.ⅠⅡⅢⅣ가나다라]/g, "");
      for (const name of SECTIONS) { const key = name.replace(/ /g, ""); if (s === key || (s.startsWith(key) && s.length <= key.length + 2)) { heads.push([i, name]); break; } }
    });
    const out = {};
    heads.forEach(([i, name], n) => {
      const end = n + 1 < heads.length ? heads[n + 1][0] : lines.length;
      const body = lines.slice(i + 1, end).join("\n").trim();
      if (body && !(name in out)) out[name] = body.slice(0, 1200) + (body.length > 1200 ? "…" : "");
    });
    return out;
  }
  function classifyIssues(text) {
    const flat = text.replace(/\s+/g, ""), scored = [];
    for (const [issue, kws] of Object.entries(issuesCfg())) {
      const n = kws.reduce((a, k) => a + flat.split(k.replace(/ /g, "")).length - 1, 0);
      if (n) scored.push([issue, n]);
    }
    return scored.sort((a, b) => b[1] - a[1]).slice(0, 4).map(x => x[0]);
  }
  function normLaw(name) {
    name = ws(name).trim().replace(/^[ ·ㆍ]+|[ ·ㆍ]+$/g, "");
    for (const [short, full] of Object.entries(aliases()).sort((a, b) => b[0].length - a[0].length))
      if (name === short || name.endsWith(" " + short) || (name.endsWith(short) && name.length - short.length <= 2)) return full;
    return name;
  }
  function citedArticles(text, limit = 25) {
    const out = [], seen = new Set(); let last = "";
    for (const m of text.matchAll(new RegExp(ARTICLE_SRC, "g"))) {
      let law = m[1] ? normLaw(m[1]) : "";
      if (["같은 법", "같은법", "동법", "법", "이 법"].includes(law)) law = last;
      law = law || last;
      const art = m[2].replace(/\s/g, "");
      if (law) last = law;
      const key = law + "|" + art; if (seen.has(key)) continue; seen.add(key);
      out.push({law, article: art}); if (out.length >= limit) break;
    }
    return out;
  }
  function keySentences(text, issues = [], n = 5) {
    const kws = issues.flatMap(i => issuesCfg()[i] || []), art = new RegExp(ARTICLE_SRC);
    const scored = [];
    sentences(text).forEach((s, idx) => {
      let sc = CUES.filter(c => s.includes(c)).length * 2 + kws.filter(k => s.includes(k)).length * 1.5 + (art.test(s) ? 1 : 0) + (idx < 5 ? 0.8 : 0);
      if (sc > 0) scored.push([sc, idx, s]);
    });
    return scored.sort((a, b) => b[0] - a[0]).slice(0, n).sort((a, b) => a[1] - b[1]).map(x => x[2]);
  }
  function summarize(text, category) {
    const sec = sectionsOf(text), caseNos = [];
    for (const m of text.slice(0, 6000).matchAll(CASE_NO)) { const v = m[1].replace(/\s/g, ""); if (CASE_NO_OK.test(v.replace(/\d+$/, "")) && !caseNos.includes(v)) caseNos.push(v); }
    const courts = uniq([...text.slice(0, 4000).matchAll(COURT)].map(m => m[1]));
    const parties = [];
    for (const m of text.slice(0, 4000).matchAll(PARTY)) {
      const role = m[1].replace(/\s/g, ""), who = m[2].split(/\s{2,}|\(|소송대리인|대표/)[0].trim().replace(/^[ :：]+|[ :：]+$/g, "");
      if (who && !parties.some(p => p.role === role && p.name === who) && parties.length < 8) parties.push({role, name: who});
    }
    const dates = uniq([...text.matchAll(DATE)].filter(m => +m[2] >= 1 && +m[2] <= 12 && +m[3] >= 1 && +m[3] <= 31).map(m => `${m[1]}-${pad(+m[2])}-${pad(+m[3])}`));
    const amounts = uniq([...text.matchAll(MONEY)].map(m => m[1] + "원")).slice(0, 6);
    const tail = sec["주문"] || text.slice(0, 3000); let result = "";
    for (const [name, pat] of RESULT) if (pat.test(tail)) { result = name; break; }
    const issues = classifyIssues(text);
    const sections = {}; for (const [k, v] of Object.entries(sec)) if (SHOW_SECTIONS.includes(k)) sections[k] = v;
    return {category: category || guessCategory(text), case_nos: caseNos.slice(0, 5), courts: courts.slice(0, 3), parties, dates: dates.slice(0, 8), amounts, result,
      issues, articles: citedArticles(text), sections, key_sentences: keySentences(text, issues), length: text.length};
  }
  function summaryText(s) {
    const L = [];
    if ((s.case_nos || []).length || (s.courts || []).length) L.push(`· 사건: ${(s.courts || []).slice(0, 1).join(", ")} ${(s.case_nos || []).slice(0, 2).join(", ")}`);
    if ((s.parties || []).length) L.push("· 당사자: " + s.parties.slice(0, 4).map(p => p.role + " " + p.name).join(", "));
    if (s.result) L.push("· 결과: " + s.result);
    if ((s.issues || []).length) L.push("· 쟁점: " + s.issues.join(", "));
    for (const [k, v] of Object.entries(s.sections || {})) L.push(`· ${k}: ${ws(v).slice(0, 300)}`);
    if ((s.articles || []).length) L.push("· 인용 조문: " + s.articles.slice(0, 8).map(a => (a.law + " " + a.article).trim()).join(", "));
    if ((s.key_sentences || []).length) { L.push("· 핵심 문장:"); for (const x of s.key_sentences) L.push("   - " + ws(x).slice(0, 220)); }
    return L.join("\n");
  }
  const ART_HEAD = /^\s*(제\s?\d+\s?조(?:의\s?\d+)?\s*(?:\([^)]{1,40}\))?)/;
  const NUM_HEAD = /^\s*((?:[0-9]{1,2}|[IVX]{1,4}|[ⅠⅡⅢⅣⅤⅥ]|[가-하])[.)]\s+\S.{0,40})$/;
  function chunk(text, category, maxLen = 900) {
    const lines = text.split("\n");
    const structured = category === "적격심사기준" || lines.filter(l => ART_HEAD.test(l)).length >= 3;
    let chunks = [], head = "", buf = [];
    const flush = () => {
      let body = buf.join("\n").trim(); if (!body) return;
      while (body.length > maxLen * 1.6) {
        const nl = body.lastIndexOf("\n", maxLen), cut = nl > maxLen / 2 ? nl : maxLen;
        chunks.push([head, body.slice(0, cut).trim()]); body = body.slice(cut).trim();
      }
      chunks.push([head, body]);
    };
    for (const ln of lines) {
      const m = ln.match(ART_HEAD) || (structured ? ln.match(NUM_HEAD) : null);
      if (structured && m) { flush(); head = m[1].trim(); buf = [ln]; continue; }
      buf.push(ln);
      if (!structured && buf.reduce((a, x) => a + x.length, 0) >= maxLen && !ln.trim()) { flush(); head = ""; buf = []; }
    }
    flush();
    chunks = chunks.map(([h, b], i) => [h || (structured ? "머리말" : `부분 ${i + 1}`), b]);
    return chunks.length ? chunks : [["전문", text.slice(0, maxLen)]];
  }
  function criteriaItems(text) {
    const items = []; let head = "";
    for (const ln of text.split("\n")) {
      const s = ln.trim(); if (!s) continue;
      const m = s.match(ART_HEAD) || s.match(NUM_HEAD); if (m) head = m[1].trim();
      const sc = [...s.matchAll(/(\d+(?:\.\d+)?)\s?점/g)].map(x => x[1]);
      if (sc.length && s.length <= 160) items.push({section: head, line: s, points: sc.slice(0, 3)});
    }
    return items.slice(0, 120);
  }
  function keywordsFor(s, text) {
    let kws = [];
    for (const i of s.issues || []) kws.push(...(issuesCfg()[i] || []).slice(0, 6));
    kws.push(...topBigrams(text, 20).filter(t => !STOP.has(t)));
    return uniq(kws);
  }

  // ================================================================ ZIP (docx·hwpx·xlsx 읽기/쓰기)
  const u8 = x => x instanceof Uint8Array ? x : new Uint8Array(x);
  async function inflate(data) {
    const s = new Blob([data]).stream().pipeThrough(new DecompressionStream("deflate-raw"));
    return new Uint8Array(await new Response(s).arrayBuffer());
  }
  async function deflate(data) {
    const s = new Blob([data]).stream().pipeThrough(new CompressionStream("deflate-raw"));
    return new Uint8Array(await new Response(s).arrayBuffer());
  }
  async function unzip(buf) {
    const b = u8(buf), dv = new DataView(b.buffer, b.byteOffset, b.byteLength), files = {};
    let e = b.length - 22; while (e >= 0 && dv.getUint32(e, true) !== 0x06054b50) e--;
    if (e < 0) throw new UserError("압축(zip) 형식이 아닙니다 — 파일이 손상되었거나 암호가 걸려 있을 수 있습니다.");
    let p = dv.getUint32(e + 16, true); const n = dv.getUint16(e + 10, true), td = new TextDecoder();
    for (let i = 0; i < n; i++) {
      const method = dv.getUint16(p + 10, true), csize = dv.getUint32(p + 20, true), nl = dv.getUint16(p + 28, true),
        xl = dv.getUint16(p + 30, true), cl = dv.getUint16(p + 32, true), lo = dv.getUint32(p + 42, true);
      const name = td.decode(b.subarray(p + 46, p + 46 + nl));
      const ds = lo + 30 + dv.getUint16(lo + 26, true) + dv.getUint16(lo + 28, true);
      files[name] = {method, raw: b.subarray(ds, ds + csize)};
      p += 46 + nl + xl + cl;
    }
    return {names: Object.keys(files), read: async (name, text = true) => {
      const f = files[name]; if (!f) return null;
      const d = f.method === 0 ? f.raw : await inflate(f.raw);
      return text ? new TextDecoder().decode(d) : d;
    }};
  }
  const CRC = (() => { const t = new Uint32Array(256); for (let n = 0; n < 256; n++) { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xEDB88320 ^ (c >>> 1) : c >>> 1; t[n] = c >>> 0; } return t; })();
  const crc32 = d => { let c = 0xFFFFFFFF; for (let i = 0; i < d.length; i++) c = CRC[(c ^ d[i]) & 0xFF] ^ (c >>> 8); return (c ^ 0xFFFFFFFF) >>> 0; };
  async function zip(entries) { // [[name, string]]
    const enc = new TextEncoder(), parts = [], central = []; let off = 0;
    for (const [name, content] of entries) {
      const nb = enc.encode(name), data = enc.encode(content), comp = await deflate(data), crc = crc32(data);
      const h = new DataView(new ArrayBuffer(30));
      h.setUint32(0, 0x04034b50, true); h.setUint16(4, 20, true); h.setUint16(6, 0x0800, true); h.setUint16(8, 8, true);
      h.setUint32(14, crc, true); h.setUint32(18, comp.length, true); h.setUint32(22, data.length, true); h.setUint16(26, nb.length, true);
      parts.push(new Uint8Array(h.buffer), nb, comp);
      const c = new DataView(new ArrayBuffer(46));
      c.setUint32(0, 0x02014b50, true); c.setUint16(4, 20, true); c.setUint16(6, 20, true); c.setUint16(8, 0x0800, true); c.setUint16(10, 8, true);
      c.setUint32(16, crc, true); c.setUint32(20, comp.length, true); c.setUint32(24, data.length, true); c.setUint16(28, nb.length, true); c.setUint32(42, off, true);
      central.push(new Uint8Array(c.buffer), nb);
      off += 30 + nb.length + comp.length;
    }
    const csz = central.reduce((a, x) => a + x.length, 0), end = new DataView(new ArrayBuffer(22));
    end.setUint32(0, 0x06054b50, true); end.setUint16(8, entries.length, true); end.setUint16(10, entries.length, true);
    end.setUint32(12, csz, true); end.setUint32(16, off, true);
    return new Blob([...parts, ...central, new Uint8Array(end.buffer)]);
  }
  const xmlDoc = s => new DOMParser().parseFromString(s, "application/xml");
  const local = el => el.localName;
  function paragraphs(xml) {
    const out = [];
    for (const p of xmlDoc(xml).getElementsByTagName("*")) {
      if (local(p) !== "p") continue;
      const line = [...p.getElementsByTagName("*")].filter(t => local(t) === "t").map(t => t.textContent).join("").trim();
      if (line) out.push(line);
    }
    return out;
  }

  // ================================================================ 엑셀
  const XNS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main";
  const xesc = s => String(s).replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));
  const BAD = /[\x00-\x08\x0b\x0c\x0e-\x1f]/g;
  const col = n => { let s = ""; while (n) { const r = (n - 1) % 26; s = String.fromCharCode(65 + r) + s; n = Math.floor((n - 1) / 26); } return s; };
  function sheetXml(rows, widths) {
    const ncol = Math.max(1, ...rows.map(r => r.length));
    widths = widths || [18, ...Array(ncol - 1).fill(60)];
    const cols = widths.slice(0, ncol).map((w, i) => `<col min="${i + 1}" max="${i + 1}" width="${w}" customWidth="1"/>`).join("");
    const body = rows.map((row, ri) => `<row r="${ri + 1}">` + row.map((v, ci) => {
      const ref = col(ci + 1) + (ri + 1), st = ri ? 2 : 1;
      if (v === null || v === undefined || v === "") return `<c r="${ref}" s="${st}"/>`;
      if (typeof v === "number") return `<c r="${ref}" s="${st}"><v>${v}</v></c>`;
      let t = String(v).replace(BAD, ""); if (t.length > 32000) t = t.slice(0, 32000) + "…(이하 생략)";
      return `<c r="${ref}" s="${st}" t="inlineStr"><is><t xml:space="preserve">${xesc(t)}</t></is></c>`;
    }).join("") + "</row>").join("");
    return `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="${XNS}"><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><cols>${cols}</cols><sheetData>${body}</sheetData></worksheet>`;
  }
  const STYLES = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><styleSheet xmlns="${XNS}"><fonts count="2"><font><sz val="10"/><name val="맑은 고딕"/></font><font><b/><sz val="10"/><name val="맑은 고딕"/></font></fonts><fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FFDCE6F7"/></patternFill></fill></fills><borders count="2"><border/><border><left style="thin"><color rgb="FFC9CED6"/></left><right style="thin"><color rgb="FFC9CED6"/></right><top style="thin"><color rgb="FFC9CED6"/></top><bottom style="thin"><color rgb="FFC9CED6"/></bottom></border></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="3"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="1" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="center" wrapText="1"/></xf><xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf></cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>`;
  function xlsxWrite(sheets, widths = {}) {
    const names = sheets.map(([n]) => n.replace(/[\[\]:*?/\\]/g, "_").slice(0, 31)), R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships";
    const files = [
      ["[Content_Types].xml", `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>${sheets.map((_, i) => `<Override PartName="/xl/worksheets/sheet${i + 1}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>`).join("")}</Types>`],
      ["_rels/.rels", `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="${R}/officeDocument" Target="xl/workbook.xml"/></Relationships>`],
      ["xl/workbook.xml", `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="${XNS}" xmlns:r="${R}"><sheets>${names.map((n, i) => `<sheet name="${xesc(n)}" sheetId="${i + 1}" ${n.startsWith("_") ? 'state="hidden" ' : ""}r:id="rId${i + 1}"/>`).join("")}</sheets></workbook>`],
      ["xl/_rels/workbook.xml.rels", `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">${sheets.map((_, i) => `<Relationship Id="rId${i + 1}" Type="${R}/worksheet" Target="worksheets/sheet${i + 1}.xml"/>`).join("")}<Relationship Id="rId${sheets.length + 1}" Type="${R}/styles" Target="styles.xml"/></Relationships>`],
      ["xl/styles.xml", STYLES],
      ...sheets.map(([n, rows], i) => [`xl/worksheets/sheet${i + 1}.xml`, sheetXml(rows, widths[n])]),
    ];
    return zip(files);
  }
  async function xlsxRead(buf) {
    const z = await unzip(buf), out = [];
    let shared = [];
    const ss = await z.read("xl/sharedStrings.xml");
    if (ss) shared = [...xmlDoc(ss).getElementsByTagNameNS(XNS, "si")].map(si => [...si.getElementsByTagNameNS(XNS, "t")].map(t => t.textContent).join(""));
    const wb = xmlDoc(await z.read("xl/workbook.xml")), rels = xmlDoc(await z.read("xl/_rels/workbook.xml.rels"));
    const target = {}; for (const r of rels.getElementsByTagName("*")) if (r.getAttribute("Id")) target[r.getAttribute("Id")] = r.getAttribute("Target");
    for (const sh of wb.getElementsByTagNameNS(XNS, "sheet")) {
      let path = target[sh.getAttributeNS("http://schemas.openxmlformats.org/officeDocument/2006/relationships", "id")] || "";
      path = path.startsWith("/") ? path.slice(1) : "xl/" + path;
      const x = await z.read(path); if (x === null) continue;
      const rows = [];
      for (const row of xmlDoc(x).getElementsByTagNameNS(XNS, "row")) {
        const cells = {};
        for (const c of row.getElementsByTagNameNS(XNS, "c")) {
          const ref = (c.getAttribute("r") || "A").match(/[A-Z]+/)[0];
          const idx = [...ref].reduce((a, ch) => a * 26 + ch.charCodeAt(0) - 64, 0) - 1, t = c.getAttribute("t");
          let v;
          if (t === "inlineStr") v = [...c.getElementsByTagNameNS(XNS, "t")].map(e => e.textContent).join("");
          else { const ve = c.getElementsByTagNameNS(XNS, "v")[0]; v = ve ? ve.textContent : ""; if (t === "s" && v) v = shared[+v]; }
          cells[idx] = v || "";
        }
        const keys = Object.keys(cells).map(Number);
        if (keys.length) rows.push(Array.from({length: Math.max(...keys) + 1}, (_, i) => cells[i] ?? ""));
      }
      out.push([sh.getAttribute("name"), rows]);
    }
    return out;
  }
  const xlsxText = sheets => sheets.filter(([n]) => !n.startsWith("_")).map(([n, rows]) =>
    [`[${n}]`, ...rows.map(r => r.map(v => String(v).trim()).filter(Boolean).join(" | ")).filter(Boolean), ""].join("\n")).join("\n").trim();

  // ================================================================ 텍스트 추출
  function decode(buf) {
    for (const enc of ["utf-8", "euc-kr", "utf-16le"]) { try { return new TextDecoder(enc, {fatal: true}).decode(buf).replace(/^﻿/, ""); } catch (e) { /* 다음 */ } }
    return new TextDecoder().decode(buf);
  }
  async function extractText(filename, buf) {
    const ext = (filename.match(/\.([^.]+)$/) || [])[1]?.toLowerCase() || "";
    let text;
    if (["txt", "md", "csv", "tsv", "json", "log"].includes(ext)) text = decode(buf);
    else if (["html", "htm"].includes(ext)) text = new DOMParser().parseFromString(decode(buf).replace(/<br\s*\/?>/gi, "\n"), "text/html").body.textContent;
    else if (ext === "docx") { const z = await unzip(buf); text = paragraphs(await z.read("word/document.xml")).join("\n"); }
    else if (ext === "hwpx") {
      const z = await unzip(buf), lines = [];
      for (const n of z.names.filter(n => /^Contents\/section\d+\.xml$/.test(n)).sort()) lines.push(...paragraphs(await z.read(n)));
      text = lines.filter((l, i) => i === 0 || lines[i - 1] !== l).join("\n");
    } else if (ext === "xlsx") text = xlsxText(await xlsxRead(buf));
    else if (ext === "pdf" || ext === "hwp") throw new UserError(`${ext.toUpperCase()} 는 웹 버전에서 읽을 수 없습니다. 한글에서 'HWPX' 또는 Word(DOCX)로 저장해 올리거나, 내용을 복사해 '텍스트 직접 붙여넣기'로 등록하세요.`);
    else throw new UserError(`지원하지 않는 형식입니다: .${ext} (지원: hwpx, docx, xlsx, txt, html)`);
    return text.replace(/[ \t]+\n/g, "\n").replace(/\n{3,}/g, "\n\n").trim();
  }
  async function sha256(buf) { return [...new Uint8Array(await crypto.subtle.digest("SHA-256", buf))].map(b => b.toString(16).padStart(2, "0")).join(""); }

  // ================================================================ DB 조작
  function saveCase(data, id) {
    const F = ["title", "kind", "status", "party", "case_no", "court", "due_date", "memo", "issues", "ai_prompt", "ai_answer", "ai_log", "response"];
    if (Array.isArray(data.ai_log)) data = {...data, ai_answer: data.ai_log.length ? data.ai_log[data.ai_log.length - 1].a || "" : ""};
    if ("response" in data || "title" in data) dirtyIndex = true;
    if (id) { const c = byId(S.cases, id); if (!c) throw new UserError("건이 없습니다"); for (const k of F) if (k in data) c[k] = data[k]; c.updated = now(); return c.id; }
    const c = {id: nextId("case"), title: "새 건", kind: "민원", status: "접수", party: "", case_no: "", court: "", due_date: "", memo: "", issues: [], ai_prompt: "", ai_answer: "", ai_log: [], response: "", created: now(), updated: now()};
    for (const k of F) if (k in data) c[k] = data[k];
    S.cases.push(c); return c.id;
  }
  const docLite = d => ({id: d.id, case_id: d.case_id, category: d.category, role: d.role, title: d.title, filename: d.filename, summary: d.summary, masked: d.masked, created: d.created});
  function relatedDocs(cid) { return S.links.filter(l => l.case_id === cid).map(l => byId(S.docs, l.doc_id)).filter(Boolean).map(docLite); }
  function getCase(id) {
    const c = byId(S.cases, id); if (!c) return null;
    return {...c, issues: [...(c.issues || [])], ai_log: [...(c.ai_log || [])], response: c.response || "", docs: S.docs.filter(d => d.case_id === c.id).map(docLite), related: relatedDocs(c.id),
      advices: S.advices.filter(a => a.case_id === c.id).sort((a, b) => b.id - a.id).map(a => ({id: a.id, title: a.title, engine: a.engine, created: a.created}))};
  }
  function listCases() {
    return S.cases.map(c => ({...c, n_docs: S.docs.filter(d => d.case_id === c.id).length, n_adv: S.advices.filter(a => a.case_id === c.id).length}))
      .sort((a, b) => (!a.due_date - !b.due_date) || (a.due_date || "").localeCompare(b.due_date || "") || b.updated.localeCompare(a.updated));
  }
  function deleteDoc(id) { S.chunks = S.chunks.filter(c => c.doc_id !== +id); S.links = S.links.filter(l => l.doc_id !== +id); S.docs = S.docs.filter(d => d.id !== +id); dirtyIndex = true; }
  function deleteCase(id) {
    id = +id;
    for (const d of S.docs.filter(d => d.case_id === id)) deleteDoc(d.id);
    S.advices = S.advices.filter(a => a.case_id !== id); S.links = S.links.filter(l => l.case_id !== id); S.cases = S.cases.filter(c => c.id !== id); dirtyIndex = true;
  }
  function linkDoc(cid, did, on = true) {
    S.links = S.links.filter(l => !(l.case_id === +cid && l.doc_id === +did));
    if (on) S.links.push({case_id: +cid, doc_id: +did});
  }
  function upsertLaw(law, no, title, content, effective = "", link = "", source = "") {
    let l = S.laws.find(x => x.law === law && x.article_no === String(no));
    if (!l) { l = {id: nextId("law"), law, article_no: String(no)}; S.laws.push(l); }
    Object.assign(l, {title, content, effective, link, source, fetched: now()}); dirtyIndex = true;
  }
  function saveFeed(items) {
    let n = 0;
    for (const it of items) {
      const f = S.feed.find(x => x.kind === it.kind && x.title === it.title && x.date === (it.date || ""));
      if (f) Object.assign(f, {link: it.link || "", meta: it.meta || {}, fetched: now()});
      else S.feed.push({id: nextId("feed"), kind: it.kind, title: it.title, date: it.date || "", link: it.link || "", meta: it.meta || {}, fetched: now()});
      n++;
    }
    return n;
  }
  function stats() {
    return {cases_open: S.cases.filter(c => !["대응완료", "종결"].includes(c.status)).length, cases: S.cases.length, docs: S.docs.length,
      precedents: S.docs.filter(d => ["판례", "가처분결정"].includes(d.category)).length, criteria: S.docs.filter(d => ["적격심사기준", "입찰공고문"].includes(d.category)).length,
      laws: S.laws.length, advices: S.advices.length};
  }
  function lawStats() {
    const m = new Map();
    for (const l of S.laws) { const x = m.get(l.law) || {law: l.law, n: 0, effective: ""}; x.n++; if ((l.effective || "") > x.effective) x.effective = l.effective; m.set(l.law, x); }
    return [...m.values()];
  }

  // ================================================================ 업로드
  async function ingest({filename, buf = null, text = null, category = "", case_id = null, title = "", role = "사건"}) {
    const cid = case_id ? +case_id : null;
    const digest = await sha256(buf || new TextEncoder().encode(text || ""));
    const dup = S.docs.find(d => d.sha256 === digest);
    if (dup) {
      if (cid && role === "관련") linkDoc(cid, dup.id);
      else if (cid && !dup.case_id) dup.case_id = cid;
      return {ok: true, duplicate: true, doc_id: dup.id, title: dup.title, category: dup.category};
    }
    if (buf && /\.xlsx$/i.test(filename)) { try { if ((await xlsxRead(buf)).some(([n]) => n === "_meta")) category = "사례DB"; } catch (e) { /* 일반 엑셀 */ } }
    if (text === null) { try { text = await extractText(filename, buf); } catch (e) { return {ok: false, error: e.message}; } }
    if (!text.trim()) return {ok: false, error: "텍스트가 없습니다(스캔 이미지일 수 있음)."};
    let masked; [text, masked] = mask(text);
    if (!CATEGORIES.includes(category)) {
      category = guessCategory(text, filename);
      const allowed = role === "사건" ? CASE_CATEGORIES : RELATED_CATEGORIES;
      if (!allowed.includes(category)) category = {"판례": "소장·신청서", "가처분결정": "소장·신청서", "민원": "기타", "소장·신청서": "판례"}[category] || "기타";
    }
    const s = summarize(text, category);
    if (category === "적격심사기준") s.criteria_items = criteriaItems(text);
    const own = role === "사건" ? cid : null;
    const d = {id: nextId("doc"), case_id: own, category, role, title: title || filename.replace(/\.[^.]+$/, ""), filename, sha256: digest, text, summary: s, masked, created: now()};
    S.docs.push(d);
    chunk(text, category).forEach(([heading, body], i) => S.chunks.push({id: nextId("chunk"), doc_id: d.id, no: i + 1, heading, body}));
    dirtyIndex = true;
    if (cid && role === "관련") linkDoc(cid, d.id);
    if (own && s.issues.length) {
      const c = byId(S.cases, cid);
      c.issues = uniq([...(c.issues || []), ...s.issues]).slice(0, 6);
      if (!c.case_no && s.case_nos.length) c.case_no = s.case_nos[0];
      if (!c.court && s.courts.length) c.court = s.courts[0];
    }
    return {ok: true, doc_id: d.id, category, title: d.title, summary: s, masked};
  }

  // ================================================================ 법령·피드 (GitHub Pages 의 공개 파일)
  const feedBase = () => new URL("../", location.href).href;
  async function fetchJson(name) {
    const r = await fetch(feedBase() + name, {cache: "no-store"});
    if (!r.ok) throw new Error(`${name} 를 받을 수 없습니다 (HTTP ${r.status})`);
    return r.json();
  }
  async function pullFeed() {
    const res = {};
    const f = await fetchJson("feed.json");
    res.feed = saveFeed((f.items || []).map(i => ({kind: i.kind, title: i.title, date: i.date || "", link: i.link || "", meta: {...(i.meta || {}), group: i.group || ""}})));
    try {
      const L = await fetchJson("laws.json"); let n = 0;
      for (const law of L.laws || []) for (const a of law.articles || []) { upsertLaw(law.name, a.article_no, a.title || "", a.content || "", law.effective || "", law.link || "", "번들 " + (L.generated || "")); n++; }
      res.laws = n;
    } catch (e) { res.laws_note = "법령 조문 묶음(laws.json)이 아직 없습니다 — GitHub 저장소에 LAW_OC 를 등록하면 매일 만들어집니다"; }
    return res;
  }
  function articleNo(art) {
    const m = art.match(/제(\d+)조(?:의(\d+))?/); return m ? m[1] + (m[2] ? "의" + m[2] : "") : "";
  }

  // ================================================================ 대응방안
  const PRECEDENT = ["판례", "가처분결정"], RULES = ["입찰공고문", "적격심사기준"];
  function gather(c) {
    const docs = c.docs.map(d => byId(S.docs, d.id));
    const text = docs.map(d => d.text).join("\n\n");
    const s = text ? summarize(text) : {issues: [], articles: []};
    s.issues = uniq([...(c.issues || []), ...(s.issues || [])]);
    const kws = keywordsFor(s, text + " " + c.title + " " + (c.memo || ""));
    return [docs, text, s, kws];
  }
  function merge(first, rest, limit) {
    const seen = new Set(), out = [];
    for (const h of [...first, ...rest]) { const k = h.chunk_id ? "c" + h.chunk_id : h.law_id ? "l" + h.law_id : "a" + h.advice_id; if (seen.has(k)) continue; seen.add(k); out.push(h); }
    return out.slice(0, limit);
  }
  function findBasis(c, s, kws) {
    const log = [], groups = uniq(kws.slice(0, 30)).map(tokens).filter(t => t.length);
    const rel = new Set(c.related.map(d => d.id));
    const B = {precedents: [], criteria: [], laws: [], past: [], external: []};
    if (groups.length) {
      const two = (kinds, limit) => merge(rel.size ? search({groups, mode: "or", kinds, limit, docIds: rel}) : [], search({groups, mode: "or", kinds, limit: limit * 3, excludeCase: c.id}), limit);
      B.precedents = two(PRECEDENT, 6); B.criteria = two(RULES, 8);
      B.past = merge(two(["사례DB"], 3), search({groups, mode: "or", kinds: ["자문"], limit: 5}).filter(p => p.case_id !== c.id), 4);
    }
    for (const d of c.related) {
      const bucket = PRECEDENT.includes(d.category) ? "precedents" : RULES.includes(d.category) ? "criteria" : "past";
      if (!B[bucket].some(h => h.doc_id === d.id)) { const ch = S.chunks.filter(x => x.doc_id === d.id).sort((a, b) => a.no - b.no)[0]; if (ch) B[bucket].push(resolve("chunk:" + ch.id)); }
    }
    const seen = new Set();
    for (const a of s.articles || []) {
      const no = articleNo(a.article); if (!a.law || !no) continue;
      const l = S.laws.find(x => x.law === a.law && x.article_no === no);
      if (l && !seen.has(l.id)) { seen.add(l.id); B.laws.push({title: `${l.law} 제${l.article_no}조`, heading: l.title, body: l.content, link: l.link, cited: true}); }
    }
    if (!S.laws.length) log.push("법령 조문이 없습니다 — 설정·데이터에서 '법령·피드 받기'를 누르세요");
    for (const h of groups.length ? search({groups, mode: "or", kinds: ["법령"], limit: 6}) : [])
      if (!seen.has(h.law_id)) B.laws.push({title: h.title, heading: h.heading || "", body: h.body, link: h.link || ""});
    B.laws = B.laws.slice(0, 8);
    if (!B.precedents.length && (s.issues || []).length) { // 내 판례가 없으면 최신 판례 피드에서 같은 쟁점 링크
      const kw = s.issues.flatMap(i => issuesCfg()[i] || [i]).map(k => k.replace(/\s/g, ""));
      B.external = S.feed.filter(f => f.kind !== "법령" && kw.some(k => (f.title + (f.meta?.group || "")).replace(/\s/g, "").includes(k))).slice(0, 6)
        .map(f => ({title: f.title, date: f.date, link: f.link}));
      if (B.external.length) log.push(`관련 판례가 없어 최신 판례 피드에서 ${B.external.length}건을 찾았습니다`);
    }
    return [B, log];
  }
  function compose(c, docs, s, B, log) {
    const pb = PLAYBOOK, kind = c.kind || "민원";
    const L = [`# ${c.title}`, "", `- 구분: ${kind} / 상태: ${c.status} / 상대방: ${c.party || "-"}`, `- 사건번호: ${c.court || ""} ${c.case_no || "-"} / 기한: ${c.due_date || "-"}`,
      `- 쟁점: ${(s.issues || []).join(", ") || "(자동 분류 없음 — 직접 입력)"}`, `- 작성일: ${today()} (초안 — 담당자 검토 전)`, "", "## 1. 사안 개요(사건자료 요약)", ""];
    if (!docs.length) L.push("※ 사건자료가 없습니다. ①단계에서 민원서·소장·신청서를 올리세요.");
    for (const d of docs) L.push(`### [${d.category}] ${d.title}`, summaryText(d.summary) || "(요약 없음)", "");
    L.push("## 2. 쟁점", "");
    for (const i of (s.issues || []).length ? s.issues : ["(쟁점 직접 기재)"]) L.push(`- **${i}**: ${(pb.issue_points || {})[i] || "검토 포인트를 기재"}`);
    L.push("", "## 3. 관련 규정", "", "### 3-1. 입찰공고문·적격심사기준");
    if (B.criteria.length) for (const x of B.criteria) { const hd = x.heading || ""; let body = x.body.trim(); if (hd && body.startsWith(hd)) body = body.slice(hd.length); L.push(`- [${x.title}] ${hd} — ${clip(body, 220) || "(제목만)"}`); }
    else L.push("- (관련 기준 미발견 — ②단계에서 입찰공고문·적격심사기준을 올리세요)");
    L.push("", "### 3-2. 법령");
    if (B.laws.length) { for (const a of B.laws) L.push(`- ${a.cited ? "★" : ""}${a.title} ${a.heading ? "(" + a.heading + ")" : ""} — ${clip(a.body, 260)}`); L.push("  (★ 사건자료에서 직접 인용된 조문. 현행 여부는 국가법령정보센터에서 최종 확인)"); }
    else L.push("- (법령 조문 없음 — 설정·데이터에서 '법령·피드 받기')");
    L.push("", "## 4. 관련 판례·결정례", "");
    for (const p of B.precedents) { const sm = (byId(S.docs, p.doc_id) || {}).summary || {}; L.push(`- ${sm.result ? `[${sm.result}] ` : ""}**${p.title}** (${p.category}) — ${clip(p.body, 220)}`); }
    if (B.external.length) { L.push("- 최신 판례 피드(원문 확인 후 필요하면 ②단계에 업로드):"); for (const e of B.external) L.push(`  - ${e.title} (${e.date}) ${e.link}`); }
    if (!B.precedents.length && !B.external.length) L.push("- (관련 판례 미발견 — ②단계에서 판례·가처분 결정문을 올리세요)");
    if (B.past.length) L.push("", "**과거 유사 사례·자문**", ...B.past.map(p => `- ${p.title} ${p.heading || ""} — ${clip(p.body, 160)}`));
    L.push("", "## 5. 검토의견", "", "- 사실관계: (확인된 사실 / 다툼 있는 사실 구분)", "- 당사 조치의 근거: (3항 중 적용 조항과 공고문 기재 내용 대조)",
      "- 상대방 주장의 타당성: (4항 판례의 판단기준 적용 — 유리/불리 요소)", "- 결론(안): 수용 / 일부 수용 / 불수용", "  ※ ③단계 'Gemini 검토의견'을 받으면 엑셀·Word 에 함께 저장됩니다.", "", "## 6. 대응방안", "");
    const byKind = pb.by_kind || {};
    for (const st of byKind[kind] || byKind["민원"] || []) L.push("- [ ] " + st);
    for (const i of s.issues || []) for (const st of (pb.issue_actions || {})[i] || []) L.push(`- [ ] (${i}) ${st}`);
    if (log.length) L.push("", "## 7. 처리 로그", "", ...log.map(x => "- " + x));
    L.push("", "> 자동 조립된 초안입니다. 조문·판례는 원문 확인 후 인용하십시오.");
    return L.join("\n");
  }
  function anonymize(text, parties) {
    const labels = {};
    for (const p of parties) {
      const name = p.name.trim(); if (name.length < 2 || name in labels) continue;
      const n = Object.values(labels).filter(v => v.startsWith(p.role)).length + 1;
      labels[name] = p.role + "ABCDEFGHIJ"[Math.min(n, 10) - 1];
    }
    for (const name of Object.keys(labels).sort((a, b) => b.length - a.length)) text = text.split(name).join(labels[name]);
    text = mask(text)[0]
      .replace(/(연락처|전화|휴대폰|이메일|계좌)\s*[:：]?\s*\S*\*+\S*/g, "").replace(/\S*\*{3,}\S*/g, "").replace(/^\s*-\s*$\n?/gm, "");
    for (const lab of new Set(Object.values(labels))) text = text.replace(new RegExp(reEsc(lab.replace(/[A-J]$/, "")) + "\\s+" + reEsc(lab), "g"), lab);
    return text;
  }
  function build(caseId) {
    const c = getCase(caseId); if (!c) throw new UserError("건이 없습니다");
    const [docs, , s, kws] = gather(c), [B, log] = findBasis(c, s, kws);
    const body = compose(c, docs, s, B, log), title = `${c.title} 대응검토(${today()})`;
    const slim = {}; for (const [k, v] of Object.entries(B)) slim[k] = v.map(x => ({title: x.title, heading: x.heading, doc_id: x.doc_id, link: x.link, category: x.category, date: x.date}));
    const a = {id: nextId("adv"), case_id: c.id, title, body, basis: slim, engine: "규칙기반", created: now()};
    S.advices.push(a); dirtyIndex = true;
    const raw = byId(S.cases, c.id); if (raw.status === "접수") raw.status = "검토중"; raw.updated = now();
    return {advice_id: a.id, title, body, basis: slim, log};
  }

  // ================================================================ 간단 프롬프트 + Gemini 첨부 자료 파일
  const allDocs = c => [...c.docs.map(d => ["사건자료", byId(S.docs, d.id)]), ...c.related.map(d => ["관련문서", byId(S.docs, d.id)])].filter(x => x[1]);
  const partiesOf = (c, docs) => [...docs.flatMap(d => (d.summary || {}).parties || []), ...(c.party ? [{role: "상대방", name: c.party}] : [])];
  function simplePrompt(caseId) {
    const c = getCase(caseId); if (!c) throw new UserError("건이 없습니다");
    const items = allDocs(c);
    const L = ["너는 공기업 계약부서의 법무 검토를 돕는 조력자야. 첨부한 파일의 자료만 근거로 검토해줘.", "",
      `[건] ${c.title} (${c.kind})${c.due_date ? " / 기한 " + c.due_date : ""}`, "[첨부 자료] 파일 1개에 아래 자료가 순서대로 들어 있어",
      ...(items.length ? items.map(([role, d], i) => `${i + 1}. ${role} · ${d.category} · ${d.title}`) : ["(자료 없음)"])];
    if (c.memo) L.push("[담당자 메모] " + c.memo.trim());
    L.push("", "[요청]", "1) 사건자료(민원·소장 등)의 주장과 요구사항을 요약해줘",
      "2) 관련문서(입찰공고문·적격심사기준·판례 등)에 비추어 쟁점별로 검토해줘 — 근거가 된 자료 번호와 조항을 표시",
      "3) 결론(수용 / 일부 수용 / 불수용)과 회신·대응 방안을 제시해줘",
      "자료에 없는 조문 번호·판례·사실은 만들지 말고 '추가 확인 필요'로 표시해줘. 한국어로 답해줘.");
    return anonymize(L.join("\n"), partiesOf(c, items.map(x => x[1])));
  }
  function materials(caseId) {
    const c = getCase(caseId); if (!c) throw new UserError("건이 없습니다");
    const items = allDocs(c); if (!items.length) throw new UserError("①·②단계에 올린 자료가 없습니다");
    const L = [`[${c.title}] Gemini 검토용 자료 — 개인정보 마스킹·당사자 가명처리본 (${today()})`, ""], bar = "=".repeat(60);
    items.forEach(([role, d], i) => L.push(bar, `[자료 ${i + 1}] ${role} · ${d.category} · ${d.title}`, bar, d.text.trim(), ""));
    const text = anonymize(L.join("\n"), partiesOf(c, items.map(x => x[1])));
    return {name: safeName(c.title + "_Gemini첨부자료") + ".txt", blob: new Blob(["\ufeff" + text], {type: "text/plain;charset=utf-8"})};
  }

  // ================================================================ 엑셀 사례DB · Word
  function sumRows(docs) {
    const rows = [["분류", "제목(파일)", "사건번호", "법원", "당사자", "결과", "쟁점", "인용 조문", "주요 내용(주문·취지·요지)", "핵심 문장"]];
    for (const d of docs) {
      const s = d.summary || {};
      rows.push([d.category, `${d.title} (${d.filename || ""})`, (s.case_nos || []).join(", "), (s.courts || []).join(", "), (s.parties || []).map(p => p.role + " " + p.name).join(", "),
        s.result || "", (s.issues || []).join(", "), (s.articles || []).map(a => (a.law + " " + a.article).trim()).join(", "),
        Object.entries(s.sections || {}).map(([k, v]) => `[${k}] ${ws(v)}`).join("\n"), (s.key_sentences || []).map(x => "· " + ws(x)).join("\n")]);
    }
    return rows;
  }
  const safeName = s => s.replace(/[\\/:*?"<>|\s]+/g, "_").slice(0, 80);
  async function caseWorkbook(caseId) {
    const c = getCase(caseId); if (!c) throw new UserError("건이 없습니다");
    const docs = c.docs.map(d => byId(S.docs, d.id)), related = c.related.map(d => byId(S.docs, d.id));
    const adv = c.advices.length ? byId(S.advices, c.advices[0].id) : null;
    if (!docs.length && !related.length && !c.ai_log.length && !c.response) throw new UserError("저장할 내용이 없습니다 — ①·②단계 자료나 Gemini 대화 기록을 먼저 넣으세요");
    const overview = [["항목", "내용"], ["건명", c.title], ["구분", c.kind], ["상태", c.status], ["상대방", c.party], ["법원·사건번호", `${c.court} ${c.case_no}`.trim()],
      ["기한", c.due_date], ["쟁점", c.issues.join(", ")], ["메모", c.memo], ["사건자료", docs.length + "건"], ["관련문서", related.length + "건"], ["Gemini 대화", c.ai_log.length + "회"], ["저장일", today()]];
    const step3 = [["구분", "내용"], ["최종 대응방안", c.response || "(미작성)"]];
    if (adv) for (const sec of adv.body.split(/\n(?=## )/)) { const lines = sec.trim().split("\n"); if (lines[0]) step3.push(["(참고 초안) " + lines[0].replace(/^#+\s*/, "").trim(), lines.slice(1).join("\n").trim()]); }
    const talk = [["순번", "일시", "질문(프롬프트)", "Gemini 답변"], ...c.ai_log.map((x, i) => [i + 1, x.at || "", x.q || "", x.a || ""])];
    const w = [14, 40, 16, 16, 24, 10, 20, 30, 60, 60];
    const blob = await xlsxWrite([["개요", overview], ["1_사건자료", sumRows(docs)], ["2_관련문서", sumRows(related)], ["3_대응방안", step3], ["4_Gemini대화", talk],
      ["_meta", [["key", "value"], ["format", "lawdesk-lite-casedb"], ["version", "1"], ["case_id", c.id]]]],
      {"개요": [18, 90], "3_대응방안": [24, 110], "4_Gemini대화": [6, 17, 60, 90], "1_사건자료": w, "2_관련문서": w});
    return {name: safeName(`${c.title}_${today().replace(/-/g, "")}`) + ".xlsx", blob};
  }
  const FONT = '<w:rFonts w:ascii="맑은 고딕" w:eastAsia="맑은 고딕" w:hAnsi="맑은 고딕"/>';
  function docxPara(line) {
    let size = null, bold = false, indent = 0, m;
    if ((m = line.match(/^(#{1,3})\s+(.*)/))) { size = {1: 32, 2: 26, 3: 22}[m[1].length]; bold = true; line = m[2]; }
    else if (line.startsWith("- [ ] ")) { line = "☐ " + line.slice(6); indent = 300; }
    else if (line.startsWith("- ")) { line = "• " + line.slice(2); indent = 300; }
    else if (line.startsWith("  - ")) { line = "◦ " + line.slice(4); indent = 600; }
    else if (line.startsWith("> ")) line = line.slice(2);
    const runs = line.split("**").map((part, i) => part ? `<w:r><w:rPr>${FONT}${bold || i % 2 ? "<w:b/>" : ""}${size ? `<w:sz w:val="${size}"/>` : ""}</w:rPr><w:t xml:space="preserve">${xesc(part)}</w:t></w:r>` : "").join("");
    return `<w:p><w:pPr><w:spacing w:after="80"/>${indent ? `<w:ind w:left="${indent}"/>` : ""}</w:pPr>${runs}</w:p>`;
  }
  async function caseDocx(caseId) {
    const c = getCase(caseId); if (!c) throw new UserError("건이 없습니다");
    const L = [`# ${c.title}`, "", `- 구분: ${c.kind} / 상태: ${c.status} / 기한: ${c.due_date || "-"}`,
      "- 사건자료: " + (c.docs.map(d => d.title).join(", ") || "없음"), "- 관련문서: " + (c.related.map(d => d.title).join(", ") || "없음"), "",
      "## 최종 대응방안", "", ...(c.response || "(미작성)").split("\n"), ""];
    if (c.memo) L.push("## 담당자 메모", "", c.memo, "");
    L.push("## Gemini 대화 기록", "");
    c.ai_log.forEach((x, i) => L.push(`### ${i + 1}회 (${x.at || ""})`, "**질문**", ...(x.q || "").split("\n"), "", "**Gemini 답변**", ...(x.a || "").split("\n"), ""));
    if (!c.ai_log.length) L.push("(기록 없음)");
    const doc = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>${L.map(docxPara).join("")}<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1440" w:right="1200" w:bottom="1440" w:left="1200"/></w:sectPr></w:body></w:document>`;
    const blob = await zip([
      ["[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>'],
      ["_rels/.rels", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>'],
      ["word/document.xml", doc]]);
    return {name: safeName(c.title + "_검토기록") + ".docx", blob};
  }

  // ================================================================ 백업
  function backupBlob() {
    return {name: `LawDeskLite_백업_${today().replace(/-/g, "")}.json`, blob: new Blob([JSON.stringify({format: "lawdesk-lite-backup", version: 1, saved: now(), state: S})], {type: "application/json"})};
  }
  async function restore(file) {
    const j = JSON.parse(await file.text());
    if (j.format !== "lawdesk-lite-backup" || !j.state) throw new UserError("LawDesk Lite 백업 파일이 아닙니다");
    S = Object.assign(EMPTY(), j.state); dirtyIndex = true; await save();
    return {cases: S.cases.length, docs: S.docs.length};
  }

  // ================================================================ API (서버판과 같은 경로·응답)
  const routes = [];
  const R = (m, p, fn, mut = true) => routes.push([m, new RegExp("^" + p + "$"), fn, mut]);
  R("GET", "/api/status", () => ({version: VERSION, org: S.settings.org_name || "", mode: "web", online: navigator.onLine, stats: stats(), categories: CATEGORIES,
    case_categories: CASE_CATEGORIES, related_categories: RELATED_CATEGORIES, gemini_urls: S.settings.gemini_urls || GEMINI, issues: Object.keys(issuesCfg()),
    case_kinds: CASE_KINDS, statuses: STATUSES}), false);
  R("GET", "/api/cases", () => ({items: listCases()}), false);
  R("POST", "/api/cases", (q, b) => ({id: saveCase(b)}));
  R("GET", "/api/cases/(\\d+)", (q, b, i) => getCase(+i) || Promise.reject(new UserError("없음")), false);
  R("PUT", "/api/cases/(\\d+)", (q, b, i) => ({id: saveCase(b, +i)}));
  R("DELETE", "/api/cases/(\\d+)", (q, b, i) => (deleteCase(+i), {ok: true}));
  R("POST", "/api/cases/(\\d+)/advise", (q, b, i) => build(+i));
  R("POST", "/api/cases/(\\d+)/prompt", (q, b, i) => { const p = simplePrompt(+i); byId(S.cases, +i).ai_prompt = p; return {prompt: p}; });
  R("POST", "/api/cases/(\\d+)/link", (q, b, i) => (linkDoc(+i, +b.doc_id, b.on !== false), {ok: true}));
  R("POST", "/api/upload", (q, b) => ingest(b));
  R("GET", "/api/docs", q => ({items: S.docs.filter(d => !q.category || d.category === q.category).sort((a, b) => b.id - a.id).map(docLite)}), false);
  R("GET", "/api/docs/(\\d+)", (q, b, i) => { const d = byId(S.docs, +i); if (!d) throw new UserError("없음"); return {...d}; }, false);
  R("PUT", "/api/docs/(\\d+)", (q, b, i) => { const d = byId(S.docs, +i); for (const k of ["case_id", "category", "title"]) if (k in b) d[k] = b[k]; dirtyIndex = true; return {ok: true}; });
  R("DELETE", "/api/docs/(\\d+)", (q, b, i) => (deleteDoc(+i), {ok: true}));
  R("GET", "/api/search", q => ({items: search({query: q.q || "", mode: q.mode || "and", kinds: (q.kinds || "").split(",").filter(Boolean), limit: 30})}), false);
  R("GET", "/api/advices/(\\d+)", (q, b, i) => { const a = byId(S.advices, +i); if (!a) throw new UserError("없음"); return {...a}; }, false);
  R("PUT", "/api/advices/(\\d+)", (q, b, i) => { const a = byId(S.advices, +i); if ("body" in b) a.body = b.body; if ("title" in b) a.title = b.title; dirtyIndex = true; return {ok: true}; });
  R("GET", "/api/feed", () => ({items: [...S.feed].sort((a, b) => (b.date || "").localeCompare(a.date || "") || b.id - a.id).slice(0, 200)}), false);
  R("POST", "/api/feed/pull", () => pullFeed());
  R("GET", "/api/laws", () => ({laws: lawStats()}), false);
  R("GET", "/api/settings", () => ({...S.settings}), false);
  R("POST", "/api/settings", (q, b) => { for (const k of ["org_name", "gemini_urls"]) if (k in b) S.settings[k] = b[k]; return {ok: true}; });

  let queue = Promise.resolve();
  async function api(path, method = "GET", body = {}) {
    const u = new URL(path, location.href), q = Object.fromEntries(u.searchParams);
    for (const [m, rx, fn, mut] of routes) {
      const mm = u.pathname.match(rx);
      if (m !== method || !mm) continue;
      const run = async () => {
        try { const r = await fn(q, body || {}, ...mm.slice(1)); if (mut) await save(); return r; }
        catch (e) { if (!(e instanceof UserError)) console.error(e); throw new Error(e.message || String(e)); }
      };
      return mut ? (queue = queue.then(run, run)) : run();   // 쓰기 작업은 순서대로
    }
    throw new Error("not found: " + method + " " + u.pathname);
  }
  async function file(kind, id) {
    if (kind === "xlsx") return caseWorkbook(+id);
    if (kind === "docx") return caseDocx(+id);
    if (kind === "materials") return materials(+id);
    if (kind === "backup") return backupBlob();
    throw new Error("unknown");
  }
  async function init() {
    const [w, p] = await Promise.all([fetch("watch.json").then(r => r.json()), fetch("playbook.json").then(r => r.json())]);
    WATCH = w; PLAYBOOK = p;
    await load();
    try { await navigator.storage?.persist?.(); } catch (e) { /* 무시 */ }
    if (!S.feed.length && navigator.onLine) { try { await pullFeed(); await save(); } catch (e) { console.warn(e); } }
  }
  return {init, api, file, restore, _test: {simplePrompt, tokens, summarize, mask, anonymize, chunk, guessCategory, xlsxRead, xlsxWrite, zip, extractText, get S() { return S; }}};
})();
