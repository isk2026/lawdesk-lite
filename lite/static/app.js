// LawDesk Lite — 순수 JS (외부 라이브러리·CDN 없음)
const $ = (s, el = document) => el.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
let ST = {}; // /api/status
let CUR = {case: null, advice: null};

async function api(path, method = "GET", body) {
  const opt = {method, headers: {"X-Requested-With": "lite"}};
  if (body !== undefined) { opt.headers["Content-Type"] = "application/json"; opt.body = JSON.stringify(body); }
  const r = await fetch(path, opt);
  const j = await r.json().catch(() => ({error: "응답 오류"}));
  if (!r.ok) throw new Error(j.error || r.status);
  return j;
}
function toast(msg, ms = 3500) { const t = $("#toast"); t.textContent = msg; t.style.display = "block"; clearTimeout(t._h); t._h = setTimeout(() => t.style.display = "none", ms); }
function dday(d) {
  if (!d) return "";
  const diff = Math.round((new Date(d) - new Date(new Date().toDateString())) / 864e5);
  const cls = diff < 0 ? "late" : diff <= 3 ? "soon" : "";
  return `<span class="dday ${cls}">${diff < 0 ? "D+" + (-diff) : diff === 0 ? "D-day" : "D-" + diff}</span>`;
}
const opts = (arr, sel) => arr.map(v => `<option ${v === sel ? "selected" : ""}>${esc(v)}</option>`).join("");
const fileB64 = f => new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(r.result.split(",")[1]); r.onerror = no; r.readAsDataURL(f); });

async function refreshStatus() {
  ST = await api("/api/status");
  $("#org").textContent = ST.org || "";
  const on = ST.online, color = on ? "#32d583" : "#f79009";
  $("#mode").innerHTML = `<span class="dot" style="background:${color}"></span>${ST.mode} ${on ? "(외부 접속 허용)" : "(외부 접속 차단)"}<br><span class="small">LLM: ${ST.llm.enabled ? ST.llm.provider : "미사용"}</span>`;
}

// ------------------------------------------------------------------ 라우팅
const VIEWS = {home, cases, library, search, settings};
function go(view, arg) {
  const h = view + (arg ? "/" + arg : "");
  if (location.hash.slice(1) === h) render(); else location.hash = h;
}
function render() {
  let [v, a] = location.hash.slice(1).split("/");
  if (!VIEWS[v]) v = "home";
  document.querySelectorAll(".nav a").forEach(x => x.classList.toggle("on", x.dataset.view === v));
  VIEWS[v](a).catch(e => { $("#main").innerHTML = `<div class="card">오류: ${esc(e.message)}</div>`; });
}
document.querySelectorAll(".nav a").forEach(a => a.onclick = () => go(a.dataset.view));
$("#mode").onclick = () => go("settings");

// ------------------------------------------------------------------ 대시보드
async function home() {
  await refreshStatus();
  const s = ST.stats;
  const [cs, feed] = await Promise.all([api("/api/cases"), api("/api/feed")]);
  const open = cs.items.filter(c => !["대응완료", "종결"].includes(c.status)).slice(0, 12);
  const laws = feed.items.filter(f => f.kind === "법령"), cases_ = feed.items.filter(f => f.kind !== "법령").slice(0, 15);
  $("#main").innerHTML = `
  <h1>대시보드</h1>
  <div class="card row"><input id="q" placeholder="판례·가처분결정·적격심사기준·법령·과거 자문 통합검색 (예: 실적 공동수급, 적격심사 배점)" style="flex:1">
    <button id="qb">검색</button><button class="ghost" id="nc">+ 새 건 등록</button></div>
  <div class="grid g4">
    <div class="card kpi">${s.cases_open}<small>진행 중인 건</small></div>
    <div class="card kpi">${s.precedents}<small>판례·가처분 결정</small></div>
    <div class="card kpi">${s.criteria}<small>적격심사기준·공고문</small></div>
    <div class="card kpi">${s.laws}<small>법령 조문 캐시 · 자문 ${s.advices}건</small></div>
  </div>
  <div class="grid g2">
    <div class="card"><h2>진행 중인 건 (기한순)</h2>
      ${open.length ? `<table><tr><th>기한</th><th>건명</th><th>구분</th><th>상태</th></tr>${open.map(c => `
        <tr style="cursor:pointer" onclick="go('cases',${c.id})"><td>${dday(c.due_date)} <span class="small muted">${esc(c.due_date)}</span></td>
        <td>${esc(c.title)}</td><td><span class="tag">${esc(c.kind)}</span></td><td><span class="tag blue">${esc(c.status)}</span></td></tr>`).join("")}</table>`
        : `<p class="muted">등록된 건이 없습니다. 민원·소장이 오면 '새 건 등록'.</p>`}
    </div>
    <div class="card"><h2>최신 판례·해석례 <span class="small muted">(피드)</span></h2>
      ${cases_.length ? cases_.map(f => `<div class="hit"><div class="t small"><a href="${esc(f.link)}" target="_blank" rel="noopener">${esc(f.title)}</a></div>
        <div class="small muted">${esc(f.date)} · ${esc(f.kind)} · ${esc(f.meta.group || "")}</div></div>`).join("")
        : `<p class="muted small">피드가 없습니다. 설정·데이터 → '피드 받기'(온라인) 또는 feed.json 반입(내부망).</p>`}
    </div>
  </div>
  <div class="card"><h2>법령 바로가기 <span class="small muted">(국가법령정보센터 현행 링크 · 시행일)</span></h2>
    ${laws.length ? `<table>${laws.map(f => `<tr><td><span class="tag">${esc(f.meta.group || "")}</span></td>
      <td><a href="${esc(f.link)}" target="_blank" rel="noopener">${esc(f.title)}</a></td><td class="small muted">${esc(f.meta["시행일"] || f.date || "")}</td></tr>`).join("")}</table>`
      : `<p class="muted small">피드 반입 후 표시됩니다.</p>`}
  </div>`;
  $("#qb").onclick = () => go("search", encodeURIComponent($("#q").value));
  $("#q").onkeydown = e => e.key === "Enter" && $("#qb").click();
  $("#nc").onclick = newCase;
}

async function newCase() {
  const r = await api("/api/cases", "POST", {title: "새 건 " + new Date().toLocaleDateString(), kind: "민원"});
  go("cases", r.id);
}

// ------------------------------------------------------------------ 건별 대응
async function cases(id) {
  if (!ST.stats) await refreshStatus();
  const cs = await api("/api/cases");
  id = id ? +id : (CUR.case || (cs.items[0] && cs.items[0].id));
  $("#main").innerHTML = `<h1>건별 대응 <span class="small muted">민원·피소·가처분 1건 = 자료 업로드 → 요약 → 근거 매칭 → 대응방안</span></h1>
  <div class="split"><div class="card"><div class="row" style="margin-bottom:8px"><button id="nc">+ 새 건</button>
    <select id="flt" style="width:auto"><option value="">전체</option>${opts(ST.statuses)}</select></div>
    <ul class="list" id="clist"></ul></div><div id="cdetail"></div></div>`;
  const draw = f => $("#clist").innerHTML = cs.items.filter(c => !f || c.status === f).map(c => `
    <li data-id="${c.id}" class="${c.id === id ? "on" : ""}"><div>${esc(c.title)}</div>
    <div class="small muted">${dday(c.due_date)} <span class="tag">${esc(c.kind)}</span><span class="tag blue">${esc(c.status)}</span> 자료 ${c.n_docs} · 자문 ${c.n_adv}</div></li>`).join("") || `<li class="muted">건이 없습니다</li>`;
  draw("");
  $("#flt").onchange = e => draw(e.target.value);
  $("#clist").onclick = e => { const li = e.target.closest("li[data-id]"); if (li) go("cases", li.dataset.id); };
  $("#nc").onclick = newCase;
  if (id) caseDetail(id);
}

async function caseDetail(id) {
  CUR.case = id;
  const c = await api("/api/cases/" + id);
  $("#cdetail").innerHTML = `
  <div class="card"><div class="grid g3">
    <div><label>건명</label><input id="f_title" value="${esc(c.title)}"></div>
    <div><label>구분</label><select id="f_kind">${opts(ST.case_kinds, c.kind)}</select></div>
    <div><label>상태</label><select id="f_status">${opts(ST.statuses, c.status)}</select></div>
    <div><label>상대방(민원인·원고·채권자)</label><input id="f_party" value="${esc(c.party)}"></div>
    <div><label>법원 / 사건번호</label><div class="row"><input id="f_court" value="${esc(c.court)}" style="flex:1"><input id="f_case_no" value="${esc(c.case_no)}" style="flex:1"></div></div>
    <div><label>기한 (회신·답변서·심문기일)</label><input type="date" id="f_due_date" value="${esc(c.due_date)}"></div>
  </div>
  <label>쟁점 (자동 분류 + 직접 선택)</label><div class="row" id="f_issues">${ST.issues.map(i => `<label class="tag" style="cursor:pointer;margin:0"><input type="checkbox" value="${esc(i)}" ${c.issues.includes(i) ? "checked" : ""} style="width:auto;margin-right:3px">${esc(i)}</label>`).join("")}</div>
  <label>메모 (사실관계·요구사항 요지)</label><textarea id="f_memo" style="min-height:60px">${esc(c.memo)}</textarea>
  <div class="row" style="margin-top:10px"><button id="save">저장</button><button class="danger" id="del">건 삭제</button></div></div>

  <div class="card"><h2>① 민원서·소장·신청서 업로드 → 자동 요약</h2>
    <div class="row" style="margin-bottom:8px"><select id="ucat" style="width:auto">${opts(["(자동 판별)", ...ST.categories])}</select>
    <label style="margin:0"><input type="checkbox" id="ullm" style="width:auto" ${ST.llm.enabled ? "" : "disabled"}> LLM 요약 추가</label>
    <span class="small muted">개인정보(주민번호·연락처·계좌)는 저장 전 자동 마스킹</span></div>
    <div class="drop" id="drop">파일을 끌어 놓거나 클릭 (HWPX·DOCX·TXT·PDF*·HWP*) — 여러 개 가능<input type="file" id="file" multiple hidden></div>
    <details style="margin-top:8px"><summary class="small">텍스트 직접 붙여넣기</summary><textarea id="ptext" placeholder="민원 내용을 붙여넣기"></textarea><button class="ghost" id="pbtn">붙여넣기 등록</button></details>
    <div id="docs">${c.docs.map(d => `<div class="hit"><div class="row"><span class="tag orange">${esc(d.category)}</span><b>${esc(d.title)}</b>
      ${Object.keys(d.masked).length ? `<span class="tag red">마스킹 ${Object.entries(d.masked).map(([k, v]) => k + v).join(", ")}</span>` : ""}
      <a class="small" href="#library/${d.id}">원문</a></div><pre class="sum">${esc(sumText(d.summary))}</pre></div>`).join("") || `<p class="muted small">아직 자료가 없습니다.</p>`}</div>
  </div>

  <div class="card"><h2>② 대응방안·자문 초안 생성</h2>
    <p class="small muted">근거: 자료실의 판례·가처분결정 → 적격심사기준 → 법령 캐시 → (없으면, 온라인일 때) 법제처 국가계약법령·판례 검색 → 과거 자문</p>
    <div class="row"><button id="adv">대응방안 생성</button>
    <label style="margin:0"><input type="checkbox" id="allm" style="width:auto" ${ST.llm.enabled ? "" : "disabled"}> 검토의견을 LLM으로 작성 ${ST.llm.enabled ? "" : `<span class="muted">(${esc(ST.llm.reason || "")})</span>`}</label></div>
    <div id="advlog" class="small muted"></div>
    <ul class="list" id="advlist">${c.advices.map(a => `<li data-id="${a.id}">${esc(a.title)} <span class="small muted">${esc(a.created)} · ${esc(a.engine)}</span></li>`).join("")}</ul>
    <div id="adved"></div></div>`;

  $("#save").onclick = async () => {
    const b = {};
    ["title", "kind", "status", "party", "court", "case_no", "due_date", "memo"].forEach(k => b[k] = $("#f_" + k).value);
    b.issues = [...document.querySelectorAll("#f_issues input:checked")].map(x => x.value);
    await api("/api/cases/" + id, "PUT", b); toast("저장했습니다"); cases(id);
  };
  $("#del").onclick = async () => { if (!confirm("이 건과 첨부 자료·자문을 삭제할까요?")) return; await api("/api/cases/" + id, "DELETE"); CUR.case = null; cases(); };
  const up = async files => {
    for (const f of files) {
      toast("처리 중: " + f.name, 60000);
      const cat = $("#ucat").value.startsWith("(") ? "" : $("#ucat").value;
      try {
        const r = await api("/api/upload", "POST", {filename: f.name, data: await fileB64(f), category: cat, case_id: id, use_llm: $("#ullm").checked});
        toast(r.ok ? (r.duplicate ? "이미 등록된 자료(연결만 함): " : "등록: ") + f.name : "실패: " + r.error);
      } catch (e) { toast("실패: " + e.message); }
    }
    caseDetail(id);
  };
  dropzone($("#drop"), $("#file"), up);
  $("#pbtn").onclick = async () => {
    const t = $("#ptext").value.trim(); if (!t) return;
    const r = await api("/api/upload", "POST", {filename: "붙여넣기_" + Date.now() + ".txt", text: t, category: $("#ucat").value.startsWith("(") ? "민원" : $("#ucat").value, case_id: id});
    toast(r.ok ? "등록했습니다" : r.error); caseDetail(id);
  };
  $("#adv").onclick = async e => {
    e.target.disabled = true; $("#advlog").textContent = "근거 검색·조립 중…";
    try {
      const r = await api(`/api/cases/${id}/advise`, "POST", {use_llm: $("#allm").checked});
      $("#advlog").innerHTML = r.log.map(esc).join("<br>");
      await caseDetail(id); openAdvice(r.advice_id);
    } catch (err) { $("#advlog").textContent = "실패: " + err.message; } finally { e.target.disabled = false; }
  };
  $("#advlist").onclick = e => { const li = e.target.closest("li[data-id]"); if (li) openAdvice(+li.dataset.id); };
  if (CUR.advice && c.advices.some(a => a.id === CUR.advice)) openAdvice(CUR.advice);
}

async function openAdvice(aid) {
  CUR.advice = aid;
  document.querySelectorAll("#advlist li").forEach(li => li.classList.toggle("on", +li.dataset.id === aid));
  const a = await api("/api/advices/" + aid);
  $("#adved").innerHTML = `<label>제목</label><input id="a_title" value="${esc(a.title)}">
    <label>본문 (Markdown — 수정 후 저장하면 다음 건 검색에 반영)</label><textarea class="editor" id="a_body">${esc(a.body)}</textarea>
    <div class="row" style="margin-top:8px"><button id="a_save">저장</button>
    <a class="btn" href="/api/advices/${aid}/export?fmt=docx">Word(.docx) 받기</a>
    <a class="btn" style="background:#475467" href="/api/advices/${aid}/export?fmt=md">.md 받기</a>
    <button class="ghost" id="a_copy">복사</button><button class="danger" id="a_del">삭제</button></div>`;
  $("#a_save").onclick = async () => { await api("/api/advices/" + aid, "PUT", {title: $("#a_title").value, body: $("#a_body").value}); toast("저장했습니다"); };
  $("#a_copy").onclick = () => { navigator.clipboard.writeText($("#a_body").value); toast("복사했습니다"); };
  $("#a_del").onclick = async () => { if (!confirm("삭제할까요?")) return; await api("/api/advices/" + aid, "DELETE"); CUR.advice = null; caseDetail(CUR.case); };
}

function sumText(s) {
  if (!s || !Object.keys(s).length) return "";
  const L = [];
  if ((s.courts || []).length || (s.case_nos || []).length) L.push("· 사건: " + [...(s.courts || []).slice(0, 1), ...(s.case_nos || []).slice(0, 2)].join(" "));
  if ((s.parties || []).length) L.push("· 당사자: " + s.parties.slice(0, 4).map(p => p.role + " " + p.name).join(", "));
  if (s.result) L.push("· 결과: " + s.result);
  if ((s.issues || []).length) L.push("· 쟁점: " + s.issues.join(", "));
  for (const [k, v] of Object.entries(s.sections || {})) L.push(`· ${k}: ${v.replace(/\s+/g, " ").slice(0, 300)}`);
  if ((s.articles || []).length) L.push("· 인용 조문: " + s.articles.slice(0, 8).map(a => (a.law + " " + a.article).trim()).join(", "));
  if ((s.key_sentences || []).length) L.push("· 핵심 문장:\n" + s.key_sentences.map(x => "   - " + x.replace(/\s+/g, " ").slice(0, 220)).join("\n"));
  if (s.llm) L.push("· AI 요약: " + s.llm);
  if (s.llm_error) L.push("· (LLM 요약 생략: " + s.llm_error + ")");
  return L.join("\n");
}

function dropzone(zone, input, handler) {
  zone.onclick = () => input.click();
  input.onchange = () => handler([...input.files]);
  zone.ondragover = e => { e.preventDefault(); zone.classList.add("over"); };
  zone.ondragleave = () => zone.classList.remove("over");
  zone.ondrop = e => { e.preventDefault(); zone.classList.remove("over"); handler([...e.dataTransfer.files]); };
}

// ------------------------------------------------------------------ 자료실 (판례·가처분·적격심사기준)
async function library(docId) {
  if (!ST.stats) await refreshStatus();
  if (docId) return docView(+docId);
  const tab = library._tab || "";
  const r = await api("/api/docs" + (tab ? "?category=" + encodeURIComponent(tab) : ""));
  $("#main").innerHTML = `<h1>자료실 <span class="small muted">판례·가처분 결정·적격심사기준·공고문을 쌓아두면 모든 건의 근거로 자동 매칭</span></h1>
  <div class="card"><div class="row" style="margin-bottom:8px"><b>업로드 분류</b><select id="lcat" style="width:auto">${opts(["판례", "가처분결정", "적격심사기준", "기타"], "판례")}</select>
    <label style="margin:0"><input type="checkbox" id="lllm" style="width:auto" ${ST.llm.enabled ? "" : "disabled"}> LLM 요약 추가</label></div>
    <div class="drop" id="ldrop">결정문·판결문·적격심사 세부기준·입찰공고문 파일을 끌어 놓기</div><input type="file" id="lfile" multiple hidden></div>
  <div class="card"><div class="tabs">${["", ...ST.categories].map(c => `<a data-c="${esc(c)}" class="${c === tab ? "on" : ""}">${c || "전체"}</a>`).join("")}</div>
  <table><tr><th>분류</th><th>제목</th><th>사건/결과</th><th>쟁점</th><th>등록</th></tr>
  ${r.items.map(d => `<tr style="cursor:pointer" onclick="go('library',${d.id})"><td><span class="tag orange">${esc(d.category)}</span></td><td>${esc(d.title)}${d.case_id ? ` <span class="tag">건#${d.case_id}</span>` : ""}</td>
  <td class="small">${esc((d.summary.case_nos || []).slice(0, 1).join(""))} ${d.summary.result ? `<span class="tag ${d.summary.result.includes("인용") ? "red" : "green"}">${esc(d.summary.result)}</span>` : ""}</td>
  <td class="small">${(d.summary.issues || []).map(i => `<span class="tag">${esc(i)}</span>`).join("")}</td><td class="small muted">${esc(d.created.slice(0, 10))}</td></tr>`).join("") || `<tr><td colspan=5 class="muted">자료가 없습니다</td></tr>`}</table></div>`;
  document.querySelectorAll(".tabs a").forEach(a => a.onclick = () => { library._tab = a.dataset.c; library(); });
  dropzone($("#ldrop"), $("#lfile"), async files => {
    for (const f of files) {
      toast("처리 중: " + f.name, 60000);
      try {
        const x = await api("/api/upload", "POST", {filename: f.name, data: await fileB64(f), category: $("#lcat").value, use_llm: $("#lllm").checked});
        toast(x.ok ? (x.duplicate ? "이미 있음: " : "등록: ") + f.name : "실패: " + x.error);
      } catch (e) { toast("실패: " + e.message); }
    }
    library();
  });
}

async function docView(id) {
  const d = await api("/api/docs/" + id);
  const items = d.summary.criteria_items || [];
  $("#main").innerHTML = `<h1><a href="#library" onclick="go('library');return false">자료실</a> › ${esc(d.title)}</h1>
  <div class="card"><div class="grid g3"><div><label>제목</label><input id="d_title" value="${esc(d.title)}"></div>
    <div><label>분류</label><select id="d_cat">${opts(ST.categories, d.category)}</select></div>
    <div><label>연결된 건 번호</label><input id="d_case" value="${d.case_id || ""}" placeholder="없음"></div></div>
    <div class="row" style="margin-top:8px"><button id="d_save">저장</button><button class="danger" id="d_del">삭제</button>
    <span class="small muted">원본: data/${esc(d.path || "(붙여넣기)")}</span></div></div>
  <div class="card"><h2>요약</h2><pre class="sum">${esc(sumText(d.summary))}</pre></div>
  ${items.length ? `<div class="card"><h2>심사항목·배점 (자동 추출 ${items.length}건)</h2><table><tr><th>구분</th><th>내용</th><th>점수</th></tr>
    ${items.map(i => `<tr><td class="small">${esc(i.section)}</td><td>${esc(i.line)}</td><td>${esc(i.points.join(", "))}</td></tr>`).join("")}</table></div>` : ""}
  <div class="card"><h2>원문 (마스킹 적용본)</h2><pre class="sum" style="max-height:600px">${esc(d.text)}</pre></div>`;
  $("#d_save").onclick = async () => { await api("/api/docs/" + id, "PUT", {title: $("#d_title").value, category: $("#d_cat").value, case_id: $("#d_case").value ? +$("#d_case").value : null}); toast("저장했습니다"); };
  $("#d_del").onclick = async () => { if (!confirm("삭제할까요?")) return; await api("/api/docs/" + id, "DELETE"); go("library"); };
}

// ------------------------------------------------------------------ 검색
async function search(q) {
  q = q ? decodeURIComponent(q) : "";
  const kinds = ["판례", "가처분결정", "적격심사기준", "법령", "자문", "민원", "소장·신청서"];
  $("#main").innerHTML = `<h1>통합검색</h1><div class="card"><div class="row"><input id="sq" value="${esc(q)}" style="flex:1" placeholder="띄어쓰기 무관 · 여러 단어는 AND"><button id="sb">검색</button></div>
    <div class="row" style="margin-top:8px" id="sk">${kinds.map(k => `<label class="tag" style="margin:0;cursor:pointer"><input type="checkbox" value="${k}" style="width:auto"> ${k}</label>`).join("")}
    <label class="small" style="margin:0"><input type="checkbox" id="sor" style="width:auto"> OR 검색</label></div></div><div class="card" id="sr"></div>`;
  const run = async () => {
    const qq = $("#sq").value.trim(); if (!qq) return;
    const ks = [...document.querySelectorAll("#sk input[value]:checked")].map(x => x.value).join(",");
    const r = await api(`/api/search?q=${encodeURIComponent(qq)}&kinds=${encodeURIComponent(ks)}&mode=${$("#sor").checked ? "or" : "and"}`);
    $("#sr").innerHTML = `<div class="small muted">${r.items.length}건</div>` + r.items.map(h => `<div class="hit"><div class="t"><span class="tag orange">${esc(h.label)}</span>
      ${h.type === "doc" ? `<a href="#library/${h.doc_id}">${esc(h.title)}</a> <span class="small muted">${esc(h.heading || "")}</span>` :
        h.type === "advice" ? `<a href="#cases/${h.case_id}">${esc(h.title)}</a>` :
        `${h.link ? `<a href="${esc(h.link)}" target="_blank" rel="noopener">${esc(h.title)}</a>` : esc(h.title)} <span class="small muted">${esc(h.heading || "")} ${esc(h.effective || "")}</span>`}</div>
      <div class="s">${h.snippet}</div></div>`).join("");
  };
  $("#sb").onclick = run; $("#sq").onkeydown = e => e.key === "Enter" && run();
  if (q) run();
}

// ------------------------------------------------------------------ 설정·데이터
async function settings() {
  await refreshStatus();
  const s = await api("/api/settings"), laws = await api("/api/laws");
  $("#main").innerHTML = `<h1>설정·데이터</h1>
  <div class="grid g2"><div class="card"><h2>이 PC 설정</h2>
    <label>기관명</label><input id="s_org" value="${esc(s.org_name || "")}">
    <label>운영 모드</label><select id="s_mode">${["offline", "online", "auto"].map(m => `<option ${m === s.mode ? "selected" : ""} value="${m}">${{offline: "offline — 내부망(외부 접속 없음)", online: "online — 외부망", auto: "auto — 접속되면 online"}[m]}</option>`).join("")}</select>
    <label>법제처 Open API 인증ID (OC) — 외부망 PC만</label><input id="s_oc" value="${esc(s.law_oc || "")}" placeholder="open.law.go.kr 가입 이메일 @ 앞부분">
    <label>피드 주소 (GitHub Pages)</label><input id="s_feed" value="${esc(s.feed_base_url || "")}" placeholder="https://계정.github.io/저장소">
    <label>LLM</label><div class="row"><select id="s_llm" style="width:auto">${["none", "internal", "claude"].map(p => `<option ${p === s.llm.provider ? "selected" : ""}>${p}</option>`).join("")}</select>
      <label class="small" style="margin:0"><input type="checkbox" id="s_ext" style="width:auto" ${s.llm.allow_external ? "checked" : ""}> 외부 LLM 전송 허용(외부망·마스킹 후)</label></div>
    <label>사내 LLM 엔드포인트 / 모델</label><div class="row"><input id="s_ep" value="${esc(s.llm.endpoint || "")}" style="flex:2"><input id="s_model" value="${esc(s.llm.model || "")}" style="flex:1" placeholder="모델명"></div>
    <div class="row" style="margin-top:10px"><button id="s_save">저장</button><span class="small muted">PC별 config/settings.json 에 저장(깃 제외)</span></div></div>

  <div class="card"><h2>최신 법령·판례 데이터</h2>
    <p class="small">① <b>온라인</b>: GitHub Pages 의 피드·법령 번들 받기 <button class="ghost" id="pull">피드 받기</button></p>
    <p class="small">② <b>온라인 + OC</b>: 법제처에서 직접 핵심 법령 조문 받기 <button class="ghost" id="lf">법령 받기</button></p>
    <p class="small">③ <b>내부망</b>: 외부망에서 받은 <code>feed.json</code> / <code>laws.json</code> 반입 <button class="ghost" id="imp">파일 반입</button><input type="file" id="impf" accept=".json" multiple hidden></p>
    <div id="dl" class="small muted"></div>
    <h3>법령 캐시</h3><table>${laws.laws.map(l => `<tr><td>${esc(l.law)}</td><td>${l.n}조</td><td class="small muted">시행 ${esc(l.effective || "")}</td></tr>`).join("") || `<tr><td class="muted">없음</td></tr>`}</table>
    <h3>DB 백업</h3><p class="small">자료는 <code>data/lite.sqlite3</code> 한 파일에 쌓입니다. <button class="ghost" id="bk">지금 백업</button></p></div></div>`;
  $("#s_save").onclick = async () => {
    await api("/api/settings", "POST", {org_name: $("#s_org").value, mode: $("#s_mode").value, law_oc: $("#s_oc").value, feed_base_url: $("#s_feed").value.trim(),
      llm: {provider: $("#s_llm").value, allow_external: $("#s_ext").checked, endpoint: $("#s_ep").value, model: $("#s_model").value}});
    toast("저장했습니다"); settings();
  };
  const busy = async (btn, fn) => { btn.disabled = true; $("#dl").textContent = "처리 중…"; try { $("#dl").textContent = JSON.stringify(await fn()); } catch (e) { $("#dl").textContent = "실패: " + e.message; } btn.disabled = false; };
  $("#pull").onclick = e => busy(e.target, () => api("/api/feed/pull", "POST", {}));
  $("#lf").onclick = e => busy(e.target, () => api("/api/laws/fetch", "POST", {with_feed: true}));
  $("#bk").onclick = e => busy(e.target, () => api("/api/backup", "POST", {}));
  $("#imp").onclick = () => $("#impf").click();
  $("#impf").onchange = async () => { for (const f of $("#impf").files) await busy($("#imp"), async () => api("/api/import", "POST", {data: await fileB64(f)})); };
}

// 시작
window.addEventListener("hashchange", render);
refreshStatus().then(render);
