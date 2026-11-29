// LawDesk Lite — 순수 JS (외부 라이브러리·CDN 없음)
const $ = (s, el = document) => el.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
let ST = {}; // /api/status
let CUR = {case: null, advice: null};

async function api(path, method = "GET", body) {
  const opt = {method, headers: {"X-Requested-With": "lite"}};
  if (body !== undefined) { opt.headers["Content-Type"] = "application/json"; opt.body = JSON.stringify(body); }
  let r;
  try { r = await fetch(path, opt); }
  catch (e) { throw new Error("서버에 연결할 수 없습니다 — run.bat 검은 창이 켜져 있는지 확인하세요"); }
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
  $("#mode").innerHTML = `<span class="dot" style="background:${color}"></span>${on ? "온라인" : "오프라인"}<br><span class="small">AI: Gemini (Chrome)</span>`;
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

const F = (k, id) => `/api/cases/${id}/${k}`;  // 파일 받기 주소
// ------------------------------------------------------------------ 건별 대응 (① 사건자료 → ② 관련문서 → ③ 결과)
async function cases(id) {
  if (!ST.stats) await refreshStatus();
  const cs = await api("/api/cases");
  id = id ? +id : (CUR.case || (cs.items[0] && cs.items[0].id));
  $("#main").innerHTML = `<h1>건별 대응</h1>
  <div class="split"><div class="card"><div class="row" style="margin-bottom:8px"><button id="nc">+ 새 건</button>
    <select id="flt" style="width:auto"><option value="">전체</option>${opts(ST.statuses)}</select></div>
    <ul class="list" id="clist"></ul></div><div id="cdetail">${id ? "" : `<div class="card empty"><h2>새 건을 만들어 시작하세요</h2>
    <p class="muted">① 민원·소송자료 올리기 → ② 공고문·적격심사기준·판례 올리기 → ③ 대응방안·Gemini 검토 → 엑셀로 저장</p></div>`}</div></div>`;
  const draw = f => $("#clist").innerHTML = cs.items.filter(c => !f || c.status === f).map(c => `
    <li data-id="${c.id}" class="${c.id === id ? "on" : ""}"><div>${esc(c.title)}</div>
    <div class="small muted">${dday(c.due_date)} <span class="tag">${esc(c.kind)}</span><span class="tag blue">${esc(c.status)}</span></div></li>`).join("") || `<li class="muted">건이 없습니다</li>`;
  draw("");
  $("#flt").onchange = e => draw(e.target.value);
  $("#clist").onclick = e => { const li = e.target.closest("li[data-id]"); if (li) go("cases", li.dataset.id); };
  $("#nc").onclick = newCase;
  if (id) caseDetail(id);
}

function docRow(d, unlink) {
  const s = d.summary || {};
  const meta = [s.result && `<span class="tag ${s.result.includes("인용") ? "red" : "green"}">${esc(s.result)}</span>`,
    ...(s.issues || []).slice(0, 3).map(i => `<span class="tag">${esc(i)}</span>`)].filter(Boolean).join("");
  return `<div class="doc"><div class="row"><span class="tag orange">${esc(d.category)}</span><b class="grow">${esc(d.title)}</b>${meta}
    <a class="small" href="#library/${d.id}">원문</a><button class="x" data-${unlink ? "unlink" : "del"}="${d.id}" title="${unlink ? "이 건에서 연결 해제(자료실에는 남음)" : "이 사건자료 삭제"}">${unlink ? "연결 해제" : "삭제"}</button></div>
    <details><summary class="small muted">요약 보기</summary><pre class="sum">${esc(sumText(s))}</pre></details></div>`;
}

async function caseDetail(id) {
  if (CUR.case !== id) CUR.edit = null;
  CUR.case = id;
  const c = await api("/api/cases/" + id);
  const log = c.ai_log || [], hasDocs = c.docs.length + c.related.length > 0;
  const canSave = hasDocs || log.length > 0 || !!c.response;
  const done = [c.docs.length > 0, c.related.length > 0, log.length > 0 || !!c.response];
  const lib = (await api("/api/docs")).items.filter(d => !d.case_id && !c.related.some(r => r.id === d.id));
  $("#cdetail").innerHTML = `
  <div class="card"><div class="row">
    <input id="f_title" class="title-in" value="${esc(c.title)}" placeholder="건명">
    <select id="f_kind" style="width:auto">${opts(ST.case_kinds, c.kind)}</select>
    <input type="date" id="f_due_date" value="${esc(c.due_date)}" style="width:auto" title="기한">
    <select id="f_status" style="width:auto">${opts(ST.statuses, c.status)}</select>
    <button id="save">저장</button><button class="danger" id="del" title="이 건 삭제">🗑 건 삭제</button></div>
    <details style="margin-top:8px"><summary class="small muted">상세 정보 (상대방·사건번호·쟁점·메모) ${dday(c.due_date)}</summary>
      <div class="grid g2"><div><label>상대방</label><input id="f_party" value="${esc(c.party)}"></div>
      <div><label>법원 / 사건번호</label><div class="row"><input id="f_court" value="${esc(c.court)}" style="flex:1"><input id="f_case_no" value="${esc(c.case_no)}" style="flex:1"></div></div></div>
      <label>쟁점 (자동 분류 + 직접 선택)</label><div class="row" id="f_issues">${ST.issues.map(i => `<label class="tag chk"><input type="checkbox" value="${esc(i)}" ${c.issues.includes(i) ? "checked" : ""}>${esc(i)}</label>`).join("")}</div>
      <label>메모 (사실관계·요구사항 요지 — Gemini 프롬프트에도 들어감)</label><textarea id="f_memo" style="min-height:60px">${esc(c.memo)}</textarea></details>
    <div class="steps">${["사건자료", "관련문서", "결과"].map((n, i) => `<a data-go="step${i + 1}" class="${done[i] ? "done" : ""}"><b>${done[i] ? "✓" : i + 1}</b>${n}</a>`).join("<span>›</span>")}</div>
  </div>

  <div class="card step" id="step1"><h2><b class="num">1</b> 사건자료 — 민원서·소장·신청서</h2>
    <div class="drop" id="drop1">파일을 끌어 놓거나 클릭 · HWPX DOCX PDF TXT · 자동 요약 + 개인정보 마스킹<input type="file" id="file1" multiple hidden></div>
    <details id="pdet"><summary class="small muted">텍스트 직접 붙여넣기 (PDF·HWP·이메일 내용)</summary><textarea id="ptext" placeholder="민원 내용을 붙여넣은 뒤 [사건자료로 등록]을 누르세요"></textarea><div class="row"><button id="pbtn">사건자료로 등록</button><span class="small muted" id="pnote"></span></div></details>
    <div id="docs1">${c.docs.map(d => docRow(d)).join("")}</div></div>

  <div class="card step" id="step2"><h2><b class="num">2</b> 관련문서 — 입찰공고문·적격심사기준·판례·사례DB(엑셀)</h2>
    <div class="row" style="margin-bottom:8px"><span class="small muted">분류</span>
      <div class="seg" id="cat2">${["(자동)", ...ST.related_categories.filter(x => x !== "기타")].map((x, i) => `<a class="${i ? "" : "on"}">${x}</a>`).join("")}</div></div>
    <div class="drop" id="drop2">관련문서를 끌어 놓기 · 저장해 둔 <b>사례DB 엑셀</b>도 여기에 올리면 근거로 활용<input type="file" id="file2" multiple hidden></div>
    ${lib.length ? `<div class="row" style="margin-top:8px"><select id="libsel" style="flex:1"><option value="">자료실에 있는 문서 연결하기 (${lib.length}건)</option>${lib.map(d => `<option value="${d.id}">[${esc(d.category)}] ${esc(d.title)}</option>`).join("")}</select><button class="ghost" id="libadd">연결</button></div>` : ""}
    <div id="docs2">${c.related.map(d => docRow(d, true)).join("") || `<p class="small muted">올리지 않아도 자료실 전체에서 자동으로 찾지만, 이 건의 공고문·기준을 올리면 가장 먼저 근거로 씁니다.</p>`}</div></div>

  <div class="card step" id="step3"><h2><b class="num">3</b> 결과 — Gemini 검토 · 대응방안 · 저장</h2>
    <h3>① Gemini에 물어보기</h3>
    <p class="small muted">순서: <b>[자료 파일 저장]</b> → <b>[프롬프트 복사 + Gemini 열기]</b> → Gemini 입력창의 <b>＋(파일 업로드)</b>로 자료 파일 첨부 → <b>Ctrl+V</b> → 보내기.
      자료 파일·프롬프트 모두 개인정보 마스킹, 당사자명은 민원인A·채권자A 등으로 바뀝니다.</p>
    <div class="row"><button id="g_mat" class="gem" ${hasDocs ? "" : "disabled"}>📎 Gemini에 올릴 자료 파일 저장</button>
      ${Object.entries(ST.gemini_urls || {}).map(([k, u]) => `<button class="gem" data-url="${esc(u)}">📋 프롬프트 복사 + ${esc(k)} 열기</button>`).join("")}
      <button class="ghost" id="g_re" ${hasDocs ? "" : "disabled"}>프롬프트 다시 만들기</button></div>
    <textarea id="g_prompt" style="min-height:130px;margin-top:6px" placeholder="①·②단계에 자료를 올리면 프롬프트가 자동으로 만들어집니다">${esc(c.ai_prompt)}</textarea>

    <h3>② Gemini 대화 기록 <span class="small muted">${log.length}회 · 질문과 답변을 붙여넣어 쌓아 두세요</span></h3>
    <div id="g_log">${log.map((x, i) => `<div class="doc"><div class="row"><b>${i + 1}회</b><span class="small muted">${esc(x.at)}</span><span class="grow"></span>
      <button class="x" data-lg-use="${i}">대응방안에 넣기</button><button class="x" data-lg-edit="${i}">수정</button><button class="x" data-lg-del="${i}">삭제</button></div>
      <details><summary class="small">질문: ${esc(x.q.replace(/\s+/g, " ").slice(0, 90))}</summary><pre class="sum">${esc(x.q)}</pre></details>
      <pre class="sum">${esc(x.a)}</pre></div>`).join("")}</div>
    <details id="g_new" ${log.length && CUR.edit == null ? "" : "open"}><summary><b>${CUR.edit != null ? `${CUR.edit + 1}회 대화 수정` : "+ 대화 추가 (질문 · Gemini 답변 붙여넣기)"}</b></summary>
      <label>내 질문 (첫 대화는 위 프롬프트, 이후는 추가 질문)</label><textarea id="g_q" style="min-height:70px">${esc(CUR.edit != null ? log[CUR.edit].q : log.length ? "" : c.ai_prompt)}</textarea>
      <label>Gemini 답변</label><textarea id="g_a" style="min-height:160px" placeholder="Gemini 답변을 복사해 붙여넣기">${esc(CUR.edit != null ? log[CUR.edit].a : "")}</textarea>
      <div class="row" style="margin-top:6px"><button id="g_add">대화 기록 저장</button>${CUR.edit != null ? `<button class="ghost" id="g_cancel">취소</button>` : ""}
        <label class="small" style="margin:0"><input type="checkbox" id="g_toresp" style="width:auto" ${c.response ? "" : "checked"}> 최종 대응방안이 비어 있으면 이 답변으로 채우기</label></div></details>

    <h3>③ 최종 대응방안 <span class="small muted">Gemini 답변을 가져와 직접 고친 뒤 저장 → 다음 건에서 과거 사례로 검색됩니다</span></h3>
    <textarea class="editor" id="r_body" placeholder="대화 기록의 [대응방안에 넣기]로 Gemini 답변을 가져오거나 직접 작성하세요">${esc(c.response)}</textarea>
    <div class="row" style="margin-top:6px"><button id="r_save">대응방안 저장</button><span class="small muted" id="r_meta"></span></div>

    <details style="margin-top:12px"><summary class="small muted">참고: 자동 근거 검색 초안 (자료실·법령·판례 매칭 결과)</summary>
      <div class="row" style="margin-top:6px"><button class="ghost" id="adv">${c.advices.length ? "초안 다시 만들기" : "초안 만들기"}</button><span id="advlog" class="small muted"></span></div>
      ${c.advices.length ? `<textarea class="editor" id="a_body"></textarea><div class="row" style="margin-top:6px"><button class="ghost" id="a_save">초안 수정 저장</button><span class="small muted" id="a_meta"></span></div>` : ""}</details>

    <div class="savebar"><button id="x_xlsx" class="big" ${canSave ? "" : "disabled"}>💾 엑셀 사례DB로 저장하기</button>
      <button id="x_docx" class="ghost" ${canSave ? "" : "disabled"}>Word 검토기록 저장</button>
      <span class="small muted">엑셀 = 개요 · 1_사건자료 · 2_관련문서 · 3_대응방안 · 4_Gemini대화 시트. 다음 건의 ②단계에 올리면 과거 사례로 활용됩니다.</span></div>
  </div>`;


  const reload = async regen => {
    if (regen === true && !log.length) await api(`/api/cases/${id}/prompt`, "POST", {}).catch(() => null);
    return caseDetail(id);
  };
  CUR.drafts = CUR.drafts || {};
  if (CUR.drafts[id]) { $("#ptext").value = CUR.drafts[id]; $("#pdet").open = true; $("#pnote").textContent = "⚠ 아직 등록 전입니다"; }
  $("#ptext").oninput = () => { CUR.drafts[id] = $("#ptext").value; $("#pnote").textContent = $("#ptext").value.trim() ? "⚠ 아직 등록 전입니다" : ""; };
  const savePaste = async () => {
    const t = $("#ptext").value.trim(); if (!t) return null;
    const r = await api("/api/upload", "POST", {filename: "붙여넣기_" + Date.now() + ".txt", title: "붙여넣기 - " + t.split(/\n/).find(l => l.trim()).trim().slice(0, 24), text: t, category: "", case_id: id, role: "사건"});
    if (r.ok) delete CUR.drafts[id];
    return r;
  };
  document.querySelectorAll(".steps a").forEach(a => a.onclick = () => $("#" + a.dataset.go).scrollIntoView({behavior: "smooth"}));
  $("#save").onclick = async () => {
    const b = {};
    ["title", "kind", "status", "party", "court", "case_no", "due_date", "memo"].forEach(k => b[k] = $("#f_" + k).value);
    b.issues = [...document.querySelectorAll("#f_issues input:checked")].map(x => x.value);
    await api("/api/cases/" + id, "PUT", b); toast("저장했습니다"); cases(id);
  };
  $("#del").onclick = async () => { if (!confirm(`「${c.title}」 건을 삭제할까요?\n사건자료·대응방안이 함께 지워지고 되돌릴 수 없습니다. (관련문서는 자료실에 남습니다)`)) return; delete CUR.drafts[id]; await api("/api/cases/" + id, "DELETE"); CUR.case = null; cases(); };
  const upload = (role, catFn) => async files => {
    const pr = await savePaste().catch(e => ({ok: false, error: e.message}));  // 붙여넣고 등록 안 한 내용 먼저 등록
    if (pr) toast(pr.ok ? "붙여넣은 사건자료를 먼저 등록했습니다" : "붙여넣기 등록 실패: " + pr.error);
    for (const f of files) {
      toast("처리 중: " + f.name, 60000);
      try {
        const r = await api("/api/upload", "POST", {filename: f.name, data: await fileB64(f), category: catFn(), case_id: id, role});
        toast(r.ok ? (r.duplicate ? "이미 있는 문서 — 연결함: " : "등록: ") + f.name + (r.category ? ` [${r.category}]` : "") : "실패: " + r.error);
      } catch (e) { toast("실패: " + e.message); }
    }
    reload(true);
  };
  dropzone($("#drop1"), $("#file1"), upload("사건", () => ""));
  document.querySelectorAll("#cat2 a").forEach(a => a.onclick = () => { document.querySelectorAll("#cat2 a").forEach(x => x.classList.remove("on")); a.classList.add("on"); });
  dropzone($("#drop2"), $("#file2"), upload("관련", () => { const v = $("#cat2 a.on").textContent; return v.startsWith("(") ? "" : v; }));
  $("#pbtn").onclick = async () => {
    const r = await savePaste(); if (!r) return toast("붙여넣은 내용이 없습니다");
    toast(r.ok ? (r.duplicate ? "이미 등록된 내용입니다" : "사건자료로 등록했습니다") : r.error); reload(true);
  };
  if ($("#libadd")) $("#libadd").onclick = async () => { const v = $("#libsel").value; if (!v) return; await api(`/api/cases/${id}/link`, "POST", {doc_id: +v}); reload(true); };
  $("#cdetail").onclick = async e => {
    const b = e.target.closest("button.x"); if (!b || b.closest("#g_log")) return;
    if (b.dataset.unlink) { await api(`/api/cases/${id}/link`, "POST", {doc_id: +b.dataset.unlink, on: false}); reload(true); }
    else if (b.dataset.del && confirm("이 사건자료를 삭제할까요?")) { await api("/api/docs/" + b.dataset.del, "DELETE"); reload(true); }
  };
  // ---- ③ Gemini 대화 · 최종 대응방안
  const putCase = b => api("/api/cases/" + id, "PUT", b);
  const nowStr = () => { const d = new Date(), p = n => String(n).padStart(2, "0"); return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`; };
  if (hasDocs && !c.ai_prompt) { const r = await api(`/api/cases/${id}/prompt`, "POST", {}); $("#g_prompt").value = r.prompt; if (!log.length) $("#g_q").value = r.prompt; }
  $("#g_re").onclick = async () => {
    if ($("#g_prompt").value.trim() && !confirm("프롬프트를 지금 자료 기준으로 다시 만들까요? (직접 고친 내용은 사라집니다)")) return;
    const r = await api(`/api/cases/${id}/prompt`, "POST", {}); $("#g_prompt").value = r.prompt; if (!log.length) $("#g_q").value = r.prompt; toast("프롬프트를 다시 만들었습니다");
  };
  $("#g_mat").onclick = () => saveAs(F("materials", id), "Gemini 첨부 자료", {"text/plain": [".txt"]});
  document.querySelectorAll("button.gem[data-url]").forEach(b => b.onclick = async () => {
    await putCase({ai_prompt: $("#g_prompt").value});
    try { await navigator.clipboard.writeText($("#g_prompt").value); toast("프롬프트를 복사했습니다 — Gemini 에서 자료 파일 첨부 후 Ctrl+V", 6000); }
    catch (e) { $("#g_prompt").select(); toast("자동 복사가 막혀 있습니다. 선택된 글을 Ctrl+C 하세요"); }
    window.open(b.dataset.url, "_blank", "noopener");
  });
  $("#g_add").onclick = async () => {
    const q = $("#g_q").value.trim(), a = $("#g_a").value.trim();
    if (!a) return toast("Gemini 답변을 붙여넣으세요");
    const L = log.slice(), entry = {at: CUR.edit != null ? L[CUR.edit].at : nowStr(), q, a};
    if (CUR.edit != null) L[CUR.edit] = entry; else L.push(entry);
    const b = {ai_log: L, ai_prompt: $("#g_prompt").value};
    const fill = $("#g_toresp").checked && !$("#r_body").value.trim();
    if (fill) b.response = a;
    else if ($("#r_body").value !== (c.response || "")) b.response = $("#r_body").value;  // 고치던 대응방안도 같이 저장
    if (c.status === "접수") b.status = "검토중";
    await putCase(b); CUR.edit = null;
    toast(fill ? "대화를 기록하고 최종 대응방안에 넣었습니다 — 고친 뒤 [대응방안 저장]" : "대화를 기록했습니다"); reload();
  };
  if ($("#g_cancel")) $("#g_cancel").onclick = () => { CUR.edit = null; reload(); };
  $("#g_log").onclick = async e => {
    const b = e.target.closest("button.x"); if (!b) return; e.stopPropagation();
    if (b.dataset.lgUse) {
      const a = log[+b.dataset.lgUse].a, cur = $("#r_body").value.trim();
      $("#r_body").value = !cur ? a : confirm("최종 대응방안을 이 답변으로 바꿀까요?\n[취소]를 누르면 기존 내용 아래에 덧붙입니다.") ? a : cur + "\n\n" + a;
      $("#r_body").focus(); $("#r_meta").textContent = "⚠ 저장 전입니다 — 고친 뒤 [대응방안 저장]";
    } else if (b.dataset.lgEdit) { CUR.edit = +b.dataset.lgEdit; await reload(); $("#g_new").scrollIntoView({block: "center"}); }
    else if (b.dataset.lgDel && confirm(`${+b.dataset.lgDel + 1}회 대화 기록을 삭제할까요?`)) { const L = log.slice(); L.splice(+b.dataset.lgDel, 1); CUR.edit = null; await putCase({ai_log: L}); reload(); }
  };
  $("#r_body").oninput = () => $("#r_meta").textContent = "⚠ 저장 전입니다";
  $("#r_save").onclick = async () => {
    await putCase({response: $("#r_body").value, ...(c.status === "접수" ? {status: "검토중"} : {})});
    $("#r_meta").textContent = "저장했습니다 " + nowStr(); toast("최종 대응방안을 저장했습니다"); reload();
  };
  $("#adv").onclick = async e => {
    e.target.disabled = true; $("#advlog").textContent = "근거 검색·조립 중…";
    try { const r = await api(`/api/cases/${id}/advise`, "POST", {}); await reload(); $("#advlog").innerHTML = r.log.map(esc).join(" · ") || "완료"; }
    catch (err) { $("#advlog").textContent = "실패: " + err.message; e.target.disabled = false; }
  };
  if (c.advices.length) {
    const a = await api("/api/advices/" + c.advices[0].id);
    $("#a_body").value = a.body; $("#a_meta").textContent = `${a.created} 생성`;
    $("#a_save").onclick = async () => { await api("/api/advices/" + a.id, "PUT", {body: $("#a_body").value}); toast("저장했습니다"); };
  }
  const unsaved = () => $("#r_body").value !== (c.response || "");
  $("#x_xlsx").onclick = async () => { if (unsaved()) await putCase({response: $("#r_body").value}); saveAs(F("xlsx", id), "엑셀 사례DB", {"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": [".xlsx"]}); };
  $("#x_docx").onclick = async () => { if (unsaved()) await putCase({response: $("#r_body").value}); saveAs(F("docx", id), "Word 문서", {"application/vnd.openxmlformats-officedocument.wordprocessingml.document": [".docx"]}); };
}

// 저장 위치를 직접 고르는 저장 (Chrome: 파일 저장 대화상자 / 그 외: 다운로드 폴더)
async function saveAs(url, desc, accept) {
  try {
    const r = await fetch(url);
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || r.status);
    const cd = r.headers.get("Content-Disposition") || "";
    const name = decodeURIComponent((cd.match(/filename\*=UTF-8''([^;]+)/) || [])[1] || "download");
    const blob = await r.blob();
    let h = null;
    if (window.showSaveFilePicker) {
      try { h = await showSaveFilePicker({suggestedName: name, types: [{description: desc, accept}]}); }
      catch (e) { if (e.name === "AbortError") return; h = null; }  // 대화상자 차단 시 다운로드로 대체
    }
    if (h) {
      const w = await h.createWritable(); await w.write(blob); await w.close();
      toast("저장했습니다: " + h.name);
    } else {
      const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = name; a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 5000); toast("다운로드 폴더에 저장: " + name);
    }
  } catch (e) { if (e.name !== "AbortError") toast("저장 실패: " + e.message); }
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
  $("#main").innerHTML = `<h1>자료실 <span class="small muted">공고문·적격심사기준·판례·사례DB를 쌓아두면 모든 건의 근거로 자동 매칭</span></h1>
  <div class="card"><div class="row" style="margin-bottom:8px"><b>업로드 분류</b><select id="lcat" style="width:auto">${opts(ST.related_categories, "판례")}</select></div>
    <div class="drop" id="ldrop">입찰공고문·적격심사기준·판결문·결정문·사례DB 엑셀을 끌어 놓기</div><input type="file" id="lfile" multiple hidden></div>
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
        const x = await api("/api/upload", "POST", {filename: f.name, data: await fileB64(f), category: $("#lcat").value, role: "관련"});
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
  const g = s.gemini_urls || {};
  $("#main").innerHTML = `<h1>설정·데이터</h1>
  <div class="grid g2"><div class="card"><h2>기본 설정</h2>
    <label>기관명</label><input id="s_org" value="${esc(s.org_name || "")}">
    <label>법제처 Open API 인증ID (OC) — 판례·조문 실시간 검색용</label><input id="s_oc" value="${esc(s.law_oc || "")}" placeholder="open.law.go.kr 가입 이메일 @ 앞부분">
    <label>법령·판례 피드 주소 (GitHub Pages)</label><input id="s_feed" value="${esc(s.feed_base_url || "")}" placeholder="https://isk2026.github.io/lawdesk-lite">
    <label>Gemini 주소 (③단계 버튼)</label><input id="s_gem" value="${esc(g["Gemini"] || "")}">
    <label>Google AI 모드 주소</label><input id="s_aim" value="${esc(g["Google AI 모드"] || "")}">
    <div class="row" style="margin-top:10px"><button id="s_save">저장</button><span class="small muted">이 PC의 config/settings.json 에 저장 (GitHub 에 안 올라감)</span></div></div>
  <div class="card"><h2>법령·판례 데이터</h2>
    <p class="small">피드 받기 — GitHub Pages 의 최신 법령 링크·판례 목록 <button class="ghost" id="pull">피드 받기</button></p>
    <p class="small">법령 받기 — 법제처에서 국가계약법령 전 조문 (OC 필요) <button class="ghost" id="lf">법령 받기</button></p>
    <div id="dl" class="small muted"></div>
    <h3>법령 캐시</h3><table>${laws.laws.map(l => `<tr><td>${esc(l.law)}</td><td>${l.n}조</td><td class="small muted">시행 ${esc(l.effective || "")}</td></tr>`).join("") || `<tr><td class="muted">없음</td></tr>`}</table>
    <h3>DB 백업</h3><p class="small">앱 내부 DB(<code>data/lite.sqlite3</code>) 백업 <button class="ghost" id="bk">지금 백업</button></p></div></div>`;
  $("#s_save").onclick = async () => {
    await api("/api/settings", "POST", {org_name: $("#s_org").value, law_oc: $("#s_oc").value, feed_base_url: $("#s_feed").value.trim(),
      gemini_urls: {"Gemini": $("#s_gem").value.trim(), "Google AI 모드": $("#s_aim").value.trim()}});
    toast("저장했습니다"); settings();
  };
  const fmt = r => [r.laws ? `법령 조문 ${r.laws}개 저장` : null, r.feed !== undefined && `피드 ${r.feed}건 갱신`, r.path && `백업: ${r.path}`,
    ...(r.errors || []).map(x => "⚠ " + x), r.laws_error && "⚠ laws.json: " + r.laws_error, r.laws_note].filter(Boolean).join(" · ") || "완료";
  const busy = async (btn, fn, msg) => { btn.disabled = true; $("#dl").innerHTML = `<b>${msg || "처리 중…"}</b>`;
    try { $("#dl").textContent = "✓ " + fmt(await fn()); setTimeout(settings, 2500); } catch (e) { $("#dl").innerHTML = `<span style="color:var(--bad)">실패: ${esc(e.message)}</span>`; } btn.disabled = false; };
  $("#pull").onclick = e => busy(e.target, () => api("/api/feed/pull", "POST", {}));
  $("#lf").onclick = e => busy(e.target, () => api("/api/laws/fetch", "POST", {with_feed: true}), "법제처에서 국가계약법령·판례를 받는 중… (30초~1분)");
  $("#bk").onclick = e => busy(e.target, () => api("/api/backup", "POST", {}));
}

// 시작
window.addEventListener("dragover", e => e.preventDefault());
window.addEventListener("drop", e => e.preventDefault());
window.addEventListener("hashchange", render);
refreshStatus().then(render);
