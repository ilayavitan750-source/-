'use strict';
const $ = (s, el = document) => el.querySelector(s);
const app = $('#app');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const fmt = t => { t = Math.max(0, t || 0); const h = Math.floor(t / 3600), m = Math.floor(t % 3600 / 60), s = Math.floor(t % 60); return (h ? h + ':' : '') + String(m).padStart(h ? 2 : 1, '0') + ':' + String(s).padStart(2, '0'); };
const STAGE_HE = {queued: 'בתור', transcribe: 'זיהוי דיבור', segment: 'חלוקה לכתוביות', translate: 'תרגום', subtitles: 'כתוביות', dub: 'דיבוב עברי', render: 'יצירת וידאו', done: 'הסתיים'};
const STATUS = {queued: ['בתור', 'run'], running: ['בעבודה', 'run'], done: ['מוכן', 'ok'], error: ['שגיאה', 'bad'], paused: ['מושהה', 'warn']};
const LANGS = {pt: 'פורטוגזית', fr: 'צרפתית', en: 'אנגלית', es: 'ספרדית', ja: 'יפנית', zh: 'סינית', ar: 'ערבית', ko: 'קוריאנית', de: 'גרמנית', it: 'איטלקית', ru: 'רוסית', he: 'עברית', tr: 'טורקית', nl: 'הולנדית', pl: 'פולנית', hi: 'הינדי'};
const TYPES = {character: 'דמות', hero: 'גיבור/ה', kwami: 'קוואמי', miraculous: 'מירקולוס', power: 'כוח', villain: 'נבל/ה', place: 'מקום', phrase: 'משפט חוזר', term: 'מונח'};
let timer = null;

function toast(msg, ms = 2600) { const t = $('#toast'); t.textContent = msg; t.classList.add('show'); clearTimeout(t._h); t._h = setTimeout(() => t.classList.remove('show'), ms); }

async function api(path, opt = {}) {
  const r = await fetch('/api' + path, {headers: opt.body && !(opt.body instanceof Blob) ? {'Content-Type': 'application/json'} : {}, credentials: 'same-origin', ...opt,
    body: opt.body && !(opt.body instanceof Blob) && typeof opt.body !== 'string' ? JSON.stringify(opt.body) : opt.body});
  if (r.status === 401) { loginView(); throw new Error('login'); }
  const ct = r.headers.get('content-type') || '';
  const data = ct.includes('json') ? await r.json() : await r.text();
  if (!r.ok && r.status !== 409) throw new Error((data && data.detail) || 'שגיאה ' + r.status);
  return data;
}

// ------------------------------------------------------------------ router
const routes = {'': homeView, projects: projectsView, p: projectView, miraculous: miraculousView, dict: dictView, settings: settingsView};
function route() {
  clearInterval(timer);
  const [r, arg] = location.hash.replace(/^#\/?/, '').split('/');
  document.querySelectorAll('nav a').forEach(a => a.classList.toggle('on', a.dataset.r === (r || 'home') || (r === 'p' && a.dataset.r === 'projects')));
  (routes[r] || homeView)(arg).catch(e => { if (e.message !== 'login') app.innerHTML = `<div class="card">⚠️ ${esc(e.message)}</div>`; });
}
addEventListener('hashchange', route);

function loginView() {
  app.innerHTML = `<div class="card" style="max-width:420px;margin:40px auto"><h2>כניסה</h2>
    <input type="password" id="pw" placeholder="סיסמה"><div style="height:10px"></div><button class="btn pri" id="go">כניסה</button></div>`;
  $('#go').onclick = async () => { try { await api('/login', {method: 'POST', body: {password: $('#pw').value}}); route(); } catch (e) { toast(e.message); } };
}

// ------------------------------------------------------------------ upload (resumable, chunked)
const CHUNK = 8 * 1024 * 1024;
function uploadKey(f) { return 'up:' + f.name + ':' + f.size + ':' + f.lastModified; }

async function uploadFile(file, opts, onProg) {
  let id = localStorage.getItem(uploadKey(file)), received = 0;
  if (id) { try { const s = await api('/uploads/' + id); received = s.received; } catch { id = null; } }
  if (!id) { const s = await api('/uploads', {method: 'POST', body: {name: file.name, size: file.size}}); id = s.id; localStorage.setItem(uploadKey(file), id); }
  const t0 = Date.now(), start = received;
  while (received < file.size) {
    const blob = file.slice(received, Math.min(file.size, received + CHUNK));
    let tries = 0;
    for (;;) {
      try {
        const r = await fetch(`/api/uploads/${id}?offset=${received}`, {method: 'PUT', body: blob, credentials: 'same-origin'});
        const j = await r.json();
        if (r.status === 409 || r.ok) { received = j.received; break; }
        throw new Error(j.detail || 'upload');
      } catch (e) { if (++tries > 6) throw e; await new Promise(r => setTimeout(r, 1500 * tries)); }
    }
    const rate = (received - start) / Math.max(1, (Date.now() - t0) / 1000);
    onProg(received / file.size, rate, (file.size - received) / Math.max(1, rate));
  }
  const p = await api(`/uploads/${id}/finish`, {method: 'POST', body: opts});
  localStorage.removeItem(uploadKey(file));
  return p;
}

function uploader(mode) {
  const lb = mode === 'miraculous';
  return `
  <label class="drop ${lb ? 'lbd' : ''}" id="drop">
    <input type="file" id="file" accept="video/*,audio/*,.mkv,.mov,.mp4,.m4v,.webm,.avi" hidden>
    <div class="big">${lb ? '🐞' : '⬆️'}</div>
    <b>${lb ? 'העלאת פרק של החיפושית המופלאה' : 'העלאת סרטון לתרגום'}</b>
    <span class="muted">מהגלריה בטלפון או מהמחשב · MP4, MOV, MKV, WEBM ועוד</span>
    <span class="btn ${lb ? 'lb' : 'pri'}">בחירת סרטון</span>
  </label>
  <div class="opts">
    <label class="chip ${lb ? 'on' : ''}"><input type="checkbox" id="o-mir" ${lb ? 'checked' : ''}> 🐞 מצב תרגום חיפושית המופלאה</label>
    <label class="chip"><input type="checkbox" id="o-dub"> 🎙️ גם דיבוב עברי</label>
    <label class="chip"><input type="checkbox" id="o-clone"> 🗣️ בקולות המקוריים של הדמויות</label>
  </div>
  <div id="upst" class="card" hidden><div class="row"><b id="upname"></b><span class="sp"></span><span id="uppct" class="muted"></span></div>
    <div style="height:10px"></div><div class="bar"><i id="upbar"></i></div><div class="small muted" id="upinfo" style="margin-top:8px"></div></div>`;
}

function bindUploader() {
  const input = $('#file'), drop = $('#drop');
  document.querySelectorAll('.chip input').forEach(i => i.onchange = () => i.parentElement.classList.toggle('on', i.checked));
  const go = async file => {
    if (!file) return;
    $('#upst').hidden = false; $('#upname').textContent = file.name;
    try {
      const p = await uploadFile(file, {mode: $('#o-mir').checked ? 'miraculous' : 'general', dub: $('#o-dub').checked || $('#o-clone').checked, voice_clone: $('#o-clone').checked, name: file.name.replace(/\.[^.]+$/, '')},
        (f, rate, left) => { $('#upbar').style.width = (f * 100).toFixed(1) + '%'; $('#uppct').textContent = (f * 100).toFixed(0) + '%';
          $('#upinfo').textContent = `${(rate / 1e6).toFixed(1)} MB/s · נותרו כ-${fmt(left)} · אם החיבור נקטע, בחר שוב את אותו קובץ וההעלאה תמשיך מאותה נקודה`; });
      toast('ההעלאה הושלמה — התרגום התחיל'); location.hash = '#/p/' + p.id;
    } catch (e) { if (e.message !== 'login') { $('#upinfo').textContent = '⚠️ ' + e.message + ' — בחר את הקובץ שוב כדי להמשיך'; } }
  };
  input.onchange = () => go(input.files[0]);
  drop.ondragover = e => { e.preventDefault(); drop.classList.add('over'); };
  drop.ondragleave = () => drop.classList.remove('over');
  drop.ondrop = e => { e.preventDefault(); drop.classList.remove('over'); go(e.dataTransfer.files[0]); };
}

async function limitsCard() {
  const s = await api('/system');
  return `<div class="card"><h3 style="margin-top:0">מגבלות השרת הזה</h3>
   <div class="grid g3">
    <div><div class="kpi">${s.max_upload_gb}GB</div><div class="muted small">גודל קובץ מקסימלי</div></div>
    <div><div class="kpi">${s.disk_free_gb}GB</div><div class="muted small">מקום פנוי לאחסון</div></div>
    <div><div class="kpi">~${s.minutes_per_10min_video.subtitles} דק׳</div><div class="muted small">זמן עיבוד ל-10 דקות וידאו (כתוביות)</div></div>
    <div><div class="kpi">~${s.minutes_per_10min_video.with_dub} דק׳</div><div class="muted small">עם דיבוב עברי</div></div>
   </div>
   <p class="small muted">${s.cpus} ליבות · ${s.ram_gb}GB זיכרון · ${s.gpu ? 'יש GPU' : 'ללא GPU'} · מנוע תרגום: ${esc(s.engine)} · עבודה אחת בכל פעם${s.queue ? ` · ${s.queue} בתור` : ''}. הזמנים הם הערכה לפי מדידה בפועל.</p></div>`;
}

async function homeView() {
  app.innerHTML = `<h1>תרגום סרטונים לעברית, מכל שפה</h1>
   <p class="sub">זיהוי שפה אוטומטי · כתוביות מסונכרנות · דיבוב עברי · עובד על השרת שלך, בלי מנוי</p>
   ${uploader('general')}<div style="height:16px"></div><div id="lim"></div>`;
  bindUploader(); $('#lim').innerHTML = await limitsCard();
}

// ------------------------------------------------------------------ projects
async function projectsView() {
  const ps = await api('/projects');
  app.innerHTML = `<h1>הפרויקטים שלי</h1><p class="sub">היסטוריית תרגומים — לחץ כדי להמשיך לעבוד</p>
   <div class="grid plist">${ps.map(p => `<div class="card" onclick="location.hash='#/p/${p.id}'">
     <div class="thumb">${p.mode === 'miraculous' ? '🐞' : '🎬'}</div>
     <div class="sp"><b>${esc(p.name)}</b><div class="small muted">${new Date(p.created * 1000).toLocaleString('he-IL')} · ${LANGS[p.language] || p.language || '—'}${p.dub ? ' · דיבוב' : ''}</div>
     ${p.status === 'running' || p.status === 'queued' ? `<div class="bar" style="margin-top:8px"><i style="width:${p.progress * 100}%"></i></div>` : ''}</div>
     <span class="badge ${STATUS[p.status]?.[1]}">${STATUS[p.status]?.[0] || p.status}${p.status === 'running' ? ' · ' + STAGE_HE[p.stage] : ''}</span></div>`).join('') || '<div class="card muted">אין עדיין פרויקטים. <a href="#/">העלה סרטון</a></div>'}</div>`;
  if (ps.some(p => p.status === 'running' || p.status === 'queued')) timer = setInterval(() => location.hash.startsWith('#/projects') && projectsView(), 4000);
}

let P = null, CUES = [], TAB = 'subs';
async function projectView(id) {
  P = await api('/projects/' + id);
  const active = ['transcribe', 'segment', 'translate', 'subtitles', ...(P.dub ? ['dub'] : []), 'render'];
  const doneSet = new Set(P.done || []);
  const working = P.status === 'running' || P.status === 'queued';
  app.innerHTML = `
   <div class="row"><h1 class="sp">${P.mode === 'miraculous' ? '🐞 ' : ''}${esc(P.name)}</h1>
     <span class="badge ${STATUS[P.status]?.[1]}">${STATUS[P.status]?.[0]}</span></div>
   <p class="sub">${P.language ? 'שפת מקור שזוהתה: <b>' + (LANGS[P.language] || P.language) + '</b>' : 'מזהה שפה…'}${P.mixed_languages ? ' (סרטון רב-לשוני: ' + Object.keys(P.mixed_languages).map(l => LANGS[l] || l).join(', ') + ')' : ''}
     ${P.speakers ? ' · ' + P.speakers.length + ' דוברים' : ''} ${P.duration ? ' · ' + fmt(P.duration) : ''}</p>
   ${working || P.status === 'error' || P.status === 'paused' ? `<div class="card">
     <div class="row"><b>${STAGE_HE[P.stage] || P.stage}</b><span class="sp"></span><b>${Math.round(P.progress * 100)}%</b></div>
     <div style="height:10px"></div><div class="bar"><i style="width:${P.progress * 100}%"></i></div>
     <div class="stages">${active.map(s => `<div class="stage ${doneSet.has(s) ? 'done' : ''} ${P.stage === s && working ? 'cur' : ''}">${doneSet.has(s) ? '✓ ' : ''}${STAGE_HE[s]}${P.stage === s && working ? ' ' + Math.round(P.stage_progress * 100) + '%' : ''}</div>`).join('')}</div>
     ${P.error ? `<p style="color:var(--bad)">⚠️ ${esc(P.error)}</p>` : ''}
     <div class="row">${working ? '<button class="btn sm" id="pause">⏸ השהיה</button>' : '<button class="btn pri sm" id="resume">▶ המשך מהנקודה שנעצרה</button>'}</div>
     <details style="margin-top:10px"><summary class="muted small">יומן עבודה</summary><div class="log">${esc((P.log || []).join('\n'))}</div></details></div>` : ''}
   <div id="work"></div>`;
  if ($('#pause')) $('#pause').onclick = async () => { await api(`/projects/${id}/pause`, {method: 'POST'}); toast('יושהה בסוף השלב הנוכחי'); };
  if ($('#resume')) $('#resume').onclick = async () => { await api(`/projects/${id}/resume`, {method: 'POST'}); projectView(id); };
  if (working) timer = setInterval(async () => {
    const q = await api('/projects/' + id);
    if (q.status !== P.status || q.stage !== P.stage || Math.abs(q.progress - P.progress) > 0.004) { clearInterval(timer); projectView(id); }
  }, 3000);
  if (doneSet.has('translate')) await workArea(id);
}

async function workArea(id) {
  CUES = await api(`/projects/${id}/cues`);
  const o = P.outputs || {};
  const vsrc = `/api/projects/${id}/file/source`;
  $('#work').innerHTML = `
   <div class="card"><div class="prevbox"><video id="vid" controls playsinline preload="metadata" src="${vsrc}">
     ${(P.done || []).includes('subtitles') ? `<track kind="subtitles" srclang="he" label="עברית" src="/api/projects/${id}/file/subtitles_he.vtt?t=${P.updated}" default>` : ''}</video></div></div>
   <div class="tabs">${[['subs', '✏️ עריכת כתוביות'], ['style', '🎨 עיצוב'], ['dub', '🎙️ דיבוב'], ['dl', '⬇️ הורדה']].map(([k, v]) => `<button data-t="${k}" class="${TAB === k ? 'on' : ''}">${v}</button>`).join('')}</div>
   <div id="tab"></div>`;
  document.querySelectorAll('.tabs button').forEach(b => b.onclick = () => { TAB = b.dataset.t; document.querySelectorAll('.tabs button').forEach(x => x.classList.toggle('on', x === b)); renderTab(id); });
  applyCueStyle();
  const vid = $('#vid');
  vid.ontimeupdate = () => { const t = vid.currentTime; document.querySelectorAll('.cue').forEach(el => el.classList.toggle('cur', t >= +el.dataset.s && t <= +el.dataset.e)); };
  renderTab(id);
}

function applyCueStyle() {
  const s = P.style || {}; let st = $('#cuestyle'); if (!st) { st = document.createElement('style'); st.id = 'cuestyle'; document.head.appendChild(st); }
  st.textContent = `video::cue{font-size:${(s.size || 100) * 0.011}em;color:${s.color || '#fff'};background:${s.box ? 'rgba(0,0,0,.6)' : 'transparent'};text-shadow:${s.box ? 'none' : '0 0 3px #000,0 0 3px #000,1px 1px 2px #000'}}`;
  const tr = $('#vid')?.textTracks?.[0];
  if (tr) for (const c of tr.cues || []) { c.line = s.position === 'top' ? 1 : -2; }
}

function renderTab(id) {
  const el = $('#tab');
  if (TAB === 'subs') return subsTab(el, id);
  if (TAB === 'style') return styleTab(el, id);
  if (TAB === 'dub') return dubTab(el, id);
  return dlTab(el, id);
}

function isWarn(c) { return (c.flags || []).some(f => ['low_confidence', 'term_lost', 'length'].includes(f) || f.startsWith('name?') || f.startsWith('fuzzy:')); }
function subsTab(el, id) {
  const warnN = CUES.filter(c => isWarn(c) && !c.edited).length;
  el.innerHTML = `<div class="row" style="margin-bottom:10px"><span class="muted">${CUES.length} כתוביות · <b style="color:var(--warn)">${warnN}</b> לבדיקה</span><span class="sp"></span>
    <label class="chip small"><input type="checkbox" id="onlyw"> רק מה שהמערכת לא בטוחה בו</label>
    <button class="btn sm" id="retr" title="תרגום מחדש של שורות שלא ערכת, עם המילון המעודכן">↻ תרגום מחדש</button>
    <button class="btn pri sm" id="rerender">💾 שמירה ויצירת וידאו</button></div>
    <div id="cues"></div>`;
  const draw = () => {
    const only = $('#onlyw').checked;
    $('#cues').innerHTML = CUES.filter(c => !only || (isWarn(c) && !c.edited)).map(c => {
      const names = (c.flags || []).filter(f => f.startsWith('name?')).map(f => f.slice(6));
      const fl = (c.flags || []).filter(f => !f.startsWith('name?'));
      return `<div class="cue ${c.edited ? 'edited' : isWarn(c) ? 'warn' : ''}" data-id="${c.id}" data-s="${c.start}" data-e="${c.end}">
       <div><div class="t" data-seek="${c.start}">▶ ${fmt(c.start)}</div><div class="small muted">${esc(c.speaker_name || c.speaker || '')}</div>
         ${c.conf != null ? `<span class="badge ${c.conf > .6 ? 'ok' : c.conf > .45 ? 'warn' : 'bad'}">${Math.round(c.conf * 100)}%</span>` : ''}</div>
       <div><div class="src">${c.lang && P.mixed_languages ? `[${c.lang}] ` : ''}${esc(c.text)}</div>
        <textarea rows="1">${esc(c.he || '')}</textarea>
        <div class="alts">
         ${(c.alts || []).map(a => `<span class="alt" title="תרגום חלופי — לחץ לבחירה">${esc(a)}</span>`).join('')}
         ${(c.terms || []).map(t => `<span class="term ${t.status === 'unverified' ? 'unv' : ''}" data-term="${t.id}" title="${t.status === 'unverified' ? 'תרגום מונח לא מאומת — לחץ לבחירה במילון' : 'מונח מהמילון'}">${esc(t.he)}</span>`).join('')}
         ${(c.terms || []).filter(t => t.heard).map(t => `<span class="alt" data-alias="${esc(t.heard)}" data-eid="${t.id}" title="זוהה לפי צליל — אשר כדי שיזוהה תמיד">שמעתי "${esc(t.heard)}" → ${esc(t.he)} ✓ נכון</span>`).join('')}
         ${names.map(n => `<span class="alt" data-addname="${esc(n)}" title="שם לא מוכר — הוסף למילון">➕ ${esc(n)}?</span>`).join('')}
         ${fl.includes('low_confidence') ? '<span class="badge warn">ביטחון נמוך</span>' : ''}${fl.includes('term_lost') ? '<span class="badge bad">מונח אבד</span>' : ''}${fl.includes('memory') ? '<span class="badge ok">מהזיכרון</span>' : ''}${c.edited ? '<span class="badge ok">נערך ✓</span>' : ''}
        </div></div></div>`;
    }).join('');
  };
  $('#onlyw').onchange = draw; draw();
  $('#cues').addEventListener('click', e => {
    const card = e.target.closest('.cue'); if (!card) return;
    if (e.target.dataset.seek) { const v = $('#vid'); v.currentTime = +e.target.dataset.seek; v.play(); }
    if (e.target.dataset.alias) { api('/dict/' + (P.mode === 'miraculous' ? 'miraculous' : 'personal') + '/alias', {method: 'POST', body: {id: e.target.dataset.eid, alias: e.target.dataset.alias}}).then(() => { e.target.textContent = '✓ נשמר במילון'; delete e.target.dataset.alias; }); return; }
    if (e.target.classList.contains('alt') && !e.target.dataset.addname) { card.querySelector('textarea').value = e.target.textContent; save(card); }
    if (e.target.dataset.term) location.hash = '#/dict/' + (P.mode === 'miraculous' ? 'miraculous' : 'personal') + ':' + e.target.dataset.term;
    if (e.target.dataset.addname) addNameDialog(e.target.dataset.addname);
  });
  $('#cues').addEventListener('change', e => { if (e.target.tagName === 'TEXTAREA') save(e.target.closest('.cue')); });
  async function save(card) {
    const cid = +card.dataset.id, he = card.querySelector('textarea').value;
    const r = await api(`/projects/${id}/cues/${cid}`, {method: 'PUT', body: {he, remember: true}});
    const c = CUES.find(x => x.id === cid); Object.assign(c, r); card.className = 'cue edited'; toast('נשמר — התיקון יופעל גם בפרקים הבאים');
  }
  $('#retr').onclick = async () => { if (!confirm('לתרגם מחדש את כל השורות שלא ערכת (עם המילון המעודכן)?')) return; await api(`/projects/${id}/retranslate`, {method: 'POST', body: {}}); projectView(id); };
  $('#rerender').onclick = async () => { await api(`/projects/${id}/render`, {method: 'POST', body: {redub: P.dub}}); toast('יוצר וידאו מעודכן…'); projectView(id); };
}

function addNameDialog(name) {
  const he = prompt(`איך לכתוב "${name}" בעברית? (יישמר במילון ${P.mode === 'miraculous' ? 'החיפושית' : 'האישי'})`);
  if (!he) return;
  const book = P.mode === 'miraculous' ? 'miraculous' : 'personal';
  api('/dict/' + book, {method: 'POST', body: {type: 'character', names: {pt: [name], fr: [name], en: [name], es: [name]}, he: [he]}}).then(() => toast('נוסף למילון. לחץ "תרגום מחדש" כדי להחיל.'));
}

function styleTab(el, id) {
  const s = Object.assign({size: 100, color: '#FFFFFF', position: 'bottom', box: false}, P.style || {});
  el.innerHTML = `<div class="card grid g2">
   <div><label class="f">גודל כתוביות: <b id="szv">${s.size}%</b></label><input type="range" id="sz" min="60" max="160" step="5" value="${s.size}" style="width:100%">
   <label class="f">צבע</label><div class="row">${['#FFFFFF', '#FFE45C', '#7DF9FF', '#B5FF9E'].map(c => `<button class="btn sm col" data-c="${c}" style="background:${c};color:#000;${c === s.color ? 'outline:3px solid var(--pri)' : ''}">Aa</button>`).join('')}<input type="color" id="colp" value="${s.color}"></div></div>
   <div><label class="f">מיקום</label><div class="row"><label class="chip"><input type="radio" name="pos" value="bottom" ${s.position !== 'top' ? 'checked' : ''}> למטה</label><label class="chip"><input type="radio" name="pos" value="top" ${s.position === 'top' ? 'checked' : ''}> למעלה</label></div>
   <label class="f">רקע</label><label class="chip"><input type="checkbox" id="box" ${s.box ? 'checked' : ''}> קופסה כהה מאחורי הטקסט</label></div>
   <div><button class="btn pri" id="apply">שמירה ויצירת וידאו בעיצוב הזה</button><p class="small muted">התצוגה בנגן מתעדכנת מיד. הווידאו להורדה נוצר מחדש עם העיצוב.</p></div></div>`;
  const upd = () => { P.style = s; applyCueStyle(); };
  $('#sz').oninput = e => { s.size = +e.target.value; $('#szv').textContent = s.size + '%'; upd(); };
  el.querySelectorAll('.col').forEach(b => b.onclick = () => { s.color = b.dataset.c; $('#colp').value = s.color; styleTab(el, id); upd(); });
  $('#colp').oninput = e => { s.color = e.target.value.toUpperCase(); upd(); };
  el.querySelectorAll('[name=pos]').forEach(r => r.onchange = () => { s.position = r.value; upd(); });
  $('#box').onchange = e => { s.box = e.target.checked; upd(); };
  $('#apply').onclick = async () => { await api(`/projects/${id}/render`, {method: 'POST', body: {style: s, redub: false}}); toast('יוצר וידאו…'); projectView(id); };
}

const VOICES = {woman: 'אישה', man: 'גבר', girl: 'נערה', boy: 'נער', deep: 'קול עמוק', tiny: 'יצור קטן (קוואמי)', narrator: 'קריין'};
function dubTab(el, id) {
  const spk = [...new Set(CUES.map(c => c.speaker))].filter(Boolean);
  const sv = P.speaker_voices || {}, sn = P.speaker_names || {};
  el.innerHTML = `<div class="card"><p class="muted">כל דובר מקבל קול עברי משלו. תן לדוברים שמות כדי לזהות אותם בעורך.</p>
    <table><tr><th>דובר</th><th>שם הדמות</th><th>קול עברי</th><th>דוגמה</th></tr>
    ${spk.map(s => { const ex = CUES.find(c => c.speaker === s); return `<tr><td>${s}</td><td><input type="text" data-n="${s}" value="${esc(sn[s] || '')}" placeholder="למשל מרינט"></td>
      <td><select data-v="${s}"><option value="">אוטומטי</option>${Object.entries(VOICES).map(([k, v]) => `<option value="${k}" ${sv[s] === k ? 'selected' : ''}>${v}</option>`).join('')}</select></td>
      <td class="small muted" style="max-width:260px">${esc(ex?.he || '')}<br><span class="t" data-seek="${ex?.start}" style="cursor:pointer;color:var(--pri2)">▶ ${fmt(ex?.start)}</span></td></tr>`; }).join('')}</table>
    <div style="height:12px"></div><label class="chip"><input type="checkbox" id="dubon" ${P.dub ? 'checked' : ''}> ליצור גרסה מדובבת לעברית</label>
    <label class="chip"><input type="checkbox" id="clone" ${P.voice_clone ? 'checked' : ''}> 🗣️ כל דמות מדברת עברית בקול המקורי שלה</label>
    <p class="muted small">שיבוט קול: הקול של כל דמות נלקח מהפרק עצמו. איטי יותר (כ-3 שניות עיבוד לכל שנייה של דיבור במחשב בלי כרטיס מסך) והקול דומה למקור אבל לא זהה. מתאים לצפייה אישית בלבד, לא לפרסום, כי אלה קולות של שחקנים אמיתיים.</p>
    <div style="height:12px"></div><button class="btn pri" id="savedub">שמירה ויצירת דיבוב</button>
    <p class="small muted">הדיבוב מפריד את הדיבור המקורי מהמוזיקה, משמיע את התרגום בקולות עבריים ומתאים כל משפט לזמן שלו. מנוע הקול: Piper (קוד פתוח, עובד בלי אינטרנט).</p></div>`;
  el.addEventListener('click', e => { if (e.target.dataset.seek) { const v = $('#vid'); v.currentTime = +e.target.dataset.seek; v.play(); } });
  $('#savedub').onclick = async () => {
    const voices = {}, names = {};
    el.querySelectorAll('[data-v]').forEach(s => { if (s.value) voices[s.dataset.v] = s.value; });
    el.querySelectorAll('[data-n]').forEach(i => { if (i.value.trim()) names[i.dataset.n] = i.value.trim(); });
    await api('/projects/' + id, {method: 'PATCH', body: {speaker_voices: voices, speaker_names: names, dub: $('#dubon').checked || $('#clone').checked, voice_clone: $('#clone').checked}});
    await api(`/projects/${id}/render`, {method: 'POST', body: {dub: $('#dubon').checked || $('#clone').checked, voice_clone: $('#clone').checked, speaker_voices: voices, redub: true}});
    toast('יוצר דיבוב…'); projectView(id);
  };
}

function dlTab(el, id) {
  const o = P.outputs || {}, f = n => `/api/projects/${id}/file/${n}`;
  const item = (name, label, desc, video) => o && (video ? Object.values(o).includes(name) : (P.done || []).includes('subtitles')) ? `<div class="card"><b>${label}</b><p class="small muted">${desc}</p>
     <div class="row"><a class="btn pri sm" href="${f(name)}?download=1">⬇️ הורדה</a>${video ? `<button class="btn sm" data-share="${name}">📱 שמירה לגלריה</button><a class="btn sm" href="${f(name)}" target="_blank">▶ צפייה</a>` : ''}</div></div>` : '';
  const ready = Object.keys(o).length && (P.done || []).includes('render');
  el.innerHTML = `${!ready ? '<div class="card muted">הווידאו עדיין נוצר… הכתוביות זמינות להורדה כבר עכשיו.</div><div style="height:10px"></div>' : ''}<div class="grid g2">
   ${ready ? item('video_he_subtitles.mp4', '🎬 וידאו עם כתוביות בעברית', 'הקול המקורי + כתוביות צרובות', true) : ''}
   ${ready ? item('video_he_dub.mp4', '🎙️ וידאו מדובב + כתוביות', 'דיבוב עברי וכתוביות', true) : ''}
   ${ready ? item('video_he_dub_nosubs.mp4', '🎙️ וידאו מדובב בלבד', 'דיבוב עברי בלי כתוביות', true) : ''}
   ${item('subtitles_he.srt', '📄 כתוביות SRT', 'לנגנים כמו VLC, טלוויזיות חכמות')}
   ${item('subtitles_he.vtt', '📄 כתוביות VTT', 'לאתרים ונגני רשת')}</div>
   <p class="small muted">באייפון: "שמירה לגלריה" פותח את תפריט השיתוף, ובו בוחרים "שמור סרטון". באנדרואיד הקובץ נשמר בהורדות ומופיע בגלריה.</p>`;
  el.querySelectorAll('[data-share]').forEach(b => b.onclick = async () => {
    const n = b.dataset.share;
    try {
      b.disabled = true; b.textContent = 'מכין…';
      const blob = await (await fetch(f(n))).blob();
      const file = new File([blob], `${P.name}_${n}`, {type: 'video/mp4'});
      if (navigator.canShare && navigator.canShare({files: [file]})) await navigator.share({files: [file], title: P.name});
      else { const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = file.name; a.click(); }
    } catch (e) { toast('השמירה בוטלה'); } finally { b.disabled = false; b.textContent = '📱 שמירה לגלריה'; }
  });
}

// ------------------------------------------------------------------ Miraculous zone
async function miraculousView() {
  const kb = await api('/dict/miraculous');
  const unv = kb.filter(e => e.status === 'unverified').length;
  const by = {}; kb.forEach(e => (by[e.type] = by[e.type] || []).push(e));
  app.innerHTML = `<div class="hero-lb"><h1>🐞 Miraculous Translation Mode</h1>
     <p style="font-size:18px;margin:0">מצב תרגום מיוחד לחיפושית המופלאה: מכיר את הדמויות, הקוואמים, הכוחות, הנבלים והמשפטים החוזרים, ושומר על אותו תרגום לאורך כל הפרק ובין הפרקים.</p></div>
   <div style="height:16px"></div>${uploader('miraculous')}
   <h2>מאגר הידע של הסדרה</h2>
   <div class="card"><div class="row"><span>${kb.length} ערכים</span><span class="sp"></span>${unv ? `<span class="badge warn">${unv} תרגומים עבריים לא מאומתים — בחר את הנכון</span>` : '<span class="badge ok">הכל מאומת</span>'}<a class="btn sm" href="#/dict/miraculous">ניהול המילון</a></div>
   <p class="small muted">שמות המקור (צרפתית/אנגלית/פורטוגזית) מבוססים על הסדרה. את השמות בדיבוב העברי הרשמי לא ניתן היה לאמת ממקור אמין, לכן הם מסומנים "לא מאומת" עם חלופות — בחירה שלך הופכת אותם למאומתים ותחול בכל הפרקים.</p>
   ${Object.entries(by).map(([t, es]) => `<details><summary><b>${TYPES[t] || t}</b> <span class="muted">(${es.length})</span></summary><div class="row" style="margin:8px 0 14px">${es.map(e => `<a class="term ${e.status === 'unverified' ? 'unv' : ''}" href="#/dict/miraculous:${e.id}">${esc(e.he[0])} <span class="muted ltr">${esc((e.names.fr || e.names.en || [])[0] || '')}</span></a>`).join('')}</div></details>`).join('')}</div>`;
  bindUploader();
}

// ------------------------------------------------------------------ dictionary
async function dictView(arg) {
  let [book, focus] = (arg || 'personal').split(':');
  if (!['personal', 'miraculous'].includes(book)) book = 'personal';
  const list = await api('/dict/' + book);
  const mem = await api('/memory/' + (book === 'miraculous' ? 'miraculous' : 'general'));
  app.innerHTML = `<h1>המילון שלי</h1><p class="sub">שמות ומונחים קבועים. כל תיקון נשמר ומופעל אוטומטית בפרקים הבאים.</p>
   <div class="tabs"><button class="${book === 'personal' ? 'on' : ''}" onclick="location.hash='#/dict/personal'">📘 מילון אישי</button><button class="${book === 'miraculous' ? 'on' : ''}" onclick="location.hash='#/dict/miraculous'">🐞 מילון החיפושית המופלאה</button></div>
   <div class="card"><div class="row"><input type="text" id="q" placeholder="חיפוש…" style="max-width:260px">
     <label class="chip small"><input type="checkbox" id="unv"> רק לא מאומתים</label><span class="sp"></span>
     <button class="btn pri sm" id="add">＋ מונח חדש</button><a class="btn sm" href="/api/dict/${book}/export" download="dictionary_${book}.json">⬇️ גיבוי</a>
     <label class="btn sm">⬆️ שחזור<input type="file" id="imp" accept=".json" hidden></label></div>
     <p class="small muted">${Object.keys(mem).length} משפטים שתיקנת נשמרו בזיכרון התרגום${book === 'miraculous' ? ' של החיפושית' : ''}.</p>
     <div id="form"></div><div style="overflow-x:auto"><table id="tbl"></table></div></div>`;
  const draw = () => {
    const q = $('#q').value.trim().toLowerCase(), u = $('#unv').checked;
    const rows = list.filter(e => (!u || e.status === 'unverified') && (!q || JSON.stringify(e).toLowerCase().includes(q)));
    $('#tbl').innerHTML = `<tr><th>סוג</th><th>שם במקור</th><th>בעברית</th><th>מצב</th><th></th></tr>` + rows.map(e => `<tr id="e-${e.id}" ${e.id === focus ? 'style="background:#2b2366"' : ''}>
      <td class="small">${TYPES[e.type] || e.type}</td>
      <td class="ltr small">${esc([...new Set(Object.values(e.names || {}).flat())].join(' · '))}</td>
      <td>${e.he.map((h, i) => `<span class="${i ? 'alt' : 'term'}" data-choose="${e.id}" data-i="${i}" title="${i ? 'לחץ כדי לבחור בתרגום הזה' : 'התרגום שבשימוש'}">${esc(h)}</span>`).join(' ')}</td>
      <td>${e.status === 'unverified' ? '<span class="badge warn">לא מאומת</span>' : e.status === 'user' ? '<span class="badge ok">שלך</span>' : '<span class="badge">מאומת</span>'}</td>
      <td><button class="btn sm" data-edit="${e.id}">עריכה</button></td></tr>`).join('');
  };
  $('#q').oninput = draw; $('#unv').onchange = draw; draw();
  if (focus) setTimeout(() => $('#e-' + focus)?.scrollIntoView({block: 'center'}), 50);
  const saveEntry = async e => { await api('/dict/' + book, {method: 'POST', body: e}); toast('נשמר במילון'); dictView(book); };
  $('#tbl').onclick = e => {
    const t = e.target;
    if (t.dataset.choose) { const en = list.find(x => x.id === t.dataset.choose); const he = [...en.he]; const [c] = he.splice(+t.dataset.i, 1); saveEntry({...en, he: [c, ...he]}); }
    if (t.dataset.edit) form(list.find(x => x.id === t.dataset.edit));
  };
  $('#add').onclick = () => form({type: 'character', names: {}, he: [], gender: ''});
  $('#imp').onchange = async e => { const j = JSON.parse(await e.target.files[0].text()); await api(`/dict/${book}/import`, {method: 'POST', body: j}); toast('שוחזר'); dictView(book); };
  function form(en) {
    $('#form').innerHTML = `<div class="card" style="margin:12px 0;background:var(--card2)"><div class="grid g2">
      <div><label class="f">סוג</label><select id="f-type">${Object.entries(TYPES).map(([k, v]) => `<option value="${k}" ${en.type === k ? 'selected' : ''}>${v}</option>`).join('')}</select>
      <label class="f">שם במקור (אפשר כמה, מופרדים בפסיק — כל השפות)</label><input type="text" id="f-src" class="ltr" value="${esc([...new Set(Object.values(en.names || {}).flat())].join(', '))}">
      <label class="f">מין (לדקדוק)</label><select id="f-g"><option value="">—</option><option value="f" ${en.gender === 'f' ? 'selected' : ''}>נקבה</option><option value="m" ${en.gender === 'm' ? 'selected' : ''}>זכר</option></select></div>
      <div><label class="f">תרגום עברי (הראשון ישמש; חלופות מופרדות בפסיק)</label><input type="text" id="f-he" value="${esc(en.he.join(', '))}">
      <label class="f">הערה</label><input type="text" id="f-note" value="${esc(en.note || '')}">
      <div style="height:14px"></div><div class="row"><button class="btn pri" id="f-save">שמירה</button>${en.id && en.source === 'user' ? '<button class="btn" id="f-del">מחיקה</button>' : ''}<button class="btn" id="f-x">ביטול</button></div></div></div></div>`;
    $('#f-x').onclick = () => $('#form').innerHTML = '';
    if ($('#f-del')) $('#f-del').onclick = async () => { await api(`/dict/${book}/${en.id}`, {method: 'DELETE'}); dictView(book); };
    $('#f-save').onclick = () => {
      const src = $('#f-src').value.split(',').map(s => s.trim()).filter(Boolean);
      const names = en.id && en.source !== 'user' ? en.names : {fr: src, en: src, pt: src, es: src};
      if (en.id && en.source !== 'user') { names.fr = [...new Set([...(names.fr || []), ...src])]; }
      saveEntry({id: en.id, type: $('#f-type').value, names, he: $('#f-he').value.split(',').map(s => s.trim()).filter(Boolean), gender: $('#f-g').value, note: $('#f-note').value});
    };
    $('#form').scrollIntoView({block: 'nearest'});
  }
}

// ------------------------------------------------------------------ settings
async function settingsView() {
  const s = await api('/settings');
  app.innerHTML = `<h1>הגדרות ועלויות</h1>
   <div class="card"><h3 style="margin-top:0">מנוע תרגום</h3>
    <select id="eng"><option value="auto">אוטומטי (לפי הזיכרון בשרת)</option><option value="nllb-1.3b">NLLB 1.3B — מהיר, קוד פתוח, ללא עלות</option>
     <option value="nllb-3.3b">NLLB 3.3B — מדויק יותר, איטי פי 2, צריך 8GB+ זיכרון</option><option value="llm">מודל שפה (LLM) — הכי טוב בהקשר ובבדיחות</option></select>
    <div id="llm" ${s.engine === 'llm' ? '' : 'hidden'}><label class="f">כתובת API תואמת OpenAI</label><input type="url" id="url" class="ltr" value="${esc(s.llm_base_url)}" placeholder="http://localhost:11434/v1  (Ollama על השרת שלך)">
     <label class="f">שם מודל</label><input type="text" id="model" class="ltr" value="${esc(s.llm_model)}" placeholder="qwen2.5:14b / llama-3.3-70b-versatile">
     <label class="f">מפתח API (אם צריך)</label><input type="password" id="key" class="ltr" value="${esc(s.llm_api_key)}">
     <p class="small muted">אופציונלי לגמרי. Ollama על השרת שלך = חינם אבל דורש שרת חזק (16GB+ זיכרון, רצוי GPU). שירות חיצוני (Groq, OpenRouter, Claude, OpenAI) עולה כסף או מוגבל במכסה חינמית.</p></div>
    <div style="height:12px"></div><button class="btn pri" id="save">שמירה</button></div>
   <div style="height:14px"></div><div id="lim"></div>
   <div style="height:14px"></div><div class="card"><h3 style="margin-top:0">עלויות ומגבלות — בכנות</h3><ul class="muted">
    <li>כל המנועים כברירת מחדל הם קוד פתוח ורצים על השרת שלך: Whisper (זיהוי דיבור), NLLB (תרגום), Piper (קול עברי), UVR (הפרדת קולות). אין מנוי ואין תשלום לפי שימוש.</li>
    <li>העלות היחידה היא השרת עצמו. אפשרות חינמית: Oracle Cloud Always Free (4 ליבות ARM, 24GB זיכרון, 200GB דיסק). אפשרות זולה: VPS עם 4 ליבות ו-16GB זיכרון בכ-15–30$ לחודש. אפשר גם להריץ על המחשב בבית.</li>
    <li>בלי GPU התהליך איטי: פרק של 22 דקות לוקח כ-15–25 דקות לכתוביות וכ-35–45 דקות עם דיבוב (נמדד על 4 ליבות).</li>
    <li>איכות: NLLB מתרגם משפט-משפט ולכן חלש יותר בהקשר, בבדיחות ובמגדר מאשר מודל שפה גדול. המילון, הזיכרון והעורך נועדו לפצות על כך, והאיכות משתפרת ככל שמתקנים.</li>
    <li>הקול העברי הוא קול אחד בסיסי (Piper) שמשנים לו גובה ומהירות לכל דמות, ולא שחקני דיבוב.</li>
    <li>אחסון: כל פרק תופס בערך פי 3 מגודל הקובץ המקורי (מקור, וידאו עם כתוביות, גרסה מדובבת). מחק פרויקטים ישנים כדי לפנות מקום.</li></ul></div>`;
  $('#eng').value = s.engine; $('#eng').onchange = () => $('#llm').hidden = $('#eng').value !== 'llm';
  $('#save').onclick = async () => { await api('/settings', {method: 'PUT', body: {engine: $('#eng').value, llm_base_url: $('#url').value, llm_model: $('#model').value, llm_api_key: $('#key').value}}); toast('נשמר'); };
  $('#lim').innerHTML = await limitsCard();
}

route();
