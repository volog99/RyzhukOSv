
/* Schermata di avvio.
   Compare UNA volta per apertura del programma e mai durante l'uso:
   - non riparte se la pagina si ricarica nella stessa scheda (sessionStorage);
   - non parte se il programma e' gia' aperto in un'altra scheda (BroadcastChannel);
   - non dipende dal flusso di eventi: una riconnessione non la richiama;
   - finita o saltata, il suo nodo viene tolto dalla pagina: non puo' riapparire.
   Si spegne dal pannello (Aspetto > Schermata di avvio animata). */
(function () {
  var canale = null;
  try {
    canale = new BroadcastChannel('ryzhukos-hub');
    canale.onmessage = function (e) { if (e.data === 'ci-sei') canale.postMessage('si'); };
  } catch (e) { canale = null; }

  var el = document.getElementById('avvio');
  if (!el) return;
  function leggi(area, chiave) { try { return window[area].getItem(chiave); } catch (e) { return null; } }
  function scrivi(area, chiave, valore) { try { window[area].setItem(chiave, valore); } catch (e) {} }
  if (window.__ryzhukosAvvio || leggi('sessionStorage', 'hub.avvio.visto') === '1'
      || leggi('localStorage', 'hub.avvio') === 'off') { el.remove(); return; }
  window.__ryzhukosAvvio = true;
  scrivi('sessionStorage', 'hub.avvio.visto', '1');
  el.hidden = false;

  var chiuso = false, fine = null;
  var ridotto = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  function chiudi(subito) {
    if (chiuso) return;
    chiuso = true;
    clearTimeout(fine);
    document.removeEventListener('keydown', tasto, true);
    if (subito || ridotto) { el.remove(); return; }
    el.classList.add('via');
    setTimeout(function () { el.remove(); }, 750);
  }
  function tasto(ev) { ev.preventDefault(); ev.stopPropagation(); chiudi(false); }
  el.addEventListener('click', function () { chiudi(false); });
  el.addEventListener('touchstart', function () { chiudi(false); }, {passive: true});
  document.addEventListener('keydown', tasto, true);

  // la preferenza vera sta nel pannello: se e' spenta, via subito e ricordalo per la prossima volta
  fetch('/api/panel', {headers: {'X-Hub-Token': '__HUB_TOKEN__'}})
    .then(function (r) { return r.json(); })
    .then(function (d) {
      var riga = (d.settings || []).filter(function (x) { return x.key === 'schermata_avvio'; })[0];
      var acceso = !riga || riga.value !== false;
      scrivi('localStorage', 'hub.avvio', acceso ? 'on' : 'off');
      if (!acceso) chiudi(true);
    })
    .catch(function () {});

  function parti() {
    if (chiuso) return;
    var img = new Image();
    img.alt = '';
    img.onload = function () {
      if (chiuso) return;
      // la costruzione finisce a ~10,5 s; il logo resta fermo un attimo, poi si entra
      fine = setTimeout(function () { chiudi(false); }, ridotto ? 1500 : 11200);
    };
    img.onerror = function () { chiudi(true); };
    img.src = '/vendor/brand/ryzhukos-avvio.svg';
    el.insertBefore(img, el.firstChild);
  }
  function quandoVisibile() {
    // in una scheda aperta sullo sfondo l'animazione aspetta di essere guardata
    if (document.visibilityState === 'visible') { parti(); return; }
    document.addEventListener('visibilitychange', function una() {
      if (document.visibilityState !== 'visible') return;
      document.removeEventListener('visibilitychange', una);
      parti();
    });
  }
  if (!canale) { quandoVisibile(); return; }
  var altro = false;
  var ascolta = function (e) { if (e.data === 'si') altro = true; };
  canale.addEventListener('message', ascolta);
  canale.postMessage('ci-sei');
  setTimeout(function () {
    canale.removeEventListener('message', ascolta);
    if (altro) chiudi(true); else quandoVisibile();
  }, 160);
})();


let TOKEN = new URLSearchParams(location.search).get('token')
         || localStorage.getItem('hub.session')
         || '__HUB_TOKEN__';
// I nomi dei modelli arrivano dal server (state.catalog): qui restano solo
// come ripiego, perche' una seconda lista che invecchia da sola e' come non
// averla.
const PROVIDERS = [
  {id: 'anthropic', label: 'Anthropic (Claude)', models: ['claude-opus-5', 'claude-sonnet-5', 'claude-haiku-4-5-20251001'], needsKey: true},
  {id: 'deepseek', label: 'DeepSeek', models: ['deepseek-v4-pro', 'deepseek-flash'], needsKey: true},
  {id: 'openrouter', label: 'OpenRouter', models: ['qwen/qwen3-32b', 'anthropic/claude-sonnet-5', 'meta-llama/llama-3.3-70b-instruct'], needsKey: true},
  {id: 'openai', label: 'OpenAI', models: ['gpt-4o', 'gpt-4o-mini'], needsKey: true},
  {id: 'ollama', label: 'Ollama locale', models: [], needsKey: false},
  {id: 'custom', label: 'Altro compatibile OpenAI', models: [], needsKey: true},
];

let state = {agents: [], rooms: [], missions: [], servers: [], credentials: [], totals: {}, jobs: [], tasks: [], protection: ''};
// Richieste di permesso ancora aperte: l'intestazione della chat si ridisegna
// spesso, e il chip deve restare finche' qualcuno non risponde.
const inAttesa = new Map();
let messages = [];
let live = new Map();
let selected = JSON.parse(localStorage.getItem('hub.sel') || 'null');

const $ = (id) => document.getElementById(id);
const esc = (v) => String(v == null ? '' : v).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const num = (v) => (v || 0).toLocaleString('it-IT');

// SSO: il token di sessione torna nella URL dopo il giro col provider.
(function () {
  const t = new URLSearchParams(location.search).get('token');
  if (t) { localStorage.setItem('hub.session', t); TOKEN = t;
           history.replaceState({}, '', location.pathname); }
  fetch('/api/sso/status', {headers: {'X-Hub-Token': TOKEN}})
    .then(r => r.json())
    .then(d => { if (d.configured && $('ssoBtn')) $('ssoBtn').style.display = ''; })
    .catch(() => {});
  const btn = $('ssoBtn');
  if (btn) btn.onclick = async () => {
    const r = await fetch('/api/sso/authorize', {headers: {'X-Hub-Token': TOKEN}})
      .then(x => x.json());
    if (r.authorizationUrl) location.href = r.authorizationUrl;
  };
})();
// Le opzioni per i menu a tendina arrivano dal server (/api/options): provider
// completi (anche litellm), capacita' suggerite, parametri avanzati, ricette e
// catalogo MCP. Finche' non sono arrivate, la vecchia lista PROVIDERS fa da
// ripiego, cosi' il modulo di creazione non resta mai vuoto.
let options = {providers: [], capabilitySuggestions: [], agentParams: {}, recipes: [], mcpCatalog: [], tts: false, stt: false};
function providerList() { return options.providers.length ? options.providers : PROVIDERS; }
function providerById(id) { return providerList().find(p => p.id === id); }
function providerModels(id) {
  const opt = providerById(id);
  if (opt && opt.models && opt.models.length) return opt.models;
  const fromServer = (state.catalog || {})[id];
  if (fromServer && fromServer.length) return fromServer;
  return [];
}
async function loadOptions() {
  try {
    const res = await fetch('/api/options', {headers: {'X-Hub-Token': TOKEN}});
    if (!res.ok) return;
    const data = await res.json();
    if (data.providers) options.providers = data.providers;
    if (data.capabilitySuggestions) options.capabilitySuggestions = data.capabilitySuggestions;
    if (data.agentParams) options.agentParams = data.agentParams;
    if (data.recipes) options.recipes = data.recipes;
    if (data.mcpCatalog) options.mcpCatalog = data.mcpCatalog;
    options.tts = !!data.tts;
    options.stt = !!data.stt;
    if (data.dashboard) options.dashboard = data.dashboard;
  if ($('micBtn')) $('micBtn').style.display = options.stt ? '' : 'none';
  } catch (_e) { /* senza le opzioni, restano i ripieghi locali */ }
}
const clock = (t) => new Date(t * 1000).toLocaleTimeString('it-IT', {hour12: false});

async function api(method, path, body) {
  const res = await fetch(path, {
    method,
    headers: {'Content-Type': 'application/json', 'X-Hub-Token': TOKEN},
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({error: 'risposta non leggibile'}));
  if (data.error) alert(data.error);
  return data;
}

function threadId() {
  if (!selected) return '';
  return selected.kind + ':' + selected.id;
}
function currentAgent() {
  return selected && selected.kind === 'agent'
    ? state.agents.find(a => a.id === selected.id) : null;
}
function currentRoom() {
  return selected && selected.kind === 'room'
    ? state.rooms.find(r => r.id === selected.id) : null;
}
function agentName(id) {
  const a = state.agents.find(x => x.id === id);
  return a ? a.name : id;
}

// ---------------------------------------------------------------- side

function renderSide() {
  const busy = new Set([...live.values()].map(j => j.agentId));
  const labels = {};
  for (const l of (state.labels || [])) labels[l.resource] = l;
  const pin = (kind, id) => (labels[kind + ':' + id] || {}).pinned ? '📌 ' : '';
  const pinnedFirst = (items, kind) => [...items].sort((a, b) =>
    ((labels[kind + ':' + b.id] || {}).pinned ? 1 : 0) - ((labels[kind + ':' + a.id] || {}).pinned ? 1 : 0));
  const parts = ['<h2 style="margin:2px 0 8px">Agenti</h2>'];
  if (!state.agents.length) parts.push('<div class="void" style="padding:8px 2px">Nessun agente. Premi «+ agente».</div>');
  for (const a of pinnedFirst(state.agents, 'agent')) {
    const pip = busy.has(a.id) ? 'busy' : (!a.enabled ? 'off' : (a.ready ? 'ready' : 'error'));
    const on = selected && selected.kind === 'agent' && selected.id === a.id;
    parts.push(`<div class="agent ${on ? 'on' : ''}" data-kind="agent" data-id="${a.id}">
      <div class="an"><span class="pip ${pip}"></span>${pin('agent', a.id)}${esc(a.name)}</div>
      ${a.role ? `<div class="ar">${esc(a.role)}</div>` : ''}
      <div class="am">${esc(a.kind === 'api' ? (a.model || a.provider) : a.kind)}</div>
      ${a.ready ? '' : `<div class="ar warn">${esc(a.why)}</div>`}
      <button class="ghost" data-pin="agent:${a.id}" style="padding:2px 7px;font-size:10px">${(labels['agent:' + a.id] || {}).pinned ? 'sfissa' : 'fissa'}</button>
    </div>`);
  }
  parts.push('<h2 style="margin:14px 0 8px">Stanze</h2>');
  if (!state.rooms.length) parts.push('<div class="void" style="padding:8px 2px">Nessuna stanza. Con «+ stanza» metti insieme piu\u00f9 agenti.</div>');
  for (const r of pinnedFirst(state.rooms, 'room')) {
    const on = selected && selected.kind === 'room' && selected.id === r.id;
    parts.push(`<div class="agent ${on ? 'on' : ''}" data-kind="room" data-id="${r.id}">
      <div class="an">${pin('room', r.id)}${esc(r.name)}</div>
      <div class="ar">${r.members.length ? r.members.map(agentName).map(esc).join(', ') : 'nessun membro'}</div>
      <div class="am">${esc(r.mode)}</div>
      <button class="ghost" data-pin="room:${r.id}" style="padding:2px 7px;font-size:10px">${(labels['room:' + r.id] || {}).pinned ? 'sfissa' : 'fissa'}</button>
    </div>`);
  }
  if (state.missions && state.missions.length) {
    parts.push('<h2 style="margin:14px 0 8px">Missioni</h2>');
    for (const m of state.missions) {
      const on = selected && selected.kind === 'mission' && selected.id === m.id;
      parts.push(`<div class="agent ${on ? 'on' : ''}" data-kind="mission" data-id="${m.id}">
        <div class="an"><span class="pip ${m.running ? 'busy' : 'off'}"></span>${esc(m.title.slice(0, 80))}</div>
        <div class="am">${m.running ? 'in corso' : (m.closed === false ? 'interrotta' : 'conclusa')} · ${num(m.messages)} passaggi
          ${(!m.running && m.closed === false) ? `<button class="ghost" style="padding:3px 7px;font-size:10.5px;margin-left:6px" data-riprendi="${m.id}">riprendi</button>` : ''}</div>
      </div>`);
    }
  }
  $('side').innerHTML = parts.join('');
  for (const el of $('side').querySelectorAll('.agent')) {
    el.onclick = () => select(el.dataset.kind, el.dataset.id);
  }
  for (const b of $('side').querySelectorAll('[data-pin]')) {
    b.onclick = async (ev) => {
      ev.stopPropagation();
      const resource = b.dataset.pin;
      const cur = (labels[resource] || {}).pinned;
      const out = await api('POST', '/api/labels', {resource, pinned: !cur});
      if (out.label) {
        state.labels = (state.labels || []).filter(l => l.resource !== resource).concat(out.label);
        renderSide();
      }
    };
  }
  // Una missione lasciata a meta' da un riavvio riparte dallo stesso filo:
  // quello che era stato fatto resta fatto.
  for (const el of $('side').querySelectorAll('[data-riprendi]')) {
    el.onclick = async (ev) => {
      ev.stopPropagation();
      await api('POST', `/api/missions/${el.dataset.riprendi}/resume`);
    };
  }
  const t = state.totals || {};
  $('totals').innerHTML =
    `<span class="chip">in <b>${num(t.tokensIn)}</b></span>
     <span class="chip">out <b>${num(t.tokensOut)}</b></span>
     ${t.cacheRead ? `<span class="chip">da cache <b>${num(t.cacheRead)}</b></span>` : ''}
     <span class="chip">costo <b>${t.costUsd ? '$' + t.costUsd.toFixed(3) : 'non dichiarato'}</b></span>`;
}

// -------------------------------------------------------------- thread

function renderHead() {
  const agent = currentAgent(), room = currentRoom();
  if (agent) {
    $('chatHead').innerHTML = `<h2>${esc(agent.name)}</h2>
      <span class="chips"><span class="chip">${esc(agent.kind)}</span>
      ${agent.model ? `<span class="chip">${esc(agent.model)}</span>` : ''}
      <span class="chip">in <b>${num(agent.tokensIn)}</b></span>
      <span class="chip">out <b>${num(agent.tokensOut)}</b></span>
      ${agent.costUsd ? `<span class="chip">$<b>${agent.costUsd.toFixed(3)}</b></span>` : ''}</span>`;
  } else if (room) {
    $('chatHead').innerHTML = `<h2>${esc(room.name)}</h2>
      <span class="chips">${room.members.map(m => `<span class="chip">${esc(agentName(m))}</span>`).join('')}</span>`;
  } else if (selected && selected.kind === 'mission') {
    const m = (state.missions || []).find(x => x.id === selected.id) || {};
    $('chatHead').innerHTML = `<h2>Missione</h2>
      <span class="chips"><span class="chip">${m.running ? 'in corso' : (m.closed === false ? 'interrotta' : 'conclusa')}</span></span>`;
  } else {
    $('chatHead').innerHTML = '<h2>nessuna conversazione</h2>';
  }
  if (inAttesa.size) {
    $('chatHead').insertAdjacentHTML('beforeend', [...inAttesa.values()].map(w =>
      `<span class="chip warn" id="ask-${esc(w.id)}" title="rispondi dal pannello di controllo" style="cursor:pointer" data-apri-pannello>${esc(w.agentName)} chiede: ${esc(w.label)}</span>`).join(''));
    for (const c of $('chatHead').querySelectorAll('[data-apri-pannello]')) c.onclick = () => controlPanel();
  }
  const onMission = selected && selected.kind === 'mission';
  $('msg').disabled = !!onMission;
  $('msg').placeholder = onMission
    ? 'Una missione si guarda: il capo decide da solo.'
    : 'Scrivi e premi Ctrl+Invio';
  $('sendBtn').style.display = onMission ? 'none' : '';
  const room2 = currentRoom();
  $('roomControls').innerHTML = room2
    ? `<button id="turnBtn">fai parlare</button>
       <label style="font-size:11px;color:#94a3b8">giri
       <input type="number" id="rounds" value="1" min="1" max="12" style="width:56px;margin-left:4px"></label>
       <label style="font-size:11px;color:#94a3b8"><input type="checkbox" id="thenTurn" checked> rispondono al mio messaggio</label>`
    : '';
  if (room2) $('turnBtn').onclick = () => api('POST', `/api/rooms/${room2.id}/turn`, {rounds: Number($('rounds').value) || 1});
}

function renderThread(toBottom) {
  const el = $('thread');
  const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 90;
  if (!selected) { el.innerHTML = '<div class="void">Scegli un agente o una stanza.</div>'; return; }
  const parts = [];
  if (!messages.length) {
    parts.push(`<div class="void">${currentRoom()
      ? 'Stanza vuota. Scrivi qui sotto: con la spunta attiva, i membri rispondono in ordine.'
      : 'Nessun messaggio. Scrivi qui sotto.'}</div>`);
  }
  for (const m of messages) {
    const cls = m.role === 'user' ? 'me' : (m.role === 'agent' ? 'agent' : m.role);
    const meta = m.tokensOut
      ? `<span class="when">${clock(m.createdAt)} · ${num(m.tokensIn)}/${num(m.tokensOut)} tok${m.cacheRead ? ' · ' + num(m.cacheRead) + ' da cache' : ''} · ${m.ms} ms${m.costUsd ? ' · $' + m.costUsd.toFixed(4) : ''}</span>`
      : `<span class="when">${clock(m.createdAt)}</span>`;
    const speak = options.tts && m.text
      ? `<button data-speak="${m.id}" title="leggi ad alta voce" style="margin-left:8px;background:none;border:none;cursor:pointer">🔊</button>`
      : '';
    parts.push(`<div class="msg ${cls}">
      <div class="who">${esc(m.author)} ${meta}${speak}</div>
      ${m.trace ? `<div class="body traccia">${esc(m.trace)}</div>` : ''}
      <div class="body">${esc(m.text)}</div>
      ${(m.attachments || []).length ? `<div class="chips" style="margin-top:6px">${
        m.attachments.map(a => `<span class="chip">${esc(a.name)} · ${Math.round((a.size||0)/1024)} kB</span>`).join('')
      }</div>` : ''}</div>`);
  }
  for (const [, job] of live) {
    if (job.thread !== threadId()) continue;
    parts.push(`<div class="msg agent">
      <div class="who">${esc(job.agentName)} <span class="typing">sta scrivendo</span></div>
      ${job.trace ? `<div class="body traccia">${esc(job.trace.slice(-1200))}</div>` : ''}
      ${job.text ? `<div class="body">${esc(job.text)}</div>` : ''}</div>`);
  }
  el.innerHTML = parts.join('');
  for (const b of el.querySelectorAll('[data-speak]'))
    b.onclick = async () => {
      const m = messages.find(x => x.id === b.dataset.speak);
      if (!m) return;
      const out = await api('POST', '/api/tts', {text: m.text});
      if (out && out.error) alert(out.error);
    };
  if (toBottom || atBottom) el.scrollTop = el.scrollHeight;
  const missione = selected && selected.kind === 'mission'
    && ((state.missions || []).find(x => x.id === selected.id) || {}).running;
  const busy = missione || [...live.values()].some(j => j.thread === threadId());
  $('stopBtn').style.display = busy ? '' : 'none';
}

// ---------------------------------------------------------------- pane

function renderPane() {
  const agent = currentAgent(), room = currentRoom();
  if (agent) { renderAgentPane(agent); return; }
  if (room) { renderRoomPane(room); return; }
  if (selected && selected.kind === 'mission') { renderMissionPane(selected.id); return; }
  $('paneTitle').textContent = 'scheda';
  $('paneState').textContent = '';
  $('pane').innerHTML = '<div class="void">Scegli un agente o una stanza a sinistra.</div>';
}

function renderMissionPane(id) {
  const m = (state.missions || []).find(x => x.id === id);
  $('paneTitle').textContent = 'scheda missione';
  if (!m) {
    $('paneState').textContent = '';
    $('pane').innerHTML = '<div class="void">Missione non trovata: forse la conversazione e\' stata svuotata.</div>';
    return;
  }
  const interrotta = !m.running && m.closed === false;
  $('paneState').innerHTML = m.running ? '<span class="ok">in corso</span>'
    : (interrotta ? '<span class="ko">interrotta</span>' : '<span>conclusa</span>');
  $('pane').innerHTML = `
    <div class="field"><label>capo</label><input type="text" value="${esc(m.boss || '—')}" disabled></div>
    <div class="field"><label>obiettivo</label><textarea disabled style="min-height:90px">${esc(m.objective || m.title)}</textarea></div>
    <div class="field"><label>avviata</label><input type="text" value="${m.startedAt ? new Date(m.startedAt * 1000).toLocaleString('it-IT') : '—'}" disabled></div>
    <div class="field"><label>passaggi nel filo</label><input type="text" value="${num(m.messages)}" disabled></div>
    <div style="font-size:11px;color:#94a3b8;margin:4px 0 10px">Una missione non si comanda dalla chat: il capo decide le mosse da solo. Da qui la fermi, o la riprendi se un riavvio l'ha lasciata a meta'.</div>
    <div class="row">
      ${m.running ? '<button class="danger" id="missionStop">ferma la missione</button>' : ''}
      ${interrotta ? '<button class="primary" id="missionResume">riprendi</button>' : ''}
    </div>`;
  if ($('missionStop')) $('missionStop').onclick = async () => {
    if (!confirm('Fermo la missione? Il capo non fara\' altre mosse; quello che e\' gia\' fatto resta.')) return;
    const out = await api('POST', `/api/missions/${m.id}/stop`, {});
    if (out && out.error) alert(out.error);
  };
  if ($('missionResume')) $('missionResume').onclick = () => api('POST', `/api/missions/${m.id}/resume`, {});
}

function renderAgentPane(a) {
  $('paneTitle').textContent = 'scheda agente';
  $('paneState').innerHTML = a.ready ? '<span class="ok">pronto</span>' : '<span class="ko">non pronto</span>';
  const creds = state.credentials.map(c =>
    `<option value="${c.id}" ${c.id === a.credentialId ? 'selected' : ''}>${esc(c.provider)} · ${esc(c.label)} ${esc(c.hint)}</option>`).join('');
  $('pane').innerHTML = `
    <div class="field"><label>nome</label><input type="text" id="fName" value="${esc(a.name)}"></div>
    <div class="field"><label>ruolo — cosa fa nel gruppo</label>
      <textarea id="fRole" style="min-height:52px">${esc(a.role)}</textarea></div>
    <div class="field"><label>capacita' — separate da virgola</label>
      <input type="text" id="fCaps" value="${esc((a.capabilities || []).join(', '))}"></div>
    <div class="field"><label>istruzioni permanenti</label>
      <textarea id="fInstr" style="min-height:90px">${esc(a.instructions)}</textarea></div>
    <div class="field"><label>tipo</label><input type="text" value="${esc(a.kind)}" disabled></div>
    ${a.kind === 'api' ? `
      <div class="field"><label>provider</label><input type="text" value="${esc(a.provider)}" disabled></div>
      <div class="field"><label>modello</label><input type="text" id="fModel" value="${esc(a.model)}"></div>
      <div class="field"><label>chiave</label><select id="fCred"><option value="">nessuna</option>${creds}</select></div>
      <div class="field"><label>endpoint (vuoto = predefinito)</label><input type="text" id="fBase" value="${esc(a.baseUrl)}"></div>` : ''}
    <div class="field"><label>riserva — chi risponde se questo servizio non risponde</label>
      <select id="fRiserva"><option value="">nessuna</option>${(state.agents || [])
        .filter(x => x.id !== a.id && x.enabled !== false)
        .map(x => `<option value="${esc(x.name)}" ${((a.params || {}).riserva === x.name) ? 'selected' : ''}>${esc(x.name)}</option>`).join('')}</select></div>
    <div class="field"><label>parametri (JSON)</label>
      <textarea id="fParams" style="min-height:70px;font-family:ui-monospace,Consolas,monospace">${esc(JSON.stringify(a.params || {}, null, 1))}</textarea></div>
    <div class="chips" style="margin-bottom:10px">
      <span class="chip">messaggi <b>${num(a.messages)}</b></span>
      <span class="chip">token <b>${num(a.tokensIn + a.tokensOut)}</b></span>
      ${a.costUsd ? `<span class="chip">costo <b>$${a.costUsd.toFixed(3)}</b></span>` : ''}
    </div>
    ${a.ready ? '' : `<div class="warn" style="margin-bottom:10px">${esc(a.why)}</div>`}
    <div class="row"><button class="primary" id="saveAgent">salva</button>
      <button id="toggleAgent">${a.enabled ? 'disattiva' : 'attiva'}</button>
      <span class="spacer"></span>
      <button class="danger" id="delAgent">elimina</button></div>
    <h2 style="margin:16px 0 8px">Strumenti</h2>
    <div class="field"><label>connettori dati a questo agente</label>
      <div id="agentConnectors" style="font-size:12px">${(state.servers || []).length
        ? (state.servers || []).map(sv => `<label style="display:block;margin-top:4px">
            <input type="checkbox" data-conn="${esc(sv.name)}" ${((a.params || {}).connettori || []).includes(sv.name) ? 'checked' : ''}>
            ${esc(sv.name)} <span class="chip">${sv.tools.length} strumenti</span></label>`).join('')
        : 'Nessun connettore configurato: premi «connettori» in basso a sinistra.'}</div></div>
    <div class="row"><button id="saveConnectors">salva gli strumenti</button></div>

    <h2 style="margin:16px 0 8px">Comandi</h2>
    <div class="field"><label><input type="checkbox" id="fShell" ${(a.params || {}).shell ? 'checked' : ''}> puo' eseguire comandi</label>
      <div style="font-size:11px;color:#64748b;margin-top:4px">Esegue solo dentro la cartella qui sotto e solo i comandi elencati. Senza entrambi non esegue niente.</div></div>
    <div class="field"><label>cartella di lavoro</label>
      <input type="text" id="fShellCwd" value="${esc((a.params || {}).shellCwd || '')}" placeholder="C:\\Users\\...\\progetto"></div>
    <div class="field"><label>comandi consentiti (virgole)</label>
      <input type="text" id="fShellAllow" value="${esc(((a.params || {}).shellAllow || []).join(', '))}" placeholder="git, python -m pytest, dir"></div>
    <div class="row"><button id="saveShell">salva i comandi</button></div>

    <h2 style="margin:16px 0 8px">Memoria</h2>
    <div id="memBox" class="void" style="padding:8px 2px">la sto leggendo...</div>
    <div class="field" style="margin-top:8px">
      <input type="text" id="memNew" placeholder="Un appunto che deve sopravvivere alla conversazione">
    </div>
    <div class="row"><button id="memAdd">ricorda</button>
      <button class="ghost" id="memArchive">archivia</button></div>`;

  renderMemory(a);

  $('saveConnectors').onclick = async () => {
    const chosen = [...document.querySelectorAll('[data-conn]')]
      .filter(el => el.checked).map(el => el.dataset.conn);
    const params = Object.assign({}, a.params || {}, {connettori: chosen});
    await api('PATCH', '/api/agents/' + a.id, {params});
  };

  $('saveShell').onclick = async () => {
    const params = Object.assign({}, a.params || {}, {
      shell: $('fShell').checked,
      shellCwd: $('fShellCwd').value.trim(),
      shellAllow: $('fShellAllow').value.split(',').map(s => s.trim()).filter(Boolean),
    });
    await api('PATCH', '/api/agents/' + a.id, {params});
  };

  $('saveAgent').onclick = async () => {
    let params = {};
    try { params = JSON.parse($('fParams').value || '{}'); }
    catch (e) { alert('parametri non validi: ' + e.message); return; }
    // La riserva ha un campo suo, ma resta un parametro: il menu vince su
    // quello che c'e' scritto nel JSON, perche' e' quello che hai guardato.
    if ($('fRiserva')) {
      const scelta = $('fRiserva').value;
      if (scelta) params.riserva = scelta; else delete params.riserva;
    }
    await api('PATCH', '/api/agents/' + a.id, {
      name: $('fName').value.trim(),
      role: $('fRole').value.trim(),
      capabilities: $('fCaps').value.split(',').map(s => s.trim()).filter(Boolean),
      instructions: $('fInstr').value,
      model: $('fModel') ? $('fModel').value.trim() : a.model,
      credentialId: $('fCred') ? $('fCred').value : a.credentialId,
      baseUrl: $('fBase') ? $('fBase').value.trim() : a.baseUrl,
      params,
    });
  };
  $('toggleAgent').onclick = () => api('PATCH', '/api/agents/' + a.id, {enabled: !a.enabled});
  $('delAgent').onclick = async () => {
    if (!confirm('Elimino ' + a.name + ' e la sua conversazione?')) return;
    await api('DELETE', '/api/agents/' + a.id);
    selected = null; localStorage.removeItem('hub.sel'); renderAll(true);
  };
}

function renderRoomPane(r) {
  $('paneTitle').textContent = 'scheda stanza';
  $('paneState').textContent = r.mode;
  $('pane').innerHTML = `
    <div class="field"><label>nome</label><input type="text" id="rName" value="${esc(r.name)}"></div>
    <div class="field"><label>argomento — lo leggono tutti i membri</label>
      <textarea id="rTopic" style="min-height:60px">${esc(r.topic)}</textarea></div>
    <div class="field"><label>modalita'</label>
      <select id="rMode">
        <option value="manual" ${r.mode === 'manual' ? 'selected' : ''}>manuale — parlano quando lo dico io</option>
        <option value="round" ${r.mode === 'round' ? 'selected' : ''}>a turno — uno dopo l'altro</option>
      </select></div>
    <div class="field"><label>membri</label>
      ${state.agents.map(a => `<label style="display:flex;gap:7px;align-items:center;margin-bottom:5px;font-size:12px">
        <input type="checkbox" class="rm" value="${a.id}" ${r.members.includes(a.id) ? 'checked' : ''}>
        ${esc(a.name)} <span style="color:#64748b">${esc(a.role || a.model || a.kind)}</span></label>`).join('')
        || '<div class="void" style="padding:4px">nessun agente da mettere dentro</div>'}</div>
    <div class="row"><button class="primary" id="saveRoom">salva</button>
      <span class="spacer"></span>
      <button class="danger" id="delRoom">elimina</button></div>`;
  $('saveRoom').onclick = () => api('PATCH', '/api/rooms/' + r.id, {
    name: $('rName').value.trim(), topic: $('rTopic').value.trim(),
    mode: $('rMode').value,
    members: [...document.querySelectorAll('.rm:checked')].map(c => c.value),
  });
  $('delRoom').onclick = async () => {
    if (!confirm('Elimino la stanza ' + r.name + '?')) return;
    await api('DELETE', '/api/rooms/' + r.id);
    selected = null; localStorage.removeItem('hub.sel'); renderAll(true);
  };
}

// -------------------------------------------------------------- memoria

async function renderMemory(a) {
  const box = $('memBox');
  if (!box) return;
  const data = await api('GET', '/api/memories?agent=' + a.id);
  const rows = (data && data.memories) || [];
  box.className = rows.length ? '' : 'void';
  box.innerHTML = rows.length
    ? rows.map(m => `<div class="row" style="align-items:flex-start;margin-bottom:6px">
        <span class="chip">${m.kind === 'appunto' ? 'appunto' : 'archivio'}</span>
        <span style="flex:1;font-size:12px">${esc(m.text)}</span>
        <button class="ghost" data-forget="${esc(m.text)}">×</button></div>`).join('')
    : 'Non ricorda ancora nulla. Puo\' scriverselo da solo durante il lavoro, oppure lo scrivi tu qui sotto.';
  for (const btn of box.querySelectorAll('[data-forget]')) {
    btn.onclick = async () => {
      await api('POST', '/api/memories/forget', {agent: a.id, text: btn.dataset.forget});
      renderMemory(a);
    };
  }
  const add = async (kind) => {
    const text = $('memNew').value.trim();
    if (!text) return;
    await api('POST', '/api/memories', {agent: a.id, text, kind});
    $('memNew').value = '';
    renderMemory(a);
  };
  if ($('memAdd')) $('memAdd').onclick = () => add('appunto');
  if ($('memArchive')) $('memArchive').onclick = () => add('archivio');
}

// ---------------------------------------------------------------- costi

function money(v) { return '$' + (v || 0).toFixed(v && v < 0.01 ? 5 : 3); }

async function modelsPanel() {
  openModal('<h3>Modelli</h3><div class="void">sto facendo l\'elenco...</div>');
  const data = await api('GET', '/api/models/table');
  const providers = data.providers || [];
  const keys = new Set((state.credentials || []).map(c => c.provider));
  const body = providers.map(p => {
    const hasKey = keys.has(p.id);
    const models = (p.models || []).map(m => {
      const price = m.in != null ? `in $${m.in} · out $${m.out} per milione` : 'prezzo non in listino';
      return `<div class="mRow"><span class="mName">${esc(m.id)}</span><span class="mPrice">${price}</span></div>`;
    }).join('');
    return `<div class="mProv">
      <div class="mHead"><b>${esc(p.label)}</b>
        ${p.needsKey ? `<span class="chip ${hasKey ? '' : 'warn'}" style="font-size:10px">${hasKey ? 'chiave presente' : 'serve una chiave'}</span>` : '<span class="chip" style="font-size:10px">senza chiave</span>'}</div>
      ${models || '<div style="font-size:11px;color:#64748b">nessun modello predefinito: scrivilo a mano nel modulo</div>'}
    </div>`;
  }).join('');
  openModal(`<h3>Modelli</h3>
    <div style="font-size:11px;color:#64748b;margin-bottom:10px">I modelli proposti per ogni servizio, con il prezzo se e' nel listino del ${esc(data.asOf || '?')}. Quelli senza prezzo si usano lo stesso: si contano i token, non i soldi.</div>
    ${body || '<div class="void">Nessun servizio.</div>'}
    <div class="row" style="margin-top:12px"><span class="spacer"></span><button class="ghost" onclick="closeModal()">chiudi</button></div>`);
}

// --------------------------------------------------------- organizzazione (RyzhukOS)
// Uffici, modelli AI e Governor: le tendine arrivano da /api/options (options.dashboard).

let __modelliAi = [];

function __modelliAiRighe(lista) {
  if (!lista.length) return '<div class="void">Nessun modello.</div>';
  return lista.map(m => `<div class="mRow">
    <span class="mName">${esc(m.modelId)}</span>
    <span style="color:var(--muted);font-size:10px">${esc(m.provider)}</span>
    <span class="chip" style="font-size:10px">${esc(m.costTier)}</span>
    ${m.free ? '<span class="chip" style="font-size:10px">free</span>' : ''}
    ${m.zdr ? '<span class="chip" style="font-size:10px">zdr</span>' : ''}
    <span style="color:var(--muted-2);font-size:10px;flex:1;text-align:right;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${(m.capabilities || []).map(esc).join(', ')}</span>
  </div>`).join('');
}

function modelliAiFiltra() {
  const prov = ($('fProv') ? $('fProv').value : '');
  const alias = ($('fAlias') ? $('fAlias').value : '');
  const life = ($('fLife') ? $('fLife').value : '');
  const lista = __modelliAi.filter(m =>
    (!prov || m.provider === prov) &&
    (!alias || (m.capabilities || []).includes(alias)) &&
    (!life || m.lifecycle === life));
  if ($('mElenco')) $('mElenco').innerHTML = __modelliAiRighe(lista);
}

async function modelliAiSync() {
  const btn = $('btnSync');
  if (btn) { btn.disabled = true; btn.textContent = '↻ aggiorno…'; }
  const res = await api('POST', '/api/openrouter/sync');
  if (res.reason) alert(res.reason);
  if (res.models && res.models.length) {
    const noti = new Map(__modelliAi.map(m => [m.modelId, m]));
    for (const m of res.models) noti.set(m.modelId, m);
    __modelliAi = [...noti.values()].sort((a, b) => a.modelId.localeCompare(b.modelId));
  }
  modelliAiFiltra();
  if (btn) { btn.disabled = false; btn.textContent = '↻ aggiorna (OpenRouter)'; }
}

async function modelliAiPanel() {
  openModal('<h3>Modelli AI</h3><div class="void">caricamento…</div>');
  const data = await api('GET', '/api/models/roster');
  __modelliAi = data.models || [];
  const dash = options.dashboard || {};
  const providers = [...new Set(__modelliAi.map(m => m.provider))].sort();
  const aliases = dash.modelAliases || [];
  const lifecycles = dash.modelLifecycles || [];
  const sel = (id, lista, label) => `<select id="${id}">${['', ...lista].map(x => `<option value="${esc(x)}">${x ? esc(x) : label}</option>`).join('')}</select>`;
  openModal(`<h3>Modelli AI</h3>
    <div style="font-size:11px;color:var(--muted);margin-bottom:10px">Il catalogo dei modelli con capacita', fascia di costo e privacy (ZDR). Con la chiave OpenRouter, «aggiorna» carica tutti i modelli disponibili.</div>
    <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px">
      ${sel('fProv', providers, 'tutti i provider')}
      ${sel('fAlias', aliases, 'tutte le capacita')}
      ${sel('fLife', lifecycles, 'tutti gli stati')}
      <button class="ghost" id="btnSync" onclick="modelliAiSync()">↻ aggiorna (OpenRouter)</button>
    </div>
    <div id="mElenco">${__modelliAiRighe(__modelliAi)}</div>
    <div class="row" style="margin-top:12px"><span class="spacer"></span><button class="ghost" onclick="closeModal()">chiudi</button></div>`);
  ['fProv', 'fAlias', 'fLife'].forEach(id => { const e = $(id); if (e) e.onchange = modelliAiFiltra; });
}


async function ufficiPanel() {
  openModal('<h3>Uffici</h3><div class="void">caricamento…</div>');
  const data = await api('GET', '/api/offices/staffing');
  const offices = data.offices || [];
  const staffed = data.staffed || {};
  ufficiMostra(offices, staffed);
}

let __modelliUffici = null;

function ufficiModelliRiga() {
  const roster = (options.dashboard || {}).modelRoster || [];
  const vistas = new Set();
  const out = [];
  for (const m of [...roster, ...(__modelliUffici || [])]) {
    const key = m.provider + '/' + m.modelId;
    if (vistas.has(key)) continue;
    vistas.add(key);
    out.push(m);
  }
  return out;
}

function ufficiMostra(offices, staffed) {
  const modelli = ufficiModelliRiga();
  const opzioni = (scelto) => modelli.map(m => {
    const v = m.provider + '|' + m.modelId;
    const label = m.provider + ' · ' + m.modelId + (m.free ? ' (gratis)' : '') + (m.zdr ? ' · zdr' : '');
    return `<option value="${esc(v)}"${v === scelto ? ' selected' : ''}>${esc(label)}</option>`;
  }).join('');
  const cards = offices.map(o => {
    const coperti = staffed[o.office] || 0;
    const righe = o.roles.map(r => {
      const scelto = r.provider && r.model ? r.provider + '|' + r.model : '';
      const badge = r.agentId
        ? '<span class="chip" style="font-size:10px;color:var(--ok)">attivo</span>'
        : '<span class="chip" style="font-size:10px;color:var(--muted)">da assegnare</span>';
      return `<div style="display:flex;align-items:center;gap:8px;margin-bottom:6px">
        <span style="flex:0 0 180px;font-size:12px">${esc(r.role)}</span>
        <select data-uo-office="${esc(o.office)}" data-uo-role="${esc(r.role)}" style="flex:1">${opzioni(scelto)}</select>
        ${badge}
        <button class="ghost" onclick="ufficiAssegna(this)">salva</button>
      </div>`;
    }).join('');
    return `<div style="border:1px solid var(--line);border-radius:14px;padding:14px;margin-bottom:12px;background:var(--card)">
      <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:6px">
        <b style="font-size:15px">${esc(o.name)}</b>
        <span class="chip">${coperti}/${o.roles.length} ruoli coperti</span>
      </div>
      <div style="font-size:11px;color:var(--muted);margin-bottom:10px">lead: ${esc(o.lead)} · reviewer indipendente: ${esc(o.reviewer)}</div>
      ${righe}
    </div>`;
  }).join('');
  openModal(`<h3>Uffici</h3>
    <div style="font-size:11px;color:var(--muted);margin-bottom:10px">Ogni ufficio &egrave; composto da pi&ugrave; modelli AI, uno per ruolo. Scegli il modello di ogni ruolo e premi «salva»: diventa un agente operativo (con la sua chiave). Use «aggiorna» per caricare tutti i modelli OpenRouter.</div>
    <div class="row" style="margin-bottom:12px"><button class="ghost" onclick="ufficiSyncModelli()">↻ aggiorna modelli (OpenRouter)</button><button class="primary" onclick="creaUfficioPanel()">＋ nuovo ufficio</button></div>
    ${cards || '<div class="void">Nessun ufficio.</div>'}
    <div class="row" style="margin-top:12px"><span class="spacer"></span><button class="ghost" onclick="closeModal()">chiudi</button></div>`);
}

async function ufficiAssegna(btn) {
  const sel = btn.parentElement.querySelector('select');
  if (!sel) return;
  const office = sel.dataset.uoOffice;
  const role = sel.dataset.uoRole;
  const parti = (sel.value || '').split('|');
  if (parti.length !== 2 || !parti[0] || !parti[1]) return;
  const res = await api('POST', '/api/offices/staff', { office, role, provider: parti[0], model: parti[1] });
  if (res.error) return;
  alert((res.updated ? 'Modello aggiornato per ' : 'Ruolo coperto da ') + parti[0] + '/' + parti[1] + ' — ' + role);
  ufficiPanel();
}

async function ufficiSyncModelli() {
  const res = await api('POST', '/api/openrouter/sync');
  if (res.reason) alert(res.reason);
  if (res.models && res.models.length) __modelliUffici = res.models;
  ufficiPanel();
}

async function governorPanel() {
  openModal('<h3>Governor</h3><div class="void">caricamento…</div>');
  const dash = options.dashboard || {};
  const modes = dash.governorModes || [];
  const autonomies = dash.autonomyClasses || [];
  const data = await api('GET', '/api/contracts/improvement-proposal');
  const props = data.contracts || [];
  openModal(`<h3>Governor</h3>
    <div style="font-size:11px;color:var(--muted);margin-bottom:10px">Il supervisore trasversale: osserva, propone e promuove solo miglioramenti dimostrati. Non e' un quinto ufficio.</div>
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:14px">
      <div class="field"><label>Modalita' operative</label>
        <div style="display:flex;flex-wrap:wrap;gap:6px">${modes.map(m => `<span class="chip">${esc(m)}</span>`).join('')}</div></div>
      <div class="field"><label>Classi di autonomia (G0–G4)</label>
        <div style="display:flex;flex-wrap:wrap;gap:6px">${autonomies.map(a => `<span class="chip">${esc(a)}</span>`).join('')}</div></div>
    </div>
    <div style="font-size:11px;color:var(--muted);margin:14px 0 6px">Proposte di miglioramento (${props.length})</div>
    ${props.map(p => `<div class="mRow"><span class="mName">${esc(p.objective || p.id)}</span><span style="color:var(--muted);font-size:10px">${esc(p.autonomyClass || '')}</span><span class="chip" style="font-size:10px">${esc(p.status || '')}</span></div>`).join('') || '<div class="void">Nessuna proposta.</div>'}
    <div style="font-size:11px;color:var(--muted);margin:14px 0 6px">Diagnosi di degrado</div>
    <div style="display:flex;gap:8px;flex-wrap:wrap">
      <input id="dgMetrica" placeholder="metrica (es. p95)" style="width:130px">
      <select id="dgOp"><option>lt</option><option>gt</option><option>lte</option><option>gte</option><option>eq</option></select>
      <input id="dgSoglia" placeholder="soglia (es. 2.0)" style="width:90px">
      <input id="dgValore" placeholder="valore osservato" style="width:110px">
      <button class="ghost" onclick="governorDiagnosi()">verifica</button>
    </div>
    <div id="dgOut" style="margin-top:8px"></div>
    <div class="row" style="margin-top:12px"><span class="spacer"></span><button class="ghost" onclick="closeModal()">chiudi</button></div>`);
}

async function governorDiagnosi() {
  const metric = ($('dgMetrica') ? $('dgMetrica').value : '').trim();
  const op = ($('dgOp') ? $('dgOp').value : 'lt');
  const soglia = parseFloat($('dgSoglia') ? $('dgSoglia').value : '');
  const valore = parseFloat($('dgValore') ? $('dgValore').value : '');
  const out = $('dgOut');
  if (!metric || isNaN(soglia) || isNaN(valore)) { if (out) out.innerHTML = '<div style="font-size:11px;color:var(--ko)">Compila metrica, soglia e valore numerici.</div>'; return; }
  const res = await api('POST', '/api/governor/diagnose', { measured: { [metric]: valore }, thresholds: { [metric]: [op, soglia] } });
  if (out && res.diagnoses) {
    if (res.diagnoses.length) out.innerHTML = res.diagnoses.map(d => `<div style="font-size:11px;color:var(--ko)">⚠ ${esc(d.detail)}</div>`).join('');
    else out.innerHTML = '<div style="font-size:11px;color:var(--ok)">✓ nessun degrado: la metrica rispetta la soglia.</div>';
  }
}

// ------------------------------------------------------- wizard "Nuovo ufficio"

let __uoDraft = null;

async function creaUfficioPanel() {
  openModal('<h3>Nuovo ufficio</h3><div class="void">caricamento…</div>');
  const data = await api('GET', '/api/agents');
  const agents = (data.agents || []).filter(a => a.kind === 'api');
  const dash = options.dashboard || {};
  const officeOpts = ['', ...(dash.offices || []).map(o => o.name)].map(n => `<option value="${esc(n)}">${n ? esc(n) : '— parti da zero —'}</option>`).join('');
  const agentOpts = agents.map(a => `<option value="${esc(a.id)}">${esc(a.name)} — ${esc(a.provider || '')}/${esc(a.model || '')}</option>`).join('');
  openModal(`<h3>Nuovo ufficio</h3>
    <div style="font-size:11px;color:var(--muted);margin-bottom:10px">Progetta un ufficio: parti da un modello esistente, oppure chiedi all'AI di impostare missione, ruoli, prompt e criteri partendo da una descrizione.</div>
    <div class="field"><label>modello di partenza</label><select id="uoTpl">${officeOpts}</select></div>
    <div class="field"><label>nome dell'ufficio</label><input id="uoName" placeholder="es. Ufficio Legale"></div>
    <div style="border-top:1px solid var(--line);margin:12px 0;padding-top:12px">
      <div style="font-size:12px;font-weight:700;color:var(--ink-2);margin-bottom:8px">Genera con l'AI</div>
      <div class="field"><label>modello AI (agente con chiave)</label><select id="uoAgent">${agentOpts || '<option value="">nessun agente API: creane uno in Squadra → Agenti</option>'}</select></div>
      <div class="field"><label>descrizione per l'AI</label><textarea id="uoBrief" rows="2" placeholder="es. un ufficio legale che verifica contratti, privacy e conformita"></textarea></div>
      <button class="primary" id="uoGen" onclick="creaUfficioGenera()">✨ genera proposta</button>
    </div>
    <div id="uoOut" style="margin-top:12px"></div>
    <div class="row" style="margin-top:12px"><span class="spacer"></span><button class="ghost" onclick="closeModal()">chiudi</button></div>`);
  const nome = $('uoName');
  if (nome) nome.oninput = () => { if (__uoDraft && $('uo_name')) $('uo_name').value = nome.value; };
}

async function creaUfficioGenera() {
  const brief = ($('uoBrief') ? $('uoBrief').value : '').trim();
  const agentId = ($('uoAgent') ? $('uoAgent').value : '');
  if (!brief) { alert("Descrivi brevemente l'ufficio per l'AI."); return; }
  if (!agentId) { alert('Scegli un modello (agente) per la generazione.'); return; }
  const tplName = ($('uoTpl') ? $('uoTpl').value : '');
  const dash = options.dashboard || {};
  const tpl = (dash.offices || []).find(o => o.name === tplName) || undefined;
  const btn = $('uoGen');
  if (btn) { btn.disabled = true; btn.textContent = 'genero…'; }
  const res = await api('POST', '/api/offices/generate', { brief, agentId, template: tpl });
  if (btn) { btn.disabled = false; btn.textContent = '✨ genera proposta'; }
  if (res.error) return;
  __uoDraft = res.draft || null;
  const nome = $('uoName');
  if (nome && __uoDraft && __uoDraft.name) nome.value = __uoDraft.name;
  creaUfficioMostra();
}

function creaUfficioMostra() {
  const out = $('uoOut');
  if (!out || !__uoDraft) return;
  const d = __uoDraft;
  const campo = (label, key) => `<div class="field"><label>${label}</label><input id="uo_${key}" value="${esc(d[key] || '')}"></div>`;
  const area = (label, key, righe) => `<div class="field"><label>${label}</label><textarea id="uo_${key}" rows="${righe}">${esc(Array.isArray(d[key]) ? d[key].join(', ') : (d[key] || ''))}</textarea></div>`;
  out.innerHTML = `<div style="font-size:11px;color:var(--ok);margin-bottom:8px">Proposta generata. Modifica i campi, poi copia o scarica il JSON.</div>
    ${campo('nome', 'name')}
    ${campo('missione', 'mission')}
    ${campo('lead', 'lead')}
    ${campo('reviewer', 'reviewer')}
    ${area('ruoli (separati da virgola)', 'roles', 2)}
    ${area('strumenti', 'tools', 2)}
    ${area('prompt di sistema', 'prompt', 3)}
    ${area('input', 'inputs', 2)}
    ${area('output', 'outputs', 2)}
    ${area('criteri di accettazione', 'acceptanceCriteria', 2)}
    ${area('evidenze', 'evidence', 2)}
    <div class="row" style="margin-top:10px"><button class="ghost" onclick="creaUfficioCopia()">copia JSON</button><button class="ghost" onclick="creaUfficioScarica()">scarica JSON</button></div>`;
}

function creaUfficioRaccogli() {
  const campi = ['name', 'mission', 'lead', 'reviewer', 'prompt'];
  const liste = ['roles', 'tools', 'inputs', 'outputs', 'acceptanceCriteria', 'evidence'];
  const out = {};
  for (const k of campi) out[k] = ($('uo_' + k) ? $('uo_' + k).value : '').trim();
  for (const k of liste) {
    const v = ($('uo_' + k) ? $('uo_' + k).value : '').trim();
    out[k] = v ? v.split(',').map(s => s.trim()).filter(Boolean) : [];
  }
  return out;
}

function creaUfficioJson() { return JSON.stringify(creaUfficioRaccogli(), null, 2); }

function creaUfficioCopia() {
  navigator.clipboard.writeText(creaUfficioJson()).then(() => alert('JSON copiato negli appunti')).catch(() => alert('Copia non riuscita'));
}

function creaUfficioScarica() {
  const blob = new Blob([creaUfficioJson()], { type: 'application/json' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'ufficio.json';
  a.click();
  URL.revokeObjectURL(a.href);
}

// --------------------------------------------- controllo e conoscenza (RyzhukOS)

async function centroPanel() {
  openModal('<h3>Control Center</h3><div class="void">caricamento…</div>');
  const data = await api('GET', '/api/control-center');
  const h = data.health || {};
  const arts = data.artifacts || [];
  const audit = data.audit || [];
  openModal(`<h3>Control Center</h3>
    <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px">
      <span class="chip">salute <b>${h.index ?? '—'}</b></span>
      <span class="chip">missioni <b>${h.missions ?? 0}</b></span>
      <span class="chip">aperti <b>${h.openWorkOrders ?? 0}</b></span>
      <span class="chip">bloccati <b>${h.blocked ?? 0}</b></span>
      <span class="chip">falliti <b>${h.failures ?? 0}</b></span>
      <span class="chip">costo <b>$${data.totalCostUsd || '0'}</b></span>
    </div>
    <div style="font-size:11px;color:var(--muted);margin-bottom:6px">Artefatti — modello, provider, costo, stato</div>
    ${arts.map(a => `<div class="mRow"><span class="mName">${esc(a.id)}</span><span style="color:var(--muted);font-size:10px">${esc(a.modelId || '')}</span><span style="color:var(--muted);font-size:10px">${esc(a.modelProvider || '')}</span><span style="color:var(--gold);font-size:10px">$${esc(a.costUsd || '0')}</span><span class="chip" style="font-size:10px">${esc(a.approvalState || '')}</span></div>`).join('') || '<div class="void">Nessun artefatto.</div>'}
    <div style="font-size:11px;color:var(--muted);margin:10px 0 6px">Audit — ultimi eventi di dominio</div>
    ${audit.slice(-15).map(e => `<div style="font-size:11px;color:var(--ink-2);display:flex;gap:8px"><span style="color:var(--muted)">${esc((e.time || '').slice(11, 19))}</span><span>${esc(e.type || '')}</span></div>`).join('') || '<div class="void">Nessun evento.</div>'}
    <div class="row" style="margin-top:12px"><span class="spacer"></span><button class="ghost" onclick="closeModal()">chiudi</button></div>`);
}

async function workflowDurevolePanel() {
  openModal('<h3>Workflow durevole</h3><div class="void">caricamento…</div>');
  const data = await api('GET', '/api/contracts/work-order');
  const orders = data.contracts || [];
  const stati = (options.dashboard || {}).workOrderStatuses || [];
  openModal(`<h3>Workflow durevole</h3>
    <div style="font-size:11px;color:var(--muted);margin-bottom:10px">Gli ordini di lavoro con la loro macchina a stati. Seleziona un ordine per vederne i checkpoint e le transizioni.</div>
    <div style="display:flex;gap:8px;margin-bottom:12px">
      <select id="woSel">${orders.map(o => `<option value="${esc(o.id)}">${esc(o.id)} — ${esc(o.objective || '').slice(0, 40)}</option>`).join('')}</select>
      <button class="ghost" onclick="workflowDurevoleDettaglio()">dettaglio</button>
    </div>
    ${orders.map(o => `<div class="mRow"><span class="mName">${esc(o.id)}</span><span style="color:var(--muted);font-size:10px">${esc(o.owningOffice || '')}</span><span class="chip" style="font-size:10px">${esc(o.status || '')}</span><span style="color:var(--muted);font-size:10px">rev ${esc(String(o.revision ?? 0))}</span></div>`).join('') || '<div class="void">Nessun ordine di lavoro.</div>'}
    <div id="woDettaglio" style="margin-top:12px"></div>
    <div class="row" style="margin-top:12px"><span class="spacer"></span><button class="ghost" onclick="closeModal()">chiudi</button></div>`);
}

async function workflowDurevoleDettaglio() {
  const id = ($('woSel') ? $('woSel').value : '');
  const box = $('woDettaglio');
  if (!id || !box) return;
  const data = await api('GET', '/api/workflow/state?workOrderId=' + encodeURIComponent(id));
  const cp = data.checkpoints || [];
  const tr = data.transitions || [];
  box.innerHTML = `<div style="font-size:11px;color:var(--muted);margin-bottom:6px">${esc(id)} — checkpoint e transizioni</div>
    <div style="font-size:11px;color:var(--ink-2)"><b>checkpoint (${cp.length})</b> ${cp.map(c => `${c.status}@${c.position}`).join(' → ') || 'nessuno'}</div>
    <div style="font-size:11px;color:var(--ink-2);margin-top:6px"><b>transizioni (${tr.length})</b></div>
    ${tr.map(t => `<div style="font-size:11px;color:var(--muted)">${esc(t.actor || '')} → ${esc(t.targetStatus || '')}${t.reason ? ' — ' + esc(t.reason) : ''}</div>`).join('') || '<div style="font-size:11px;color:var(--muted)">nessuna transizione</div>'}`;
}

async function grafoPanel() {
  openModal('<h3>Knowledge Graph</h3><div class="void">caricamento…</div>');
  const data = await api('GET', '/api/knowledge-graph');
  const nodes = data.nodes || [];
  const edges = data.edges || [];
  openModal(`<h3>Knowledge Graph</h3>
    <div style="font-size:11px;color:var(--muted);margin-bottom:10px">Il gemello digitale: componenti, modelli, tool, policy, proposte ed esperimenti, con provenienza e trust level.</div>
    <div style="font-size:11px;color:var(--muted);margin-bottom:6px">Nodi (${nodes.length})</div>
    ${nodes.map(n => `<div class="mRow"><span class="mName">${esc(n.label || n.id)}</span><span style="color:var(--muted);font-size:10px">${esc(n.kind || '')}</span><span class="chip" style="font-size:10px">${esc(n.trustLevel || '')}</span></div>`).join('') || '<div class="void">Nessun nodo.</div>'}
    <div style="font-size:11px;color:var(--muted);margin:10px 0 6px">Archi (${edges.length})</div>
    ${edges.map(e => `<div style="font-size:11px;color:var(--ink-2)">${esc(e.source)} → <b>${esc(e.relation || '')}</b> → ${esc(e.target)}</div>`).join('') || '<div class="void">Nessun arco.</div>'}
    <div class="row" style="margin-top:12px"><span class="spacer"></span><button class="ghost" onclick="closeModal()">chiudi</button></div>`);
}



async function observabilityPanel() {
  openModal('<h3>Osservabilita\'</h3><div class="void">sto leggendo il tracciato...</div>');
  const data = await api('GET', '/api/observability?limit=120');
  const s = data.summary || {};
  const rows = (data.messages || []).map(m => {
    const err = m.role === 'error';
    return `<div class="obsRow${err ? ' err' : ''}">
      <div class="row">
        <b>${esc(m.agentName || m.author)}</b>
        ${err ? '<span class="chip warn" style="font-size:10px">errore</span>' : ''}
        <span class="spacer"></span>
        <span class="obsWhen">${new Date((m.createdAt || 0) * 1000).toLocaleString('it-IT')}</span>
      </div>
      <div class="obsMeta"><span>${num(m.tokensIn)} in</span>·<span>${num(m.tokensOut)} out</span>${m.cacheRead ? `·<span>${num(m.cacheRead)} da cache</span>` : ''}·<span>${m.ms ? m.ms + ' ms' : '—'}</span><span class="spacer"></span><span>${m.costUsd != null ? '$' + m.costUsd.toFixed(5) : 'non in listino'}</span></div>
      <div class="obsText">${esc((m.text || '').slice(0, 160))}${(m.text || '').length > 160 ? '…' : ''}</div>
    </div>`;
  }).join('');
  openModal(`<h3>Osservabilita'</h3>
    <div class="chips" style="margin-bottom:10px">
      <span class="chip">risposte <b>${num(s.count)}</b></span>
      <span class="chip">token in uscita <b>${num(s.tokensOut)}</b></span>
      <span class="chip">costo <b>${s.costUsd ? '$' + s.costUsd.toFixed(4) : '—'}</b></span>
      <span class="chip">tempo medio <b>${num(s.avgMs)} ms</b></span>
    </div>
    <div class="obsWrap">${rows || '<div class="void">Ancora nessuna risposta: il tracciato si riempie al primo scambio.</div>'}</div>
    <div class="row" style="margin-top:12px"><span class="spacer"></span><button class="ghost" onclick="closeModal()">chiudi</button></div>`);
}

async function promptPanel() {
  const data = await api('GET', '/api/prompts');
  const prompts = data.prompts || [];
  const rows = prompts.map(p => `
    <div class="promptRow">
      <div class="row"><b>${esc(p.title)}</b><span class="spacer"></span>
        <button class="ghost" data-use="${p.id}">usa</button>
        <button class="ghost" data-ver="${p.id}">versioni</button>
        <button class="ghost" data-play="${p.id}">playground</button>
        <button class="danger" data-del="${p.id}">togli</button></div>
      <div class="promptText">${esc((p.text || '').slice(0, 140))}</div>
    </div>`).join('');
  openModal(`<h3>Prompt riusabili</h3>
    <div style="font-size:11px;color:#64748b;margin-bottom:10px">Salva una frase che usi spesso, richiamala con un clic, tieni le versioni e provala nel playground.</div>
    ${rows || '<div class="void">Nessun prompt salvato.</div>'}
    <div style="margin-top:14px;border-top:1px solid var(--line);padding-top:12px">
      <div class="field"><label>titolo</label><input type="text" id="pTitle" placeholder="es. revisione del codice"></div>
      <div class="field"><label>testo</label><textarea id="pText" placeholder="Il testo del prompt"></textarea></div>
      <div class="row"><button class="primary" id="pSave">salva</button>
        <button class="ghost" id="pSaveMsg">usa il messaggio attuale</button>
        <span class="spacer"></span><button class="ghost" onclick="closeModal()">chiudi</button></div>
    </div>`);

  $('pSave').onclick = async () => {
    const made = await api('POST', '/api/prompts', {title: $('pTitle').value.trim(), text: $('pText').value});
    if (made.prompt) promptPanel();
  };
  $('pSaveMsg').onclick = () => {
    $('pText').value = $('msg').value;
    if (!$('pTitle').value) $('pTitle').value = ($('msg').value || '').split('\n')[0].slice(0, 60);
    $('pTitle').focus();
  };
  for (const b of $('sheet').querySelectorAll('[data-use]')) {
    b.onclick = () => {
      const p = prompts.find(x => x.id === b.dataset.use);
      if (!p) return;
      $('msg').value = $('msg').value ? $('msg').value + '\n\n' + p.text : p.text;
      closeModal();
      $('msg').focus();
    };
  }
  for (const b of $('sheet').querySelectorAll('[data-del]')) {
    b.onclick = async () => { await api('DELETE', '/api/prompts/' + b.dataset.del); promptPanel(); };
  }
  for (const b of $('sheet').querySelectorAll('[data-ver]')) {
    b.onclick = () => promptVersionsPanel(b.dataset.ver);
  }
  for (const b of $('sheet').querySelectorAll('[data-play]')) {
    b.onclick = () => {
      const p = prompts.find(x => x.id === b.dataset.play);
      if (p) playgroundPanel(p);
    };
  }
}

async function promptVersionsPanel(pid) {
  const [data, metrics] = await Promise.all([
    api('GET', '/api/prompts/' + pid + '/versions'),
    api('GET', '/api/prompts/' + pid + '/metrics'),
  ]);
  const versions = data.versions || [];
  const byV = {};
  for (const m of (metrics.metrics || [])) byV[m.version] = m;
  const rows = versions.map(v => {
    const m = byV[v.version];
    return `<div class="knowRow">
      <div class="row"><b>v${v.version}</b>
        ${v.deployed ? '<span class="chip" style="font-size:10px">in uso</span>' : ''}
        <span class="chip" style="font-size:10px">${esc(v.note || '')}</span>
        <span class="spacer"></span>
        ${!v.deployed ? `<button class="ghost" data-dep="${v.version}">metti in uso</button>` : ''}
      </div>
      <div class="promptText">${esc((v.text || '').slice(0, 160))}</div>
      ${m ? `<div style="font-size:11px;color:#64748b;margin-top:4px">${m.runs} prove · ${m.avgMs} ms medi · $${m.costUsd} di costo</div>` : ''}
    </div>`;
  }).join('');
  openModal(`<h3>Versioni del prompt</h3>
    ${rows || '<div class="void">Nessuna versione.</div>'}
    <div style="margin-top:14px;border-top:1px solid var(--line);padding-top:12px">
      <div class="field"><label>nuova versione</label><textarea id="nvText" placeholder="Il nuovo testo del prompt"></textarea></div>
      <div class="field"><label>nota (facoltativa)</label><input type="text" id="nvNote" placeholder="es. piu' severo"></div>
      <div class="row"><button class="primary" id="nvSave">salva e metti in uso</button>
        <span class="spacer"></span><button class="ghost" onclick="promptPanel()">indietro</button></div>
    </div>`);
  $('nvSave').onclick = async () => {
    await api('POST', '/api/prompts/' + pid + '/versions',
      {text: $('nvText').value, note: $('nvNote').value});
    promptVersionsPanel(pid);
  };
  for (const b of $('sheet').querySelectorAll('[data-dep]')) {
    b.onclick = async () => {
      await api('POST', '/api/prompts/' + pid + '/deploy',
        {version: parseInt(b.dataset.dep, 10)});
      promptVersionsPanel(pid);
    };
  }
}

async function playgroundPanel(prompt) {
  const [agents, ver] = await Promise.all([
    api('GET', '/api/agents'),
    api('GET', '/api/prompts/' + prompt.id + '/versions'),
  ]);
  const opts = (agents.agents || []).map(a => `<option value="${a.id}">${esc(a.name)}</option>`).join('');
  const deployed = (ver.versions || []).find(v => v.deployed);
  const version = deployed ? deployed.version : 1;
  openModal(`<h3>Playground</h3>
    <div style="font-size:11px;color:#64748b;margin-bottom:10px">Prova il prompt su un modello, senza creare un agente ne' toccare la chat. La prova finisce nelle metriche della versione.</div>
    <div class="field"><label>modello (agente)</label><select id="pgAgent">${opts}</select></div>
    <div class="field"><label>system (facoltativo)</label><textarea id="pgSystem" placeholder="Istruzioni di sistema"></textarea></div>
    <div class="field"><label>prompt</label><textarea id="pgPrompt">${esc(prompt.text || '')}</textarea></div>
    <div class="row"><button class="primary" id="pgRun">prova</button>
      <span class="spacer"></span><button class="ghost" onclick="promptPanel()">indietro</button>
      <button class="ghost" onclick="closeModal()">chiudi</button></div>
    <div id="pgOut" style="margin-top:10px"></div>`);
  $('pgRun').onclick = async () => {
    $('pgOut').innerHTML = '<div class="void" style="padding:8px">...in corso</div>';
    const out = await api('POST', '/api/playground',
      {agentId: $('pgAgent').value, system: $('pgSystem').value,
       prompt: $('pgPrompt').value, promptId: prompt.id, version: version});
    if (out.error) { $('pgOut').innerHTML = `<div class="void" style="padding:8px">${esc(out.error)}</div>`; return; }
    $('pgOut').innerHTML = `<div class="knowHit">
      <span class="chip" style="font-size:10px">${out.latencyMs} ms</span>
      <span class="chip" style="font-size:10px">${out.tokensOut} token</span>
      <span class="chip" style="font-size:10px">$${out.costUsd}</span>
      <div class="knowText">${esc(out.text || '')}</div></div>`;
  };
}

async function knowledgePanel() {
  const data = await api('GET', '/api/knowledge');
  const docs = data.documents || [];
  const rows = docs.map(d => `
    <div class="knowRow">
      <div class="row"><b>${esc(d.title)}</b>
        <span class="chip" style="font-size:10px">${d.chunks} pezz${d.chunks === 1 ? 'o' : 'i'}</span>
        <span class="spacer"></span>
        <button class="danger" data-kdel="${d.id}">togli</button></div>
    </div>`).join('');
  openModal(`<h3>Conoscenza</h3>
    <div style="font-size:11px;color:#64748b;margin-bottom:10px">Documenti che gli agenti consultano: quando lavorano, i pezzi pertinenti entrano nel contesto (permesso «conoscenza»).</div>
    ${rows || '<div class="void">Nessun documento. Incollane uno qui sotto.</div>'}
    <div style="margin-top:14px;border-top:1px solid var(--line);padding-top:12px">
      <div class="field"><label>titolo</label><input type="text" id="kTitle" placeholder="es. Linee guida del progetto"></div>
      <div class="field"><label>testo</label><textarea id="kText" placeholder="Incolla qui il documento (testo o Markdown)"></textarea></div>
      <div class="row"><button class="primary" id="kSave">carica</button>
        <span class="spacer"></span><button class="ghost" onclick="closeModal()">chiudi</button></div>
    </div>
    <div style="margin-top:14px;border-top:1px solid var(--line);padding-top:12px">
      <div style="font-size:11px;color:#64748b;margin-bottom:6px">Prova la ricerca (ibrida: parole + vettore)</div>
      <div class="row"><input type="text" id="kQuery" placeholder="una domanda, per vedere cosa esce" style="flex:1">
        <select id="kMode" style="width:96px"><option value="ibrida">ibrida</option><option value="parole">parole</option><option value="vettore">vettore</option></select>
        <button class="ghost" id="kSearch">cerca</button></div>
      <div class="row" style="margin-top:6px"><button class="ghost" id="kFull">contesto completo (tutta la base)</button></div>
      <div id="kResults" style="margin-top:8px"></div>
    </div>`);

  $('kSave').onclick = async () => {
    const made = await api('POST', '/api/knowledge', {title: $('kTitle').value.trim(), text: $('kText').value});
    if (made.document) knowledgePanel();
  };
  for (const b of $('sheet').querySelectorAll('[data-kdel]')) {
    b.onclick = async () => { await api('DELETE', '/api/knowledge/' + b.dataset.kdel); knowledgePanel(); };
  }
  $('kSearch').onclick = async () => {
    const out = await api('POST', '/api/knowledge/search',
      {query: $('kQuery').value, k: 5, mode: $('kMode').value});
    const res = out.results || [];
    $('kResults').innerHTML = res.length ? res.map(r => `
      <div class="knowHit"><span class="chip" style="font-size:10px">${esc(r.source)}</span>
        <span class="chip" style="font-size:10px">${esc(r.method || '')}</span>
        <span class="chip" style="font-size:10px">punteggio ${r.score}</span>
        <div class="knowText">${esc((r.text || '').slice(0, 240))}</div></div>`).join('')
      : '<div class="void" style="padding:8px">Nessun pezzo pertinente.</div>';
  };
  $('kFull').onclick = async () => {
    const out = await api('POST', '/api/knowledge/context', {full: true});
    $('kResults').innerHTML = out.context
      ? `<div class="knowHit"><div class="knowText">${esc(out.context)}</div></div>`
      : '<div class="void" style="padding:8px">Nessun documento.</div>';
  };
}

// ------------------------------------------------------------- flussi

let wf = { nodes: [], edges: [] };
let wfRunId = null;   // esecuzione in corso lanciata da questo editor
let wfId = '';
let wfAgents = [];
let wfRooms = [];
let wfSel = null;
let wfFrom = null;
let wfDrag = null;

function wfNewId() { return 'n' + Date.now().toString(36) + Math.floor(Math.random() * 999); }
function wfNodeById(id) { return wf.nodes.find(n => n.id === id); }

function wfTitle(n) {
  return { agent: 'agente', room: 'stanza', condition: 'condizione',
           approval: 'approvazione', end: 'fine' }[n.type] || n.type;
}

function wfSub(n) {
  if (n.type === 'agent') {
    const a = wfAgents.find(x => x.id === n.agentId); return a ? a.name : 'nessun agente';
  }
  if (n.type === 'room') {
    const r = wfRooms.find(x => x.id === n.roomId); return r ? r.name : 'nessuna stanza';
  }
  if (n.type === 'condition') return 'contiene «' + (n.value || '?') + '»';
  if (n.type === 'approval') return n.label || '';
  return '';
}

async function workflowsPanel() {
  const [wfData, st] = await Promise.all([api('GET', '/api/workflows'), api('GET', '/api/state')]);
  wfAgents = (st.agents || []).filter(a => a.ready);
  wfRooms = st.rooms || [];
  const flows = wfData.workflows || [];
  openModal(`<h3>Flussi di lavoro</h3>
    <div style="font-size:11px;color:#64748b;margin-bottom:10px">Un grafo di nodi eseguito in fila: agenti, stanze, condizioni (sì/no), approvazioni di una persona.</div>
    ${flows.map(f => `<div class="row" style="border-top:1px solid var(--line);padding:6px 0;align-items:center">
        <b style="flex:1">${esc(f.name)}</b>
        <span style="font-size:11px;color:#64748b">${num((f.graph.nodes || []).length)} nodi</span>
        <button class="ghost" data-wfedit="${f.id}">apri</button>
        <button class="danger" data-wfdel="${f.id}">elimina</button></div>`).join('') || '<div class="void">Nessun flusso ancora.</div>'}
    <div class="row" style="margin-top:10px"><button class="primary" id="wfNew">+ nuovo flusso</button>
      <span class="spacer"></span><button class="ghost" onclick="closeModal()">chiudi</button></div>`);
  $('wfNew').onclick = () => wfEdit(null);
  for (const b of document.querySelectorAll('[data-wfedit]'))
    b.onclick = () => wfEdit(b.dataset.wfedit);
  for (const b of document.querySelectorAll('[data-wfdel]'))
    b.onclick = async () => { await api('DELETE', '/api/workflows/' + b.dataset.wfdel); workflowsPanel(); };
}

async function wfEdit(id) {
  let name = '';
  if (id) {
    const data = await api('GET', '/api/workflows');
    const found = (data.workflows || []).find(f => f.id === id);
    if (found) {
      name = found.name;
      wf = { nodes: (found.graph.nodes || []).map(n => ({ ...n, x: n.x ?? 40, y: n.y ?? 40 })),
             edges: found.graph.edges || [] };
    } else {
      wf = { nodes: [], edges: [] };
    }
  } else {
    wf = { nodes: [], edges: [] };
  }
  wfId = id || '';
  wfSel = null; wfFrom = null;
  openModal(`<h3>${id ? 'Modifica flusso' : 'Nuovo flusso'}</h3>
    <div class="row" style="gap:6px;align-items:center;margin-bottom:8px">
      <input id="wfName" placeholder="nome del flusso" value="${esc(name)}" style="flex:1">
      <button class="primary" id="wfSave">salva</button>
      <button class="ghost" id="wfRun">esegui</button>
      <button class="ghost" onclick="workflowsPanel()">indietro</button>
    </div>
    <div class="row" style="gap:4px;margin-bottom:8px;flex-wrap:wrap">
      ${[['agent', '+ agente'], ['room', '+ stanza'], ['condition', '+ condizione'],
         ['approval', '+ approvazione'], ['end', '+ fine']].map(([t, l]) =>
         `<button class="ghost" data-wfadd="${t}">${l}</button>`).join('')}
      <span class="spacer"></span>
      <span id="wfStatus" style="font-size:11px;color:#94a3b8"></span>
    </div>
    <div id="wfCanvas"></div>
    <div id="wfProps" style="margin-top:8px;border-top:1px solid var(--line);padding-top:8px"></div>
    <div class="row" style="margin-top:10px"><span class="spacer"></span><button class="ghost" onclick="closeModal()">chiudi</button></div>`);
  for (const b of document.querySelectorAll('[data-wfadd]'))
    b.onclick = () => wfAddNode(b.dataset.wfadd);
  $('wfSave').onclick = wfSave;
  $('wfRun').onclick = wfRun;
  wfDraw();
}

function wfAddNode(type) {
  const n = { id: wfNewId(), type,
              x: 50 + (wf.nodes.length % 4) * 170,
              y: 50 + Math.floor(wf.nodes.length / 4) * 90 };
  if (type === 'agent') n.agentId = (wfAgents[0] || {}).id || '';
  if (type === 'room') { n.roomId = (wfRooms[0] || {}).id || ''; n.rounds = 1; }
  if (type === 'condition') n.value = '';
  if (type === 'approval') n.label = 'proseguo?';
  wf.nodes.push(n);
  wfSel = n.id;
  wfDraw();
}

function wfSvg() {
  const fill = { agent: '#0b2a3a', room: '#132b1a', condition: '#2a1f0b', approval: '#2a0f14', end: '#1e293b' };
  const edges = wf.edges.map(e => {
    const a = wfNodeById(e.from), b = wfNodeById(e.to);
    if (!a || !b) return '';
    const x1 = a.x + 120, y1 = a.y + 25, x2 = b.x, y2 = b.y + 25, mx = (x1 + x2) / 2;
    const lbl = e.label ? `<text x="${mx}" y="${(y1 + y2) / 2 - 6}" fill="#fbbf24" font-size="11" text-anchor="middle">${esc(e.label)}</text>` : '';
    return `<path d="M ${x1} ${y1} C ${mx} ${y1} ${mx} ${y2} ${x2} ${y2}" fill="none" stroke="#38bdf8" stroke-width="2"/>${lbl}`;
  }).join('');
  const nodes = wf.nodes.map(n => {
    const sel = n.id === wfSel ? '#38bdf8' : (n.id === wfFrom ? '#fbbf24' : '#334d6e');
    return `<g class="wfnode" data-wfid="${n.id}" transform="translate(${n.x},${n.y})" style="cursor:move">
      <rect width="120" height="50" rx="9" fill="${fill[n.type] || '#1e293b'}" stroke="${sel}" stroke-width="${n.id === wfSel || n.id === wfFrom ? 2 : 1}"/>
      <text x="10" y="21" fill="#f8fafc" font-size="13" font-weight="600">${esc(wfTitle(n))}</text>
      <text x="10" y="38" fill="#94a3b8" font-size="11">${esc(wfSub(n))}</text>
      <circle class="wfport" data-port="${n.id}" cx="120" cy="25" r="7" fill="#fbbf24" stroke="#0b1220" style="cursor:crosshair"/>
    </g>`;
  }).join('');
  return `<svg viewBox="0 0 780 380" style="width:100%;height:360px;background:#0b1220;border:1px solid #1e293b;border-radius:10px">${edges}${nodes}</svg>`;
}

function wfProps() {
  const n = wfSel ? wfNodeById(wfSel) : null;
  if (!n) return '<div class="void" style="padding:8px">Seleziona un nodo. Trascinalo per spostarlo; clicca il pallino a destra e poi un altro nodo per collegarli.</div>';
  let fields = '';
  if (n.type === 'agent') {
    fields = `<div class="field"><label>agente</label><select data-wf="agentId">${wfAgents.map(a => `<option value="${a.id}" ${a.id === n.agentId ? 'selected' : ''}>${esc(a.name)}</option>`).join('')}</select></div>
      <div class="field"><label>cosa chiede</label><input type="text" data-wf="text" value="${esc(n.text || '')}" placeholder="es. riassumi il progetto"></div>`;
  } else if (n.type === 'room') {
    fields = `<div class="field"><label>stanza</label><select data-wf="roomId">${wfRooms.map(r => `<option value="${r.id}" ${r.id === n.roomId ? 'selected' : ''}>${esc(r.name)}</option>`).join('')}</select></div>
      <div class="field"><label>giri</label><input type="number" data-wf="rounds" value="${n.rounds || 1}" min="1" max="10" style="width:90px"></div>`;
  } else if (n.type === 'condition') {
    fields = `<div class="field"><label>parola da cercare nella risposta</label><input type="text" data-wf="value" value="${esc(n.value || '')}"></div>`;
  } else if (n.type === 'approval') {
    fields = `<div class="field"><label>domanda</label><input type="text" data-wf="label" value="${esc(n.label || '')}"></div>`;
  }
  const links = wf.edges.map((e, i) => ({ e, i })).filter(({ e }) => e.from === n.id || e.to === n.id);
  const linkRows = links.length ? `<div class="field"><label>collegamenti</label>${links.map(({ e, i }) => {
    const other = wfNodeById(e.from === n.id ? e.to : e.from);
    const verso = e.from === n.id ? '→' : '←';
    return `<div class="row" style="gap:6px;margin-bottom:4px"><span style="flex:1;font-size:12px">${verso} ${esc(other ? wfTitle(other) : '?')}${e.label ? ` <span class="chip">${esc(e.label)}</span>` : ''}</span>
      <button class="ghost" data-wfunlink="${i}" style="padding:2px 8px">togli</button></div>`;
  }).join('')}</div>` : '';
  return `<div class="row" style="align-items:center"><b style="flex:1">${esc(wfTitle(n))}</b><button class="ghost" data-wfdel="${n.id}">togli nodo</button></div>${fields}${linkRows}`;
}

function wfConnect(from, to) {
  if (wf.edges.some(e => e.from === from && e.to === to)) return;
  const src = wfNodeById(from);
  let label = '';
  if (src && src.type === 'condition') label = confirm('Uscita «sì»? (Annulla = «no»)') ? 'sì' : 'no';
  wf.edges.push({ from, to, label });
  wfDraw();
}

function wfDraw() {
  const canvas = $('wfCanvas'); if (!canvas) return;
  canvas.innerHTML = wfSvg();
  $('wfProps').innerHTML = wfProps();
  canvas.querySelectorAll('.wfnode').forEach(g => {
    g.addEventListener('mousedown', ev => {
      if (ev.target.classList.contains('wfport')) return;
      const n = wfNodeById(g.dataset.wfid);
      wfDrag = { id: g.dataset.wfid, dx: ev.clientX, dy: ev.clientY, ox: n.x, oy: n.y };
    });
    g.addEventListener('click', ev => {
      if (ev.target.classList.contains('wfport')) return;
      if (wfFrom && wfFrom !== g.dataset.wfid) { wfConnect(wfFrom, g.dataset.wfid); wfFrom = null; }
      else { wfSel = g.dataset.wfid; wfDraw(); }
    });
  });
  canvas.querySelectorAll('.wfport').forEach(c =>
    c.addEventListener('click', ev => { ev.stopPropagation(); wfFrom = c.dataset.port; wfDraw(); }));
  document.querySelectorAll('[data-wfdel]').forEach(b =>
    b.onclick = () => {
      wf.nodes = wf.nodes.filter(x => x.id !== b.dataset.wfdel);
      wf.edges = wf.edges.filter(e => e.from !== b.dataset.wfdel && e.to !== b.dataset.wfdel);
      wfSel = null; wfDraw();
    });
  document.querySelectorAll('[data-wfunlink]').forEach(b =>
    b.onclick = () => { wf.edges.splice(Number(b.dataset.wfunlink), 1); wfDraw(); });
  document.querySelectorAll('[data-wf]').forEach(input => {
    input.onchange = () => {
      const n = wfNodeById(wfSel); if (!n) return;
      const v = input.value;
      n[input.dataset.wf] = input.dataset.wf === 'rounds' ? (parseInt(v, 10) || 1) : v;
      wfDraw();
    };
  });
}

async function wfSave() {
  const name = ($('wfName').value || '').trim();
  if (!name) { alert('dai un nome al flusso'); return; }
  const graph = { nodes: wf.nodes.map(({ x, y, ...rest }) => rest), edges: wf.edges };
  const out = wfId ? await api('PATCH', '/api/workflows/' + wfId, { name, graph })
                   : await api('POST', '/api/workflows', { name, graph });
  if (out.error) { alert(out.error); return; }
  wfId = out.workflow.id;
  $('wfStatus').innerHTML = '<span class="chip" style="background:#052e1a;color:#22c55e">salvato</span>';
}

async function wfRun() {
  await wfSave();
  if (!wfId) return;
  const out = await api('POST', '/api/workflows/' + wfId + '/run', {});
  if (out.error) { alert(out.error); return; }
  wfRunId = out.runId || null;
  $('wfStatus').innerHTML = 'in corso…';
  wfStopButton();
}

// Il pulsante «ferma» accompagna l'esecuzione finche' non finisce.
function wfStopButton() {
  if (!wfRunId || !$('wfStatus') || $('wfStop')) return;
  $('wfStatus').insertAdjacentHTML('afterend', '<button class="danger" id="wfStop" style="margin-left:6px">ferma</button>');
  $('wfStop').onclick = async () => {
    const id = wfRunId; if (!id) return;
    const out = await api('POST', '/api/workflows/runs/' + id + '/stop', {});
    if (out && out.error) alert(out.error);
    $('wfStatus').innerHTML = 'fermo richiesto…';
  };
}

function wfLiveNode(data) {
  if (!$('wfStatus')) return;
  const col = { 'in corso': '#0b2a3a', fatto: '#052e1a', errore: '#2a0f14', negato: '#2a0f14', interrotto: '#2a0f14', approvato: '#052e1a' }[data.status] || '#1e293b';
  $('wfStatus').innerHTML = `<span class="chip" style="background:${col}">${esc(data.status)}</span> ${esc(data.nodeId)}${data.text ? ' · ' + esc(data.text.slice(0, 100)) : ''}`;
  wfStopButton();
}

function wfLiveApproval(data) {
  if (!$('wfStatus')) return;
  $('wfStatus').innerHTML = `<span class="chip warn">${esc(data.label)}</span>
    <button class="primary" data-wfyes="${data.runId}">sì</button>
    <button class="ghost" data-wfno="${data.runId}">no</button>`;
  document.querySelector('[data-wfyes]').onclick = async () => {
    await api('POST', '/api/workflows/runs/' + data.runId + '/approve', { approved: true });
    $('wfStatus').innerHTML = 'approvato, proseguo…';
  };
  document.querySelector('[data-wfno]').onclick = async () => {
    await api('POST', '/api/workflows/runs/' + data.runId + '/approve', { approved: false });
    $('wfStatus').innerHTML = 'negato.';
  };
}

function wfLiveDone(data) {
  if (!$('wfStatus')) return;
  const ok = data.state === 'finito';
  if (!data.runId || data.runId === wfRunId) { wfRunId = null; if ($('wfStop')) $('wfStop').remove(); }
  $('wfStatus').innerHTML = `<span class="chip" style="background:${ok ? '#052e1a' : '#2a0f14'};color:${ok ? '#22c55e' : '#ef4444'}">${esc(data.state)}</span>`;
}

document.addEventListener('mousemove', ev => {
  if (!wfDrag) return;
  const n = wfNodeById(wfDrag.id);
  if (!n) return;
  n.x = Math.max(0, Math.min(660, wfDrag.ox + ev.clientX - wfDrag.dx));
  n.y = Math.max(0, Math.min(330, wfDrag.oy + ev.clientY - wfDrag.dy));
  wfDraw();
});
document.addEventListener('mouseup', () => { wfDrag = null; });

async function costsPanel() {
  openModal('<h3>Costi</h3><div class="void">sto facendo il conto...</div>');
  const data = await api('GET', '/api/costs');
  const rows = data.byAgent || [];
  const days = data.byDay || [];
  const total = rows.reduce((sum, r) => sum + (r.costUsd || 0), 0);
  const p = data.pricing || {};
  const body = rows.length ? `
    <table style="width:100%;border-collapse:collapse;font-size:12px">
      <tr style="color:#64748b;text-align:left">
        <th style="padding:4px 6px">agente</th><th>modello</th>
        <th style="text-align:right">risposte</th>
        <th style="text-align:right">in</th><th style="text-align:right">out</th>
        <th style="text-align:right">da cache</th>
        <th style="text-align:right">costo</th><th>fonte</th></tr>
      ${rows.map(r => `<tr style="border-top:1px solid #1e293b">
        <td style="padding:4px 6px">${esc(r.name)}</td>
        <td>${esc(r.model || r.provider || '-')}</td>
        <td style="text-align:right">${num(r.replies)}</td>
        <td style="text-align:right">${num(r.tokensIn)}</td>
        <td style="text-align:right">${num(r.tokensOut)}</td>
        <td style="text-align:right">${num(r.cacheRead)}</td>
        <td style="text-align:right"><b>${money(r.costUsd)}</b></td>
        <td>${esc((r.sources || []).join(', ') || '-')}</td></tr>`).join('')}
      <tr style="border-top:2px solid #334d6e">
        <td style="padding:6px" colspan="6"><b>totale</b></td>
        <td style="text-align:right"><b>${money(total)}</b></td><td></td></tr>
    </table>
    ${days.length ? `<h3 style="margin-top:14px">Per giorno</h3>
      <table style="width:100%;border-collapse:collapse;font-size:12px">
      ${days.map(d => `<tr style="border-top:1px solid #1e293b">
        <td style="padding:4px 6px">${esc(d.day)}</td>
        <td style="text-align:right">${num(d.tokensIn)} in</td>
        <td style="text-align:right">${num(d.tokensOut)} out</td>
        <td style="text-align:right"><b>${money(d.costUsd)}</b></td></tr>`).join('')}
      </table>` : ''}`
    : '<div class="void">Nessuna risposta ancora: niente da contare.</div>';

  openModal(`<h3>Costi</h3>${body}
    <div style="font-size:11px;color:#64748b;margin-top:12px">
      <b>dichiarato</b>: cifra data dal servizio · <b>listino</b>: calcolata dai
      prezzi del ${esc(p.asOf || '?')}${p.downloaded ? `, piu' ${num(p.downloaded)} modelli scaricati da OpenRouter` : ''} ·
      <b>sconosciuto</b>: modello fuori listino, si contano i token e basta.
      ${data.unpriced ? `<br>${num(data.unpriced)} risposte non hanno un prezzo: il totale e' un minimo, non il conto completo.` : ''}
    </div>
    <div class="row" style="margin-top:10px">
      <button class="ghost" id="refreshPrices">aggiorna i prezzi da OpenRouter</button>
      <span class="spacer"></span>
      <button class="ghost" onclick="closeModal()">chiudi</button></div>`);
  $('refreshPrices').onclick = async () => {
    $('refreshPrices').textContent = 'scarico...';
    await api('POST', '/api/pricing/refresh', {});
    costsPanel();
  };
}

// ----------------------------------------------------------- connettori

async function serversPanel() {
  const data = await api('GET', '/api/servers');
  state.servers = data.servers || [];
  if (!options.mcpCatalog.length) {
    const res = await fetch('/api/catalog', {headers: {'X-Hub-Token': TOKEN}}).then(r => r.json()).catch(() => ({}));
    options.mcpCatalog = res.entries || [];
  }
  const catalog = options.mcpCatalog;
  const configured = new Set(state.servers.map(sv => sv.name));

  const rows = state.servers.map(sv => `
    <div style="border-top:1px solid #1e293b;padding:8px 0">
      <div class="row"><b>${esc(sv.name)}</b>
        <span class="chip">${sv.running ? 'acceso' : (sv.enabled ? 'spento' : 'disattivato')}</span>
        ${sv.tools.length ? `<span class="chip">${sv.tools.length} strumenti</span>` : ''}
        <span class="spacer"></span>
        <button class="ghost" data-probe="${sv.id}">prova</button>
        <button class="danger" data-drop="${sv.id}">togli</button></div>
      <div style="font-size:11px;color:#64748b;margin-top:2px">${esc(sv.command)}</div>
      ${sv.envKeys.length ? `<div style="font-size:11px;color:#64748b">ambiente: ${esc(sv.envKeys.join(', '))}</div>` : ''}
      ${sv.tools.length ? `<div style="font-size:11px;color:#94a3b8;margin-top:4px">${sv.tools.map(esc).join(' · ')}</div>` : ''}
      ${sv.why ? `<div class="warn" style="font-size:11px">${esc(sv.why)}</div>` : ''}
    </div>`).join('');

  const cats = [...new Set(catalog.map(e => e.category || 'Altro'))].sort();

  openModal(`<h3>Connettori (server MCP)</h3>
    <div style="font-size:11px;color:#64748b;margin-bottom:8px">Programmi che espongono strumenti: gli stessi che usi altrove. L'ambiente viene protetto come una chiave e non torna mai indietro.</div>
    ${rows || '<div class="void">Nessuno configurato.</div>'}
    <h3 style="margin-top:16px">Catalogo: aggiungi con un clic</h3>
    <div class="row" style="margin-bottom:10px">
      <input type="search" id="catQ" placeholder="cerca per nome o descrizione" style="flex:1">
      <select id="catF"><option value="">tutte le categorie</option>${cats.map(c => `<option value="${esc(c)}">${esc(c)}</option>`).join('')}</select>
      <button class="primary" id="catAddSel">aggiungi i selezionati</button>
    </div>
    <div class="catgrid" id="catGrid"></div>
    <div style="margin-top:14px;border-top:1px solid var(--line);padding-top:12px">
      <div style="font-size:11px;color:#64748b;margin-bottom:8px">Oppure a mano, un comando qualunque</div>
      <div class="field"><label>nome</label><input type="text" id="svName" placeholder="es. progetti"></div>
      <div class="field"><label>comando</label><input type="text" id="svCmd" placeholder="npx -y @modelcontextprotocol/server-filesystem C:\\progetti"></div>
      <div class="field"><label>ambiente (CHIAVE=valore, uno per riga)</label><textarea id="svEnv" placeholder="TOKEN=..."></textarea></div>
      <div class="row"><button class="primary" id="svAdd">aggiungi</button>
        <span class="spacer"></span>
        <button class="ghost" onclick="closeModal()">chiudi</button>
        <span id="svHint" class="warn"></span></div>
    </div>`);

  function drawCatalog() {
    const q = ($('catQ').value || '').toLowerCase();
    const f = $('catF').value;
    const list = catalog.filter(e => {
      if (f && (e.category || 'Altro') !== f) return false;
      if (q && !(e.name + ' ' + e.description + ' ' + (e.category || '')).toLowerCase().includes(q)) return false;
      return true;
    });
    $('catGrid').innerHTML = list.length ? list.map(e => {
      const done = configured.has(e.name);
      const zero = !e.argLabel && !Object.keys(e.env || {}).length;
      const tone = e.danger >= 2 ? 'warn' : '';
      return `<div class="catcard" data-key="${esc(e.key)}">
        <div class="row">
          ${zero && !done ? `<input type="checkbox" class="catsel" value="${esc(e.key)}">` : ''}
          <b>${esc(e.name)}</b>
          <span class="chip" style="font-size:10px">${esc(e.category || 'Altro')}</span>
          ${e.danger ? `<span class="chip ${tone}" style="font-size:10px">${e.danger >= 2 ? 'potente' : 'con chiave'}</span>` : ''}
          <span class="spacer"></span>
          ${done ? '<span class="chip">gia\' aggiunto</span>' : `<button class="ghost" data-add="${esc(e.key)}">aggiungi</button>`}
        </div>
        <div style="font-size:11.5px;color:#94a3b8;margin:6px 0">${esc(e.description)}</div>
        ${e.note ? `<div style="font-size:10.5px;color:#64748b">${esc(e.note)}</div>` : ''}
        <div class="catcfg" style="display:none;margin-top:8px"></div>
      </div>`;
    }).join('') : '<div class="void">Nessun connettore corrisponde alla ricerca.</div>';

    for (const b of document.querySelectorAll('[data-add]')) {
      b.onclick = () => {
        const e = catalog.find(x => x.key === b.dataset.add);
        if (!e) return;
        const card = b.closest('.catcard');
        const cfg = card.querySelector('.catcfg');
        if (cfg.style.display === 'none') {
          const needs = [];
          if (e.argLabel) needs.push(`<div class="field"><label>${esc(e.argLabel)}</label><input type="text" class="cfgarg"></div>`);
          for (const [k, hint] of Object.entries(e.env || {})) needs.push(`<div class="field"><label>${esc(k)} · ${esc(hint)}</label><input type="password" class="cfgenv" data-env="${esc(k)}"></div>`);
          needs.push(`<div class="row"><span class="spacer"></span><button class="primary" data-confirm>conferma</button></div>`);
          cfg.innerHTML = needs.join('');
          cfg.style.display = '';
          cfg.querySelector('[data-confirm]').onclick = async () => {
            let command = e.command;
            const arg = card.querySelector('.cfgarg');
            if (arg) command = command.split('{arg}').join(arg.value.trim());
            const env = {};
            for (const el of card.querySelectorAll('.cfgenv')) env[el.dataset.env] = el.value.trim();
            const made = await api('POST', '/api/servers', {name: e.name, command, env});
            if (made.error) { alert(made.error); return; }
            serversPanel();
          };
        } else {
          cfg.style.display = 'none';
        }
      };
    }
  }

  for (const btn of document.querySelectorAll('[data-probe]')) {
    btn.onclick = async () => {
      btn.textContent = 'provo...';
      const answer = await api('POST', `/api/servers/${btn.dataset.probe}/probe`, {});
      if (answer.error) alert('non risponde: ' + answer.error);
      serversPanel();
    };
  }
  for (const btn of document.querySelectorAll('[data-drop]')) {
    btn.onclick = async () => {
      await api('DELETE', '/api/servers/' + btn.dataset.drop);
      serversPanel();
    };
  }
  $('svAdd').onclick = async () => {
    const env = {};
    for (const line of $('svEnv').value.split('\n')) {
      const at = line.indexOf('=');
      if (at > 0) env[line.slice(0, at).trim()] = line.slice(at + 1).trim();
    }
    const made = await api('POST', '/api/servers', {
      name: $('svName').value.trim(), command: $('svCmd').value.trim(), env});
    if (made.error) { $('svHint').textContent = made.error; return; }
    serversPanel();
  };

  $('catQ').oninput = drawCatalog;
  $('catF').onchange = drawCatalog;
  $('catAddSel').onclick = async () => {
    const keys = [...document.querySelectorAll('.catsel:checked')].map(i => i.value);
    if (!keys.length) { alert('seleziona almeno un connettore'); return; }
    let added = 0;
    for (const key of keys) {
      const e = catalog.find(x => x.key === key);
      if (!e) continue;
      const made = await api('POST', '/api/servers', {name: e.name, command: e.command, env: {}});
      if (!made.error) added += 1;
    }
    if (added) serversPanel();
  };

  drawCatalog();
}



// --------------------------------------------------------- file reali

let openFile = null;          // {path, mtime, text}
let followFiles = true;
let fileTree = [];
let cmView = null;   // l'editor CodeMirror 6, creato da initEditor()
let lspTimer = null;
let lspHoverTimer = null;
let lspTip = null;
let diffState = null;   // {proposal, hunks, accept: bool[]}
let acSug = null;       // {pos, items, idx} completamento in attesa
let acTimer = null;

async function filesPanel(keepOpen) {
  const data = await api('GET', '/api/files/tree');
  if (data.error) {
    openModal(`<h3>File del progetto</h3><div class="warn">${esc(data.error)}</div>
      <div style="font-size:11px;color:#64748b;margin-top:6px">La cartella si sceglie nel pannello di controllo, scheda «limiti» → «Cartella del progetto».</div>
      <div class="row" style="margin-top:10px"><button class="ghost" onclick="closeModal()">chiudi</button></div>`);
    return;
  }
  fileTree = data.entries;
  drawFiles(data.root);
  if (keepOpen && openFile) loadFile(openFile.path, true);
}

function drawFiles(root) {
  const rows = fileTree.map(e => e.dir
    ? `<div class="f d" style="padding-left:${4 + e.depth * 12}px">▸ ${esc(e.name)}</div>`
    : `<div class="f ${openFile && openFile.path === e.path ? 'on' : ''}" data-file="${esc(e.path)}"
         style="padding-left:${4 + e.depth * 12}px" title="${esc(e.path)}">${esc(e.name)}
         <span style="color:#475569">${e.size > 999 ? Math.round(e.size / 1024) + 'k' : e.size}</span></div>`).join('');

  openModal(`<h3>File del progetto</h3>
    <div style="font-size:11px;color:#64748b;margin-bottom:6px">${esc(root)} · ${fileTree.filter(e => !e.dir).length} file</div>
    <div class="fileswrap">
      <div class="filetree" id="ftree">${rows || '<div class="void">Cartella vuota.</div>'}</div>
      <div class="edwrap">
        <div class="row" style="margin-bottom:6px">
          <b id="edName" style="flex:1;font-size:12px">${openFile ? esc(openFile.path) : 'scegli un file a sinistra'}</b>
          <label style="font-size:11px;color:#94a3b8"><input type="checkbox" id="edFollow" ${followFiles ? 'checked' : ''}> segui le modifiche delle AI</label>
          <button class="ghost" id="edProposals">proposte</button>
          <button class="ghost" id="edReload">ricarica</button>
          <button class="primary" id="edSave">salva</button>
        </div>
        <div id="edBanner"></div>
        <div id="edDiff"></div>
        <div id="edLsp"></div>
        <div id="acHint"></div>
        <div id="edVuoto" style="display:none;font-size:11px;color:#64748b;margin-bottom:6px">File vuoto: scrivi qui il contenuto.</div>
        <div id="edText"></div>
        <div class="row" style="margin-top:6px"><span id="edInfo" style="font-size:11px;color:#64748b"></span>
          <span class="spacer"></span><button class="ghost" onclick="closeModal()">chiudi</button></div>
      </div>
    </div>`);

  for (const el of document.querySelectorAll('[data-file]'))
    el.onclick = () => loadFile(el.dataset.file);
  $('edFollow').onchange = () => { followFiles = $('edFollow').checked; };
  $('edReload').onclick = () => openFile && loadFile(openFile.path);
  $('edSave').onclick = saveFile;
  $('edProposals').onclick = loadProposals;
  initEditor();
}

function initEditor() {
  const host = $('edText');
  if (!host || !window.CM6) return;
  if (cmView) { cmView.destroy(); cmView = null; }
  const binary = !!(openFile && openFile.binary);
  const lang = openFile && !binary ? window.CM6.languageFor(openFile.path) : [];
  cmView = new window.CM6.EditorView({
    parent: host,
    state: window.CM6.EditorState.create({
      doc: openFile && !binary ? openFile.text : '',
      extensions: [
        window.CM6.basicSetup,
        window.CM6.oneDark,
        ...lang,
        window.CM6.keymap.of([{ key: 'Mod-s', run: () => { saveFile(); return true; } }]),
        window.CM6.keymap.of([{ key: 'Tab', run: () => acAccept() }]),
        window.CM6.EditorState.readOnly.of(binary),
        window.CM6.EditorView.editable.of(!binary)
      ]
    })
  });
  const vuoto = !!(openFile && !binary && !(openFile.text || '').trim());
  const sugg = $('edVuoto');
  if (sugg) sugg.style.display = vuoto ? '' : 'none';
  cmView.dom.addEventListener('input', () => { if ($('edVuoto')) $('edVuoto').style.display = 'none'; lspChanged(); acSchedule(); });
  cmView.dom.addEventListener('mousemove', (ev) => lspHover(ev));
  cmView.dom.addEventListener('mouseleave', lspHideHover);
  cmView.dom.addEventListener('mousedown', (ev) => {
    if ((ev.ctrlKey || ev.metaKey) && lspTarget(openFile && openFile.path)) {
      ev.preventDefault();
      const pos = cmView.posAtCoords({ x: ev.clientX, y: ev.clientY });
      if (pos == null) return;
      const line = cmView.state.doc.lineAt(pos);
      lspGoTo(line.number - 1, pos - line.from);
    }
  });
  lspOpen();
  loadProposals();
}

const lspTarget = (p) => /\.py$/i.test(p || '');

function lspClear() {
  const box = $('edLsp');
  if (box) box.innerHTML = '';
}

function lspDraw(diags) {
  const box = $('edLsp');
  if (!box) return;
  if (!diags || !diags.length) { box.innerHTML = ''; return; }
  const label = { 1: 'errore', 2: 'avviso', 3: 'info', 4: 'nota' };
  box.innerHTML = diags.slice(0, 30).map((d, i) =>
    `<div class="lspd s${d.severity}" data-i="${i}"><b>${esc(label[d.severity] || 'info')}</b> ${esc(d.message)} <span class="lspL">riga ${d.line + 1}</span></div>`).join('');
  box.querySelectorAll('[data-i]').forEach(el => {
    el.onclick = () => lspJump(diags[+el.dataset.i]);
  });
}

function lspJump(d) {
  if (!cmView || !d) return;
  const line = cmView.state.doc.line(Math.min(d.line + 1, cmView.state.doc.lines));
  const pos = Math.min(line.from + d.column, line.to);
  cmView.dispatch({ selection: { anchor: pos }, scrollIntoView: true });
  cmView.focus();
}

async function lspOpen() {
  if (!openFile || openFile.binary || !lspTarget(openFile.path)) { lspClear(); return; }
  const text = cmView ? cmView.state.doc.toString() : openFile.text;
  const data = await api('POST', '/api/lsp/open', { path: openFile.path, text });
  lspDraw(data.diagnostics || []);
}

function lspChanged() {
  if (!openFile || openFile.binary || !lspTarget(openFile.path)) return;
  clearTimeout(lspTimer);
  lspTimer = setTimeout(async () => {
    if (!cmView || !openFile) return;
    const data = await api('POST', '/api/lsp/change', { path: openFile.path, text: cmView.state.doc.toString() });
    lspDraw(data.diagnostics || []);
  }, 500);
}

// ------------------------------------------------- completamento (Tab)

function acSchedule() {
  clearTimeout(acTimer);
  acTimer = setTimeout(acFetch, 500);
}

async function acFetch() {
  if (!cmView || !openFile || openFile.binary) { acSug = null; acHint(); return; }
  const pos = cmView.state.selection.main.head;
  const doc = cmView.state.doc.toString();
  const data = await api('POST', '/api/complete', { path: openFile.path, text: doc, cursor: pos });
  const items = data.suggestions || [];
  acSug = items.length ? { pos, items, idx: 0 } : null;
  acHint();
}

function acHint() {
  const box = $('acHint');
  if (!box) return;
  if (!acSug) { box.innerHTML = ''; return; }
  const cur = acSug.items[acSug.idx % acSug.items.length];
  box.innerHTML = `<span class="achint">Tab completa: <code>${esc(cur.slice(0, 80))}</code></span>`;
}

function acAccept() {
  if (!cmView || !acSug) return false;
  const pos = cmView.state.selection.main.head;
  if (pos !== acSug.pos) { acSug = null; acHint(); return false; }
  const item = acSug.items[acSug.idx % acSug.items.length];
  cmView.dispatch({
    changes: { from: pos, insert: item },
    selection: { anchor: pos + item.length },
    userEvent: 'input.complete'
  });
  acSug.idx = (acSug.idx + 1) % acSug.items.length;
  acHint();
  return true;
}

function lspHover(ev) {
  if (!lspTarget(openFile && openFile.path)) { lspHideHover(); return; }
  clearTimeout(lspHoverTimer);
  lspHoverTimer = setTimeout(async () => {
    if (!cmView || !openFile) return;
    const pos = cmView.posAtCoords({ x: ev.clientX, y: ev.clientY });
    if (pos == null) return;
    const line = cmView.state.doc.lineAt(pos);
    const data = await api('POST', '/api/lsp/hover', { path: openFile.path, line: line.number - 1, column: pos - line.from });
    if (data.hover && data.hover.text) lspShowHover(ev, data.hover.text);
  }, 350);
}

function lspShowHover(ev, text) {
  lspHideHover();
  lspTip = document.createElement('div');
  lspTip.className = 'lsptip';
  lspTip.textContent = text;
  document.body.appendChild(lspTip);
  const pad = 12;
  let x = ev.clientX + pad, y = ev.clientY + pad;
  const rect = lspTip.getBoundingClientRect();
  if (x + rect.width > window.innerWidth) x = ev.clientX - rect.width - pad;
  if (y + rect.height > window.innerHeight) y = ev.clientY - rect.height - pad;
  lspTip.style.left = x + 'px';
  lspTip.style.top = y + 'px';
}

function lspHideHover() {
  if (lspTip) { lspTip.remove(); lspTip = null; }
}

async function lspGoTo(line, column) {
  if (!openFile) return;
  const data = await api('POST', '/api/lsp/definition', { path: openFile.path, line, column });
  if (data.definition && data.definition.path) {
    if (data.definition.path === openFile.path) {
      lspJump(data.definition);
    } else {
      await loadFile(data.definition.path);
      lspJump(data.definition);
    }
  }
}

async function loadProposals() {
  const box = $('edDiff');
  if (!box) { diffState = null; return; }
  if (!openFile || openFile.binary) { diffState = null; box.innerHTML = ''; return; }
  const data = await api('GET', '/api/proposals?path=' + encodeURIComponent(openFile.path) + '&state=proposta');
  const list = data.proposals || [];
  if (!list.length) { diffState = null; box.innerHTML = ''; return; }
  const hunks = await api('GET', '/api/proposals/' + list[0].id + '/hunks');
  diffState = { proposal: list[0], hunks: hunks.hunks || [], accept: (hunks.hunks || []).map(() => true) };
  drawDiff();
}

function drawDiff() {
  const box = $('edDiff');
  if (!box || !diffState) return;
  const { proposal, hunks } = diffState;
  const rows = hunks.map((h, i) => {
    const on = diffState.accept[i];
    const body = h.lines.map(l =>
      `<div class="dh ${l.kind}">${l.kind === 'add' ? '+' : l.kind === 'del' ? '-' : ' '} ${esc(l.text || ' ')}</div>`).join('');
    return `<div class="dhunk ${on ? 'on' : 'off'}" data-i="${i}">
      <div class="dhead"><b>${on ? '✓ accetta' : '✗ rifiuta'}</b><span>${esc(h.header)}</span></div>${body}</div>`;
  }).join('');
  box.innerHTML = `<div class="row" style="margin-bottom:4px">
      <b style="flex:1;font-size:12px">Proposta ${esc(proposal.id)} · ${esc(proposal.agentName)}: ${esc(proposal.why || '')}</b>
      <button class="primary" id="edDiffApply">applica i scelti</button>
      <button class="ghost" id="edDiffHide">nascondi</button></div>
    ${rows || '<div class="void">Nessun hunk.</div>'}`;
  box.querySelectorAll('[data-i]').forEach(el => {
    el.onclick = () => { diffState.accept[+el.dataset.i] = !diffState.accept[+el.dataset.i]; drawDiff(); };
  });
  $('edDiffApply').onclick = applySelectedHunks;
  $('edDiffHide').onclick = () => { diffState = null; box.innerHTML = ''; };
}

async function applySelectedHunks() {
  if (!diffState) return;
  const keep = diffState.accept.map((on, i) => on ? i : -1).filter(i => i >= 0);
  if (!keep.length) { $('edBanner').innerHTML = '<div class="warn" style="font-size:11px;margin-bottom:4px">nessun hunk scelto</div>'; return; }
  const data = await api('POST', '/api/proposals/' + diffState.proposal.id + '/apply-hunks', { keep });
  if (data.error) {
    $('edBanner').innerHTML = `<div class="warn" style="font-size:11px;margin-bottom:4px">${esc(data.error)}</div>`;
    return;
  }
  $('edBanner').innerHTML = data.applied
    ? '<div style="font-size:11px;color:#22c55e;margin-bottom:4px">hunk applicati · test superati</div>'
    : '<div class="warn" style="font-size:11px;margin-bottom:4px">i test non passavano: hunk annullati</div>';
  diffState = null;
  $('edDiff').innerHTML = '';
  loadFile(openFile.path, true);
}

async function loadFile(path, silent) {
  const data = await api('GET', '/api/files?path=' + encodeURIComponent(path));
  if (data.error) { alert(data.error); return; }
  openFile = {path, mtime: data.mtime, text: data.text, binary: data.binary};
  if ($('edText')) {
    initEditor();
    $('edName').textContent = path + (data.binary ? '  — ' + data.why : '');
    $('edBanner').innerHTML = '';
    showFileInfo();
    for (const el of document.querySelectorAll('[data-file]'))
      el.classList.toggle('on', el.dataset.file === path);
  } else if (!silent) {
    filesPanel(true);
  }
}

function showFileInfo() {
  if (!$('edInfo') || !openFile) return;
  const lines = cmView ? cmView.state.doc.lines : (openFile.text.match(/\n/g) || []).length + 1;
  $('edInfo').textContent = `${lines} righe · ${openFile.binary ? 'binario' : 'testo'} · ultima modifica ${clock(openFile.mtime)}`;
}

async function saveFile() {
  if (!openFile || openFile.binary) return;
  const answer = await api('POST', '/api/files', {
    path: openFile.path, text: cmView ? cmView.state.doc.toString() : openFile.text, mtime: openFile.mtime});
  if (answer.error) {
    $('edBanner').innerHTML = `<div class="warn" style="font-size:11px;margin-bottom:4px">${esc(answer.error)}</div>`;
    return;
  }
  openFile.mtime = answer.mtime;
  $('edBanner').innerHTML = '<div style="font-size:11px;color:#22c55e;margin-bottom:4px">salvato</div>';
  showFileInfo();
}

function filesChanged(changes) {
  if ($('ftree')) filesPanel(true);
  if (!openFile) return;
  const mine = changes.find(c => c.path === openFile.path);
  if (!mine) return;
  if (followFiles && cmView) {
    loadFile(openFile.path, true);
    if ($('edBanner')) $('edBanner').innerHTML =
      `<div style="font-size:11px;color:#38bdf8;margin-bottom:4px">aggiornato: il file e' stato ${esc(mine.change)} mentre lo guardavi</div>`;
  } else if ($('edBanner')) {
    $('edBanner').innerHTML =
      `<div class="warn" style="font-size:11px;margin-bottom:4px">questo file e' stato ${esc(mine.change)} fuori dall'editor — premi «ricarica»</div>`;
  }
}

// ------------------------------------------------- pannello di controllo

let panelTab = 'generale';
let panelAgent = '';

function segment(value, onPick, danger) {
  const tone = danger >= 2 ? 'bad' : (danger === 1 ? 'warn2' : '');
  const item = (v, label) =>
    `<button data-v="${v}" class="${v === value ? 'on ' + (v === 'on' ? tone : '') : ''}">${label}</button>`;
  const html = `<span class="seg">${item('off', 'spento')}${item('ask', 'chiede')}${item('on', 'acceso')}</span>`;
  return {html, bind: (root) => {
    for (const b of root.querySelectorAll('[data-v]')) b.onclick = () => onPick(b.dataset.v);
  }};
}

async function panelData() { return api('GET', '/api/panel'); }

async function showEval(id) {
  const data = await api('GET', '/api/evaluations/' + id);
  const ev = data.evaluation, table = data.table;
  const righe = (ev.results || []).map((r, i) => `
    <tr style="border-top:1px solid #1e293b">
      <td style="padding:4px 6px"><b>${esc(r.agent)}</b></td>
      <td style="font-size:11px;color:#94a3b8">${esc((r.task || '').slice(0, 60))}</td>
      <td>${r.answered ? 'sì' : 'no'}</td>
      <td>${num(r.ms)} ms</td>
      <td>$${(r.costUsd || 0).toFixed(4)}</td>
      <td>${r.score != null ? `<b>${r.score}</b>${r.comment ? `<div style="font-size:10px;color:#64748b">${esc(r.comment)}</div>` : ''}`
        : (r.humanScore != null ? `<b>tu: ${r.humanScore}</b>${r.humanComment ? `<div style="font-size:10px;color:#64748b">${esc(r.humanComment)}</div>` : ''}` : '—')}</td>
      <td><button class="ghost" data-ann="${i}">vota</button></td>
    </tr>`).join('');
  const summary = (table || []).map(t =>
    `<span class="chip">${esc(t.agent)}: <b>${t.scoreAvg != null ? t.scoreAvg : '—'}</b> (${t.answered}/${t.tasks})</span>`).join(' ');
  openModal(`<h3>Prova <span style="font-family:var(--mono);font-size:12px">${esc(ev.id)}</span></h3>
    <div style="margin:8px 0">${summary || '<div class="void">nessun risultato</div>'}</div>
    <table style="width:100%;border-collapse:collapse;font-size:12px">${righe}</table>
    <div class="row" style="margin-top:10px"><span class="spacer"></span><button class="ghost" onclick="closeModal()">chiudi</button></div>`);
  document.querySelectorAll('[data-ann]').forEach(b =>
    b.onclick = () => annotate(id, Number(b.dataset.ann)));
}

async function annotate(id, index) {
  const score = prompt('voto (0-10)', '');
  if (score == null || score === '') return;
  const out = await api('POST', `/api/evaluations/${id}/annotate`,
    {index, score: Number(score)});
  if (out.error) { alert(out.error); return; }
  showEval(id);
}

async function showTrace(id) {
  const data = await api('GET', '/api/traces/' + id);
  const spans = data.spans || [];
  const KIND = {traccia: '◆', modello: '◉', comandi: '⌘', strumenti: '⚙',
                codice: '❮❯', desktop: '▣', compiti: '✓'};
  const byParent = {};
  for (const s of spans) (byParent[s.parentId || ''] = byParent[s.parentId || ''] || []).push(s);
  const row = (s, depth) => `
    <div style="margin-left:${depth * 18}px;border-left:${depth ? '1px solid #1e293b' : 'none'};padding:3px 0 3px ${depth ? '8px' : '0'};margin-top:2px">
      <span style="color:${s.error ? '#ef4444' : '#38bdf8'}">${KIND[s.kind] || '·'}</span>
      <b>${esc(s.kind)}</b> ${esc(s.name || '')}
      ${s.model ? `<span style="color:#64748b;font-size:11px">${esc(s.model)}</span>` : ''}
      <span style="font-size:11px;color:#94a3b8">${s.ms ? num(s.ms) + ' ms' : ''}</span>
      <span style="font-size:11px;color:#94a3b8">${(s.tokensIn || s.tokensOut) ? ` ${num(s.tokensIn)}→${num(s.tokensOut)} tok` : ''}</span>
      <span style="font-size:11px;color:#94a3b8">${s.costUsd ? ` $${Number(s.costUsd).toFixed(4)}` : ''}</span>
      ${s.error ? `<div style="color:#ef4444;font-size:11px">${esc(s.error)}</div>` : ''}
      ${s.output ? `<div style="color:#94a3b8;font-size:11px;white-space:pre-wrap">${esc((s.output || '').slice(0, 200))}</div>` : ''}
    </div>`;
  const walk = (parent, depth) => (byParent[parent] || []).map(s =>
    row(s, depth) + walk(s.id, depth + 1)).join('');
  const root = spans.find(s => (s.parentId || '') === '') || spans[0] || {};
  const tree = walk('', 0) || '<div class="void">traccia vuota</div>';
  openModal(`<h3>Traccia <span style="font-family:var(--mono);font-size:12px">${esc(id)}</span></h3>
    <div style="font-size:11px;color:#64748b;margin:4px 0 8px">${esc(root.agentName || root.name || '')} · ${esc((root.input || '').slice(0, 80))}</div>
    <div style="max-height:52vh;overflow:auto">${tree}</div>
    <div class="row" style="margin-top:10px"><span class="spacer"></span><button class="ghost" onclick="closeModal()">chiudi</button></div>`);
}

async function controlPanel(keepScroll) {
  const data = await panelData();
  const scroll = keepScroll ? $('sheet').scrollTop : 0;
  const caps = data.capabilities;
  const groups = data.groups;

  const brake = `
    <div class="row" style="align-items:center;gap:10px;padding:10px;border:1px solid ${data.paused ? '#ef4444' : '#1e293b'};border-radius:10px;background:${data.paused ? '#2a0f14' : '#131d31'}">
      <div style="flex:1">
        <div style="font-size:14px"><b>${data.paused ? 'TUTTO FERMO' : 'In funzione'}</b></div>
        <div style="font-size:11px;color:#94a3b8">${data.paused ? 'Nessun agente parte finche\' non lo riattivi.' : 'Gli agenti lavorano normalmente.'}</div>
      </div>
      <div style="text-align:right;font-size:11px;color:#94a3b8">speso oggi<br><b style="font-size:14px;color:#f8fafc">$${(data.spentToday || 0).toFixed(3)}</b></div>
      <button class="${data.paused ? 'primary' : 'danger'} big" id="brakeBtn">${data.paused ? 'riprendi' : 'ferma tutto'}</button>
    </div>`;

  const waiting = data.waiting.length ? `
    <h3 style="margin:14px 0 6px">Aspettano il tuo permesso</h3>
    ${data.waiting.map(w => `<div class="row" style="border:1px solid #f59e0b;border-radius:8px;padding:8px;margin-bottom:6px">
      <div style="flex:1"><b>${esc(w.agentName)}</b> chiede: ${esc(w.label)}
        <div style="font-size:11px;color:#94a3b8">${esc(w.detail || '')}</div></div>
      <button class="primary" data-yes="${w.id}">permetti</button>
      <button class="ghost" data-no="${w.id}">nega</button></div>`).join('')}` : '';

  const tabs = ['generale', 'agenti', 'limiti', 'registro', 'firmato', 'codice', 'materiale', 'valutazione', 'tracce', 'metrica'];
  if (data.me && data.me.role === 'admin') tabs.push('utenti');
  const tabBar = `<div class="row pannelloSchede" style="margin:12px 0 4px">${tabs.map(t =>
    `<button class="${panelTab === t ? 'primary' : 'ghost'}" data-tab="${t}">${t}</button>`).join('')}</div>`;

  let body = '';
  if (panelTab === 'generale') {
    body = groups.map(g => `<h3 style="margin:14px 0 2px">${esc(g)}</h3>` +
      caps.filter(c => c.group === g).map(c => `
        <div class="cap">
          <div class="txt"><div class="nm">${esc(c.label)}${c.ready ? '' : ' <span class="chip">non ancora disponibile</span>'}</div>
            <div class="hp">${esc(c.help)}${c.ready ? '' : ' — ' + esc(c.why)}</div></div>
          <span data-cap="${c.key}" data-danger="${c.danger}" data-state="${data.global[c.key]}" ${c.ready ? '' : 'style="opacity:.4;pointer-events:none"'}></span>
        </div>`).join('')).join('');
  } else if (panelTab === 'agenti') {
    panelAgent = panelAgent || (data.agents[0] || {}).id || '';
    const chosen = data.agents.find(a => a.id === panelAgent);
    body = `<div class="field"><label>agente</label><select id="panelWho">
      ${data.agents.map(a => `<option value="${a.id}" ${a.id === panelAgent ? 'selected' : ''}>${esc(a.name)}</option>`).join('')}
      </select></div>
      <div style="font-size:11px;color:#64748b;margin-bottom:6px">«come il generale» vuol dire che segue l'impostazione della scheda «generale»: se la cambi li', cambia anche qui.</div>
      ${chosen ? caps.map(c => `
        <div class="cap">
          <div class="txt"><div class="nm">${esc(c.label)}</div>
            <div class="hp">generale: <b>${data.global[c.key]}</b></div></div>
          <span class="row" data-agentcap="${c.key}" data-danger="${c.danger}" data-state="${chosen.own[c.key] || ''}" ${c.ready ? '' : 'style="opacity:.4;pointer-events:none"'}></span>
        </div>`).join('') : '<div class="void">Nessun agente.</div>'}`;
  } else if (panelTab === 'limiti') {
    const byGroup = {};
    for (const row of data.settings) (byGroup[row.group] = byGroup[row.group] || []).push(row);
    body = Object.keys(byGroup).map(g => `<h3 style="margin:14px 0 2px">${esc(g)}</h3>` +
      byGroup[g].map(row => `
        <div class="cap">
          <div class="txt"><div class="nm">${esc(row.label)}</div><div class="hp">${esc(row.help)}</div></div>
          ${row.type === 'switch'
            ? `<button class="${row.value ? 'danger' : 'ghost'}" data-flag="${row.key}">${row.value ? 'acceso' : 'spento'}</button>`
            : row.type === 'text'
              ? `<input type="text" data-txt="${row.key}" value="${esc(row.value || '')}" placeholder="C:\\Users\\tu\\progetto" style="width:280px">`
              : `<input type="number" step="any" data-num="${row.key}" value="${row.value}" style="width:120px">`}
        </div>`).join('')).join('');
  } else if (panelTab === 'registro') {
    body = data.audit.length ? `<table style="width:100%;border-collapse:collapse;font-size:12px">
      ${data.audit.map(r => `<tr style="border-top:1px solid #1e293b">
        <td style="padding:4px 6px;color:#64748b">${clock(r.at)}</td>
        <td>${esc(r.agentName || '—')}</td><td>${esc(r.kind)}</td>
        <td style="color:${r.outcome === 'rifiutato' || r.outcome === 'negato' ? '#ef4444' : '#38bdf8'}">${esc(r.outcome)}</td>
        <td style="color:#94a3b8">${esc((r.detail || '').slice(0, 70))}</td></tr>`).join('')}
      </table>` : '<div class="void">Ancora niente.</div>';
  } else if (panelTab === 'materiale') {
    const ds = await api('GET', '/api/dataset');
    body = `<div style="font-size:12px;color:#94a3b8;margin-bottom:8px">
        Il lavoro gia' svolto, riscritto nei formati che servono per addestrare
        o per <b>misurare</b> i modelli. Ogni riga porta scritto da quale
        modello viene; le chiavi e gli indirizzi vengono tolti.</div>
      <div class="row" style="margin-bottom:8px">
        <button class="primary" id="dsGo">esporta adesso</button>
        <span class="spacer"></span>
        <span style="font-size:11px;color:#64748b">${esc(ds.folder)}</span></div>
      <div id="dsOut"></div>
      ${ds.files.length ? `<table style="width:100%;border-collapse:collapse;font-size:12px">
        ${ds.files.map(f => `<tr style="border-top:1px solid #1e293b">
          <td style="padding:4px 6px">${esc(f.name)}</td>
          <td style="text-align:right">${f.size > 1024 ? Math.round(f.size / 1024) + ' kB' : f.size + ' B'}</td>
          <td style="text-align:right;color:#64748b">${clock(f.at)}</td></tr>`).join('')}
        </table>` : '<div class="void">Non hai ancora esportato niente.</div>'}
      <div style="font-size:11px;color:#64748b;margin-top:10px">
        <b>valutazione.jsonl</b> e' quello da usare per primo: misurare non e'
        addestrare, e ti dice quale modello conviene su quali lavori.</div>`;
  } else if (panelTab === 'firmato') {
    const [led, check] = await Promise.all([
      api('GET', '/api/ledger?limit=150'), api('GET', '/api/ledger/verify')]);
    const badge = check.ok
      ? `<span class="chip" style="background:#052e1a;color:#22c55e">catena integra · ${num(check.lines)} righe</span>`
      : `<span class="chip" style="background:#2a0f14;color:#ef4444">MANOMESSO alla riga ${check.line}</span>`;
    body = `<div style="font-size:12px;margin-bottom:6px">${badge}
        <span style="color:#64748b">${esc(check.why || '')}</span></div>
      <div style="font-size:11px;color:#64748b;margin-bottom:8px">
        File: <code>${esc(led.file)}</code> — si aggiunge in fondo e non si riscrive mai.
        Impronta di testa: <code>${esc((led.head || '').slice(0, 24))}…</code>
        <br>Annotala ogni tanto fuori dal computer: e' l'unico modo di accorgersi
        anche di chi avesse la chiave.</div>
      <table style="width:100%;border-collapse:collapse;font-size:12px">
      ${led.rows.map(r => `<tr style="border-top:1px solid #1e293b">
        <td style="padding:4px 6px;color:#64748b">${r.seq || '?'}</td>
        <td style="color:#64748b">${r.at ? clock(r.at) : ''}</td>
        <td>${r.actor === 'operatore'
              ? '<span class="chip" style="background:#0b2a3a;color:#7dd3fc">tu</span>'
              : `<span class="chip" style="background:#2a1f0b;color:#fbbf24">${esc(r.actorName || 'agente')}</span>`
            }${r.model ? `<span style="color:#64748b;font-size:11px"> ${esc(r.provider)}/${esc(r.model)}</span>` : ''}</td>
        <td>${esc(r.action || '')}</td>
        <td style="color:${(r.outcome === 'rifiutato' || r.outcome === 'negato' || r.outcome === 'sospetta') ? '#ef4444' : '#38bdf8'}">${esc(r.outcome || '')}</td>
        <td style="color:#94a3b8">${esc((r.detail || '').slice(0, 60))}</td></tr>`).join('')}
      </table>`;
  } else if (panelTab === 'utenti') {
    body = `
      <div class="row" style="gap:6px;margin-bottom:10px;flex-wrap:wrap">
        <input id="newUsername" placeholder="nome utente" style="flex:1;min-width:140px">
        <input id="newPassword" type="password" placeholder="password" style="flex:1;min-width:140px">
        <select id="newRole"><option value="operator">operatore</option><option value="admin">amministratore</option></select>
        <button class="primary" id="addUserBtn">aggiungi</button>
      </div>
      ${data.users.length ? data.users.map(u => `
        <div class="row" style="border-top:1px solid #1e293b;padding:6px 0;align-items:center">
          <div style="flex:1"><b>${esc(u.username)}</b>
            <span class="chip" style="background:${u.role === 'admin' ? '#2a1f0b' : '#0b2a3a'};color:${u.role === 'admin' ? '#fbbf24' : '#7dd3fc'}">${u.role === 'admin' ? 'amministratore' : 'operatore'}</span></div>
          <span style="font-size:11px;color:#64748b">${clock(u.createdAt)}</span>
          ${u.username !== ((data.me || {}).username) ? `<button class="ghost" data-deluser="${u.id}">elimina</button>` : ''}
        </div>`).join('') : '<div class="void">Nessun utente.</div>'}
      <div style="font-size:11px;color:#64748b;margin-top:10px">Chi entra con nome utente e password vede solo i suoi agenti, le sue stanze e i suoi prompt. L'amministratore vede e comanda tutto.</div>`;
  } else if (panelTab === 'valutazione') {
    const [ds, evs] = await Promise.all([
      api('GET', '/api/eval-datasets'), api('GET', '/api/evaluations')]);
    const agents = data.agents || [];
    const dsOptions = ds.datasets.map(d => `<option value="${d.id}">${esc(d.name)}</option>`).join('');
    const judgeOptions = agents.map(a => `<option value="${a.id}">${esc(a.name)}</option>`).join('');
    body = `
      <div style="font-size:12px;color:#94a3b8;margin-bottom:8px">
        Gli stessi compiti, piu' modelli, con un voto: un giudice (un agente) da'
        un punteggio a ogni risposta, e tu puoi correggerlo a mano.</div>
      <h3 style="margin:12px 0 6px">Nuovo dataset</h3>
      <div class="field"><label>nome</label><input id="evName" placeholder="es. supporto clienti"></div>
      <div class="field"><label>rubrica — come giudicare</label><input id="evCriteria" placeholder="es. risposta cortese, corretta e completa"></div>
      <div class="field"><label>compiti — uno per riga</label><textarea id="evTasks" style="min-height:80px"></textarea></div>
      <button class="primary" id="evSave">salva dataset</button>
      <h3 style="margin:16px 0 6px">Dataset salvati</h3>
      ${ds.datasets.length ? ds.datasets.map(d => `<div class="row" style="border-top:1px solid #1e293b;padding:6px 0;align-items:center">
        <div style="flex:1"><b>${esc(d.name)}</b> <span class="chip">${num(d.tasks.length)} compiti</span>
          ${d.criteria ? `<div style="font-size:11px;color:#64748b">${esc(d.criteria)}</div>` : ''}</div>
        <button class="ghost" data-evdel="${d.id}">elimina</button></div>`).join('')
        : '<div class="void">Nessun dataset salvato.</div>'}
      <h3 style="margin:16px 0 6px">Avvia una prova</h3>
      <div class="field"><label>dataset</label><select id="evDataset"><option value="">nessuno — usa valutazione.jsonl</option>${dsOptions}</select></div>
      <div class="field"><label>agenti da mettere alla prova</label>
        <div>${agents.map(a => `<label class="chip" style="cursor:pointer;display:inline-block;margin:2px"><input type="checkbox" value="${a.id}" data-eva="${a.id}" ${a.enabled === false ? 'disabled' : ''}> ${esc(a.name)}</label>`).join('')}</div></div>
      <div class="field"><label>giudice (facoltativo)</label><select id="evJudge"><option value="">nessuno — solo costi e tempi</option>${judgeOptions}</select></div>
      <button class="primary" id="evRun">avvia prova</button>
      <h3 style="margin:16px 0 6px">Prove fatte</h3>
      ${evs.evaluations.length ? evs.evaluations.slice(0, 6).map(ev => `
        <div class="row" style="border-top:1px solid #1e293b;padding:6px 0;align-items:center">
          <div style="flex:1"><b>${num(ev.tasks)} compiti</b> <span class="chip">${esc(ev.state)}</span>
            <span style="font-size:11px;color:#64748b">${esc((ev.agents || []).join(', '))}</span></div>
          <button class="ghost" data-evshow="${ev.id}">apri</button></div>`).join('')
        : '<div class="void">Nessuna prova ancora.</div>'}`;
  } else if (panelTab === 'tracce') {
    const tr = await api('GET', '/api/traces');
    body = `<div style="font-size:12px;color:#94a3b8;margin-bottom:8px">
        Ogni turno lascia una traccia: la chiamata al modello, gli strumenti
        che ha usato, quanto e' costato e quanto ci ha messo.</div>
      ${tr.traces.length ? tr.traces.map(t => `
        <div class="row" style="border-top:1px solid #1e293b;padding:6px 0;align-items:center">
          <div style="flex:1"><b>${esc(t.agentName || t.name || '')}</b>
            <span class="chip">${num(t.spans)} span</span>
            <span style="font-size:11px;color:#64748b">${esc((t.input || '').slice(0, 60))}</span></div>
          <span style="font-size:11px;color:#94a3b8">${t.ms ? num(t.ms) + ' ms' : ''}${t.costUsd ? ' · $' + Number(t.costUsd).toFixed(4) : ''}</span>
          <button class="ghost" data-trace="${t.id}">apri</button></div>`).join('')
        : '<div class="void">Nessuna traccia ancora: fai parlare un agente.</div>'}`;
  } else if (panelTab === 'metrica') {
    const m = await api('GET', '/api/metrics');
    const arenaData = await api('GET', '/api/arena');
    state.arena = arenaData.ratings || state.arena || [];
    const bar = (label, value, max, shown) => {
      const width = max > 0 ? Math.min(100, Math.round(value / max * 100)) : 0;
      return `<div class="row" style="align-items:center;gap:8px;margin:3px 0">
        <span style="width:170px;font-size:11px;color:#94a3b8;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(label)}</span>
        <div style="flex:1;background:#0b1220;border-radius:4px;height:12px"><div style="width:${width}%;height:12px;background:#38bdf8;border-radius:4px"></div></div>
        <span style="font-size:11px;color:#f8fafc;width:100px;text-align:right">${shown}</span></div>`;
    };
    const s = m.summary || {};
    const maxDay = Math.max(1, ...m.byDay.map(d => d.costUsd));
    const maxModel = Math.max(1, ...m.byModel.map(d => d.costUsd));
    const err = m.errors || {};
    body = `
      <div class="row" style="gap:8px;margin-bottom:10px;flex-wrap:wrap">
        <div class="chip">risposte: <b>${num(s.replies)}</b></div>
        <div class="chip">costo: <b>$${(s.costUsd || 0).toFixed(4)}</b></div>
        <div class="chip">latenza media: <b>${num(s.msAvg)} ms</b></div>
        <div class="chip">voto medio: <b>${m.qualityAvg != null ? m.qualityAvg : '—'}</b></div>
        <div class="chip" style="background:${err.rate > 0 ? '#2a0f14' : ''};color:${err.rate > 0 ? '#ef4444' : ''}">errori modello: <b>${(err.rate * 100).toFixed(1)}%</b></div>
      </div>
      <h3 style="margin:12px 0 6px">Costo per giorno</h3>
      ${m.byDay.length ? m.byDay.map(d => bar(d.day, d.costUsd, maxDay, '$' + Number(d.costUsd).toFixed(4))).join('') : '<div class="void">ancora niente.</div>'}
      <h3 style="margin:14px 0 6px">Costo per modello</h3>
      ${m.byModel.length ? m.byModel.map(d => bar((d.provider ? d.provider + '/' : '') + (d.model || '?'), d.costUsd, maxModel, '$' + Number(d.costUsd).toFixed(4))).join('') : '<div class="void">ancora niente.</div>'}
      <h3 style="margin:14px 0 6px">Qualita' (voto del giudice, 0-10)</h3>
      ${m.quality.length ? m.quality.map(q => bar(q.agent, q.scoreAvg, 10, Number(q.scoreAvg).toFixed(2) + ' / 10')).join('') : '<div class="void">Nessuna prova ancora: avvia una «valutazione».</div>'}
      <h3 style="margin:14px 0 6px">Arena — agenti (Elo)</h3>
      ${arenaHtml()}
      <h3 style="margin:14px 0 6px">Arena — modelli (Elo)</h3>
      ${arenaModelsHtml()}`;
  } else {
    body = data.proposals.length ? data.proposals.map(pr => `
      <div style="border-top:1px solid #1e293b;padding:8px 0">
        <div class="row"><b>${esc(pr.path)}</b><span class="chip">${esc(pr.state)}</span>
          <span style="font-size:11px;color:#64748b">${esc(pr.agentName)}</span>
          <span class="spacer"></span>
          ${pr.state === 'proposta' ? `<button class="primary" data-apply="${pr.id}">applica</button>` : ''}
          ${pr.state === 'applicata' ? `<button class="ghost" data-undo="${pr.id}">annulla</button>` : ''}</div>
        ${pr.why ? `<div style="font-size:11px;color:#94a3b8">${esc(pr.why)}</div>` : ''}
        <pre style="font-size:11px;background:#0b1220;padding:8px;border-radius:6px;overflow:auto;max-height:220px">${esc(pr.diff || '')}</pre>
      </div>`).join('') : '<div class="void">Nessuna proposta di modifica.</div>';
  }

  openModal(`<h3>Pannello di controllo</h3>
    <div style="font-size:11px;color:#64748b;margin-top:2px">connesso come <b>${esc((data.me && data.me.username) || 'admin')}</b>${data.me && data.me.role === 'admin' ? ' · amministratore' : ''}</div><div class="pannelloComune">${brake}${waiting}</div>${tabBar}
    <div style="max-height:52vh;overflow:auto">${body}</div>
    <div class="row" style="margin-top:10px"><span class="spacer"></span>
      <button class="ghost" onclick="closeModal()">chiudi</button></div>`);
  $('sheet').scrollTop = scroll;

  $('brakeBtn').onclick = async () => {
    await api('POST', '/api/settings', {key: 'pausa', value: !data.paused});
    controlPanel(true);
  };
  for (const b of document.querySelectorAll('[data-tab]'))
    b.onclick = () => { panelTab = b.dataset.tab; controlPanel(false); };
  if ($('evSave')) $('evSave').onclick = async () => {
    const name = $('evName').value.trim();
    const criteria = $('evCriteria').value.trim();
    const tasks = $('evTasks').value.split('\n').map(s => s.trim()).filter(Boolean);
    if (!name || !tasks.length) { alert('servono nome e almeno un compito'); return; }
    const out = await api('POST', '/api/eval-datasets', {name, criteria, tasks});
    if (out.error) alert(out.error);
    controlPanel(true);
  };
  for (const b of document.querySelectorAll('[data-evdel]'))
    b.onclick = async () => { await api('DELETE', '/api/eval-datasets/' + b.dataset.evdel); controlPanel(true); };
  if ($('evRun')) $('evRun').onclick = async () => {
    const agentIds = [...document.querySelectorAll('[data-eva]:checked')].map(x => x.value);
    if (!agentIds.length) { alert('scegli almeno un agente'); return; }
    const datasetId = $('evDataset').value || undefined;
    const judgeId = $('evJudge').value || undefined;
    const out = await api('POST', '/api/evaluations', {agentIds, datasetId, judgeId});
    if (out.error) { alert(out.error); return; }
    alert('prova avviata: ' + out.evaluationId);
    controlPanel(true);
  };
  for (const b of document.querySelectorAll('[data-evshow]'))
    b.onclick = () => showEval(b.dataset.evshow);
  for (const b of document.querySelectorAll('[data-trace]'))
    b.onclick = () => showTrace(b.dataset.trace);
  if ($('addUserBtn')) $('addUserBtn').onclick = async () => {
    const username = $('newUsername').value.trim();
    const password = $('newPassword').value;
    const role = $('newRole').value;
    if (!username || !password) { alert('servono nome utente e password'); return; }
    const out = await api('POST', '/api/users', {username, password, role});
    if (out.error) alert(out.error);
    controlPanel(true);
  };
  for (const b of document.querySelectorAll('[data-deluser]'))
    b.onclick = async () => {
      const out = await api('DELETE', '/api/users/' + b.dataset.deluser, {});
      if (out.error) alert(out.error);
      controlPanel(true);
    };
  for (const b of document.querySelectorAll('[data-yes]'))
    b.onclick = async () => { await api('POST', '/api/approvals/' + b.dataset.yes, {approved: true}); controlPanel(true); };
  for (const b of document.querySelectorAll('[data-no]'))
    b.onclick = async () => { await api('POST', '/api/approvals/' + b.dataset.no, {approved: false}); controlPanel(true); };
  for (const b of document.querySelectorAll('[data-flag]'))
    b.onclick = async () => {
      const row = data.settings.find(r => r.key === b.dataset.flag);
      await api('POST', '/api/settings', {key: b.dataset.flag, value: !row.value});
      controlPanel(true);
    };
  for (const input of document.querySelectorAll('[data-txt]'))
    input.onchange = async () => {
      await api('POST', '/api/settings', {key: input.dataset.txt, value: input.value.trim()});
      controlPanel(true);
    };
  for (const input of document.querySelectorAll('[data-num]'))
    input.onchange = async () => {
      await api('POST', '/api/settings', {key: input.dataset.num, value: Number(input.value)});
      controlPanel(true);
    };
  for (const holder of document.querySelectorAll('[data-cap]')) {
    const seg = segment(holder.dataset.state, async (v) => {
      await api('POST', '/api/permissions', {key: holder.dataset.cap, state: v});
      controlPanel(true);
    }, Number(holder.dataset.danger));
    holder.innerHTML = seg.html; seg.bind(holder);
  }
  for (const holder of document.querySelectorAll('[data-agentcap]')) {
    const seg = segment(holder.dataset.state, async (v) => {
      await api('POST', '/api/permissions', {key: holder.dataset.agentcap, state: v, agent: panelAgent});
      controlPanel(true);
    }, Number(holder.dataset.danger));
    holder.innerHTML = seg.html +
      `<button class="ghost" style="margin-left:6px" data-clear="${holder.dataset.agentcap}">come il generale</button>`;
    seg.bind(holder);
    holder.querySelector('[data-clear]').onclick = async () => {
      await api('POST', '/api/permissions', {key: holder.dataset.agentcap, state: null, agent: panelAgent});
      controlPanel(true);
    };
  }
  if ($('panelWho')) $('panelWho').onchange = () => { panelAgent = $('panelWho').value; controlPanel(false); };
  if ($('dsGo')) $('dsGo').onclick = async () => {
    $('dsGo').textContent = 'esporto...';
    const out = await api('POST', '/api/dataset/export', {});
    $('dsOut').innerHTML = `<div style="font-size:12px;margin-bottom:8px">
      ${Object.entries(out.counts).map(([k, v]) => `<span class="chip">${esc(k)}: <b>${num(v)}</b></span>`).join(' ')}
      ${Object.keys(out.sources || {}).length ? '<div style="font-size:11px;color:#64748b;margin-top:4px">da: '
        + Object.entries(out.sources).map(([k, v]) => `${esc(k)} (${num(v)})`).join(' · ') + '</div>' : ''}</div>`;
    controlPanel(true);
  };
  for (const b of document.querySelectorAll('[data-apply]'))
    b.onclick = async () => {
      b.textContent = 'provo i test...';
      const out = await api('POST', `/api/proposals/${b.dataset.apply}/apply`, {});
      if (out.error) alert(out.error);
      else if (!out.applied) alert('Non applicata: i test non passavano. Il file e\' tornato com\'era.');
      controlPanel(true);
    };
  for (const b of document.querySelectorAll('[data-undo]'))
    b.onclick = async () => { await api('POST', `/api/proposals/${b.dataset.undo}/rollback`, {}); controlPanel(true); };
}

// --------------------------------------------------------------- modal

function openModal(html) {
  confrontoAperto = null;
  $('sheet').innerHTML = html;
  if (modoPagina()) return;
  $('modal').classList.remove('hidden');
}
function closeModal() {
  if (term) disposeTerminal();
  if (modoPagina()) { confrontoAperto = null; indietro(); return; }
  confrontoAperto = null; $('modal').classList.add('hidden');
}
$('modal').onclick = (e) => { if (e.target === $('modal')) closeModal(); };

// ------------------------------------------------------------- terminale

let term = null;
let termSocket = null;

function disposeTerminal() {
  if (termSocket) { try { termSocket.close(); } catch (_e) {} termSocket = null; }
  if (term) { try { term.dispose(); } catch (_e) {} term = null; }
}

function terminalPanel() {
  openModal(`<h3>Terminale</h3>
    <div style="font-size:11px;color:#64748b;margin-bottom:8px">Una shell vera, dentro la plancia. Chiudi per interrompere il processo.</div>
    <div id="termBox" style="height:60vh;background:#02050A;border:1px solid var(--line);border-radius:8px;padding:8px"></div>
    <div class="row" style="margin-top:10px"><span class="spacer"></span><button class="ghost" id="termClose">chiudi</button></div>`);
  $('termClose').onclick = () => closeModal();
  if (typeof Terminal === 'undefined') {
    $('termBox').innerHTML = '<div class="void">xterm.js non caricato.</div>';
    return;
  }
  term = new Terminal({ cursorBlink: true, fontSize: 13,
                        fontFamily: 'JetBrains Mono, monospace',
                        theme: { background: '#02050A', foreground: '#e2e8f0', cursor: '#38bdf8' } });
  const fit = new FitAddon.FitAddon();
  term.loadAddon(fit);
  term.open($('termBox'));
  try { fit.fit(); } catch (_e) {}
  const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
  const url = proto + '//' + location.host + '/terminal?token=' + encodeURIComponent(TOKEN) +
              '&cols=' + term.cols + '&rows=' + term.rows;
  termSocket = new WebSocket(url);
  termSocket.binaryType = 'arraybuffer';
  term.onData((d) => { if (termSocket && termSocket.readyState === 1) termSocket.send(d); });
  term.onResize(({ cols, rows }) => {
    if (termSocket && termSocket.readyState === 1) {
      termSocket.send(JSON.stringify({ type: 'resize', cols, rows }));
    }
  });
  termSocket.onmessage = (ev) => {
    if (typeof ev.data === 'string') {
      try {
        const control = JSON.parse(ev.data);
        if (control.type === 'exit') term.write('\r\n\u001b[90m[processo terminato]\u001b[0m\r\n');
      } catch (_e) {}
      return;
    }
    term.write(new Uint8Array(ev.data));
  };
  termSocket.onclose = () => { termSocket = null; };
  termSocket.onerror = () => { term.write('\r\n\u001b[90m[connessione al terminale persa]\u001b[0m\r\n'); };
  term.focus();
}

// ------------------------------------------------------- multi-select a chip
// Un campo che raccoglie tag: quelli scelti compaiono come chip toglibili, i
// suggerimenti si aggiungono con un clic, e si puo' sempre scriverne uno libero
// premendo Invio. Restituisce {get, set} per leggere/scrivere la lista.
function chipField(container, suggestions, initial, placeholder) {
  container.innerHTML = `
    <div class="chipfield">
      <div class="cfList"></div>
      <input type="text" class="cfInput" placeholder="${esc(placeholder || 'aggiungi e premi Invio')}">
      <div class="cfSug">${(suggestions || []).map(s => `<button type="button" class="cfChip" data-sug="${esc(s)}">${esc(s)}</button>`).join('')}</div>
    </div>`;
  const values = [];
  const list = container.querySelector('.cfList');
  const input = container.querySelector('.cfInput');
  function render() {
    list.innerHTML = values.map(v =>
      `<span class="chip"><span>${esc(v)}</span><button type="button" class="via" data-rm="${esc(v)}">×</button></span>`).join('');
    list.querySelectorAll('[data-rm]').forEach(b => b.onclick = () => {
      const at = values.indexOf(b.dataset.rm);
      if (at >= 0) { values.splice(at, 1); render(); }
    });
  }
  function add(v) {
    v = String(v == null ? '' : v).trim();
    if (!v || values.includes(v)) return;
    values.push(v); render(); input.value = '';
  }
  container.querySelectorAll('[data-sug]').forEach(b => b.onclick = () => add(b.dataset.sug));
  input.onkeydown = (ev) => { if (ev.key === 'Enter') { ev.preventDefault(); add(input.value); } };
  for (const v of (initial || [])) if (v) values.push(v);
  render();
  return {
    get: () => [...values],
    set: (vals) => { values.length = 0; for (const v of (vals || [])) if (v) values.push(v); render(); },
  };
}

function agentForm() {
  const providerOpts = providerList();
  const ricette = (options.recipes || []).map(r => `
    <button type="button" class="ricetta" data-recipe="${esc(r.key)}">
      <div class="nm">${esc(r.name)}</div>
      <div class="rl">${esc(r.role)}</div>
      <div class="cp">${(r.capabilities || []).map(c => `<span>#${esc(c)}</span>`).join('')}</div>
    </button>`).join('');
  openModal(`<h3>Nuovo agente</h3>
    ${ricette ? `<div style="font-size:11px;color:#64748b;margin-bottom:8px">Parti da una ricetta (poi la rifinisci) oppure da zero.</div>
      <div class="ricette">${ricette}</div>` : ''}
    <div class="field"><label>nome</label><input type="text" id="nName" placeholder="es. Ada"></div>
    <div class="field"><label>come lo raggiungo</label>
      <select id="nKind">
        <option value="api">API di un servizio</option>
        <option value="terminal">comando da terminale</option>
        <option value="browser">sessione browser gia' connessa</option>
      </select></div>
    <div id="kindBox"></div>
    <div class="field"><label>ruolo</label><input type="text" id="nRole" placeholder="es. rivede il codice e trova i buchi"></div>
    <div class="field"><label>capacita'</label><div id="nCapsBox"></div></div>
    <div class="field"><label>istruzioni permanenti</label><textarea id="nInstr" placeholder="Come deve comportarsi, sempre."></textarea></div>
    <div class="avanzate">
      <label class="testa" id="avzTesta"><span class="chev">▸</span> avanzate</label>
      <div class="collapse" id="avzBox"></div>
    </div>
    <div class="row"><button class="primary" id="createAgent">crea</button>
      <button class="ghost" onclick="closeModal()">annulla</button>
      <span class="spacer"></span><span id="formHint" class="warn"></span></div>`);

  const box = $('kindBox');
  const caps = chipField($('nCapsBox'), options.capabilitySuggestions || [], [], 'es. analisi, python…');

  function credOptions(pid) {
    const wanted = pid ? state.credentials.filter(c => c.provider === pid) : state.credentials;
    return wanted.map(c => `<option value="${c.id}">${esc(c.label || c.provider)} ${esc(c.hint)}</option>`).join('');
  }
  function renderKind() {
    const kind = $('nKind').value;
    if (kind === 'api') {
      box.innerHTML = `
        <div class="field"><label>servizio</label><select id="nProvider">
          ${providerOpts.map(p => `<option value="${p.id}">${esc(p.label)}</option>`).join('')}
        </select></div>
        <div class="field"><label>chiave</label><select id="nCred"><option value="">nessuna</option></select>
          <div style="font-size:11px;color:#64748b;margin-top:4px">Le chiavi si aggiungono col pulsante «chiavi». Protezione: ${esc(state.protection)}.</div></div>
        <div class="field"><label>modello</label>
          <select id="nModel"><option value="">scegli…</option></select>
          <input type="text" id="nModelCustom" placeholder="nome esatto del modello" style="display:none;margin-top:6px"></div>
        <div class="field"><label>endpoint (vuoto = predefinito)</label><input type="text" id="nBase" placeholder="https://..."></div>`;
      $('nProvider').onchange = () => { fillCred(); fillModels(); };
      $('nModel').onchange = () => { $('nModelCustom').style.display = $('nModel').value === '__custom__' ? '' : 'none'; };
      fillCred();
      fillModels();
    } else if (kind === 'terminal') {
      box.innerHTML = `
        <div class="field"><label>comando</label><input type="text" id="nCommand" placeholder="claude -p --output-format stream-json --verbose">
          <div style="font-size:11px;color:#64748b;margin-top:4px">Il testo del messaggio arriva sullo standard input. Usa {prompt} negli argomenti se il programma lo vuole come parametro.</div></div>
        <div class="field"><label>cartella di lavoro</label><input type="text" id="nCwd" placeholder="C:\\Users\\..."></div>
        <div class="field"><label style="display:flex;gap:6px;align-items:center"><input type="checkbox" id="nStreamJson"> l'output e' stream-json (Claude Code)</label></div>`;
    } else {
      box.innerHTML = `
        <div class="field"><label>indirizzo della chat</label><input type="text" id="bUrl" placeholder="https://claude.ai/new"></div>
        <div class="field"><label>cartella profilo del browser (dove sei gia' connesso)</label><input type="text" id="bProfile" placeholder="C:\\Users\\...\\AgentHubProfile"></div>
        <div class="field"><label>selettore della casella di testo</label><input type="text" id="bInput" placeholder="div[contenteditable=true]"></div>
        <div class="field"><label>selettore delle risposte</label><input type="text" id="bReply" placeholder=".font-claude-message"></div>
        <div class="warn" style="margin-bottom:8px">Serve Playwright (pip install playwright, poi playwright install chromium). E' la strada piu' fragile: se il sito cambia, i selettori vanno rifatti.</div>`;
    }
    renderAvz();
  }
  function fillCred() {
    $('nCred').innerHTML = '<option value="">nessuna</option>' + credOptions($('nProvider').value);
  }

  async function fillModels() {
    const pid = $('nProvider').value;
    let models = providerModels(pid);
    if (pid === 'ollama') {
      const res = await fetch('/api/models?provider=ollama', {headers: {'X-Hub-Token': TOKEN}}).then(r => r.json());
      models = res.models || [];
    }
    const p = providerById(pid);
    if (p && p.baseUrl && !$('nBase').value) $('nBase').value = p.baseUrl;
    $('nModel').innerHTML = '<option value="">scegli…</option>'
      + models.map(m => `<option value="${esc(m)}">${esc(m)}</option>`).join('')
      + '<option value="__custom__">altro (scrivilo tu)</option>';
    if (models.length === 1) $('nModel').value = models[0];
  }
  function renderAvz() {
    const kind = $('nKind').value;
    const params = (options.agentParams || {})[kind] || [];
    if (!params.length) {
      $('avzBox').innerHTML = '<div class="void" style="padding:4px">Nessun parametro avanzato per questo tipo.</div>';
      return;
    }
    $('avzBox').innerHTML = params.map(p => {
      if (p.type === 'select') {
        return `<div class="field"><label>${esc(p.label)}</label>
          <select id="avz_${esc(p.key)}">${(p.options || []).map(o => `<option value="${esc(o.value)}">${esc(o.label)}</option>`).join('')}</select>
          <div style="font-size:11px;color:#64748b;margin-top:3px">${esc(p.help)}</div></div>`;
      }
      return `<div class="field"><label>${esc(p.label)}</label>
        <input type="number" id="avz_${esc(p.key)}" placeholder="${esc(p.placeholder || '')}">
        <div style="font-size:11px;color:#64748b;margin-top:3px">${esc(p.help)}</div></div>`;
    }).join('');
  }

  function collectAvz(kind) {
    const params = {};
    for (const p of ((options.agentParams || {})[kind] || [])) {
      const el = $('avz_' + p.key);
      if (!el || el.value === '') continue;
      if (p.type === 'number') { const n = Number(el.value); if (!Number.isNaN(n)) params[p.key] = n; }
      else params[p.key] = el.value;
    }
    return params;
  }

  // Una ricetta precompila nome, ruolo, capacita' e istruzioni: resta tutto
  // modificabile, la ricetta e' solo un punto di partenza.
  for (const b of $('sheet').querySelectorAll('[data-recipe]')) {
    b.onclick = () => {
      const r = (options.recipes || []).find(x => x.key === b.dataset.recipe);
      if (!r) return;
      $('nName').value = r.name || '';
      $('nRole').value = r.role || '';
      caps.set(r.capabilities || []);
      $('nInstr').value = r.instructions || '';
      $('sheet').querySelectorAll('.ricetta').forEach(x => x.classList.toggle('on', x === b));
    };
  }

  $('nKind').onchange = renderKind;
  $('avzTesta').onclick = () => {
    const aperto = $('avzBox').classList.toggle('aperto');
    $('avzTesta').querySelector('.chev').textContent = aperto ? '▾' : '▸';
  };
  // In modalita' esperto le «avanzate» partono gia' aperte.
  if (document.body.classList.contains('esperto')) {
    $('avzBox').classList.add('aperto');
    $('avzTesta').querySelector('.chev').textContent = '▾';
  }
  renderKind();

  $('createAgent').onclick = async () => {
    const kind = $('nKind').value;
    const payload = {
      name: $('nName').value.trim(), kind,
      role: $('nRole').value.trim(),
      capabilities: caps.get(),
      instructions: $('nInstr').value,
      params: collectAvz(kind),
    };
    if (!payload.name) { $('formHint').textContent = 'manca il nome'; return; }
    if (kind === 'api') {
      payload.provider = $('nProvider').value;
      payload.credentialId = $('nCred').value;
      const chosen = $('nModel').value;
      payload.model = chosen === '__custom__' ? $('nModelCustom').value.trim() : chosen;
      payload.baseUrl = $('nBase').value.trim();
    } else if (kind === 'terminal') {
      payload.params = {...payload.params, command: $('nCommand').value.trim(), cwd: $('nCwd').value.trim(),
                        streamJson: $('nStreamJson').checked};
      if (!payload.params.command) { $('formHint').textContent = 'manca il comando'; return; }
    } else {
      payload.params = {...payload.params, url: $('bUrl').value.trim(), profileDir: $('bProfile').value.trim(),
                        inputSelector: $('bInput').value.trim(), replySelector: $('bReply').value.trim()};
    }
    const res = await api('POST', '/api/agents', payload);
    if (res.agent) { closeModal(); select('agent', res.agent.id); }
  };
}
function keyForm() {
  openModal(`<h3>Chiavi dei servizi</h3>
    <div class="field"><label>servizio</label><select id="kProvider">
      ${providerList().filter(p => p.needsKey).map(p => `<option value="${p.id}">${esc(p.label)}</option>`).join('')}
    </select></div>
    <div class="field"><label>etichetta</label><input type="text" id="kLabel" placeholder="es. account personale"></div>
    <div class="field"><label>chiave</label><input type="password" id="kSecret" placeholder="sk-..."></div>
    <div class="field"><label>endpoint (solo per servizi non standard)</label><input type="text" id="kBase"></div>
    <div class="row"><button class="primary" id="addKey">salva</button>
      <button class="ghost" onclick="closeModal()">chiudi</button></div>
    <div style="font-size:11px;color:#64748b;margin:10px 0">Protezione in uso: ${esc(state.protection)}. La chiave non torna mai indietro dal server: la pagina ne vede solo le ultime cifre.</div>
    <h3 style="margin-top:14px">Gia' salvate</h3>
    ${state.credentials.length ? state.credentials.map(c => `<div class="row" style="margin-bottom:6px">
      <span class="chip">${esc(c.provider)}</span><span>${esc(c.label)}</span>
      <span style="color:#64748b">${esc(c.hint)}</span><span class="spacer"></span>
      <button class="danger" data-del="${c.id}">togli</button></div>`).join('')
      : '<div class="void" style="padding:6px">nessuna</div>'}`);
  $('addKey').onclick = async () => {
    const secret = $('kSecret').value.trim();
    if (!secret) return;
    await api('POST', '/api/credentials', {provider: $('kProvider').value,
      label: $('kLabel').value.trim(), secret, baseUrl: $('kBase').value.trim()});
    keyForm();
  };
  for (const b of $('sheet').querySelectorAll('[data-del]')) {
    b.onclick = async () => { await api('DELETE', '/api/credentials/' + b.dataset.del); keyForm(); };
  }
}

async function apiKeysPanel() {
  const data = await api('GET', '/api/keys');
  const rows = (data.keys || []).map(k => `
    <div class="knowRow">
      <div class="row"><b>${esc(k.name || 'senza nome')}</b>
        <span class="chip" style="font-size:10px">${esc((k.scopes || []).join(', '))}</span>
        <span class="spacer"></span>
        <button class="danger" data-kdel="${k.id}">togli</button></div>
      ${k.lastUsed ? `<div style="font-size:11px;color:#64748b">usata ${clock(k.lastUsed)}</div>` : ''}
    </div>`).join('');
  openModal(`<h3>Chiavi API</h3>
    <div style="font-size:11px;color:#64748b;margin-bottom:10px">Chiavi per accedere all'API senza la password: una per servizio. Lo scope «read» rende la chiave di sola lettura.</div>
    ${rows || '<div class="void">Nessuna chiave.</div>'}
    <div style="margin-top:14px;border-top:1px solid var(--line);padding-top:12px">
      <div class="field"><label>nome</label><input type="text" id="kName" placeholder="es. bot di notifica"></div>
      <div class="field"><label>scope</label><select id="kScopes"><option value="all">tutto</option><option value="read">sola lettura</option></select></div>
      <div class="row"><button class="primary" id="kCreate">crea</button>
        <span class="spacer"></span><button class="ghost" onclick="closeModal()">chiudi</button></div>
      <div id="kOut" style="margin-top:8px"></div>
    </div>`);
  $('kCreate').onclick = async () => {
    const out = await api('POST', '/api/keys', {name: $('kName').value, scopes: [$('kScopes').value]});
    if (out.key && out.key.token) {
      // L'elenco si ridisegna, poi il token torna sotto: non sparisce prima che lo copi.
      await apiKeysPanel();
      $('kOut').innerHTML = `<div class="knowHit"><div style="font-size:11px;color:#64748b">Copia ora il token: non lo rivedrai.</div>
        <div class="knowText" id="kToken" style="user-select:all">${esc(out.key.token)}</div>
        <button class="ghost" id="kCopy" style="margin-top:6px">copia</button></div>`;
      $('kCopy').onclick = async () => {
        try { await navigator.clipboard.writeText(out.key.token); $('kCopy').textContent = 'copiato'; }
        catch (e) { getSelection().selectAllChildren($('kToken')); $('kCopy').textContent = 'selezionato: premi Ctrl+C'; }
      };
    }
  };
  for (const b of $('sheet').querySelectorAll('[data-kdel]')) {
    b.onclick = async () => { await api('DELETE', '/api/keys/' + b.dataset.kdel); apiKeysPanel(); };
  }
}

async function exportPanel() {
  openModal(`<h3>Esporta conversazioni</h3>
    <div style="font-size:11px;color:#64748b;margin-bottom:10px">Tutte le conversazioni (o una sola) in un file. I segreti vengono ripuliti prima di uscire.</div>
    <div class="field"><label>formato</label><select id="expFormat"><option value="csv">CSV (foglio di calcolo)</option><option value="json">JSON</option></select></div>
    <div class="field"><label>thread (facoltativo)</label><input type="text" id="expThread" placeholder="agent:<id> o room:<id>, vuoto = tutto"></div>
    <div class="row"><button class="primary" id="expRun">esporta</button>
      <span class="spacer"></span><button class="ghost" onclick="closeModal()">chiudi</button></div>`);
  $('expRun').onclick = async () => {
    const out = await api('POST', '/api/export', {format: $('expFormat').value, thread: $('expThread').value.trim()});
    if (out.error) { alert(out.error); return; }
    const blob = new Blob([out.content], {type: out.format === 'csv' ? 'text/csv' : 'application/json'});
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = out.filename;
    a.click();
    URL.revokeObjectURL(a.href);
  };
}

async function micListen() {
  $('micBtn').disabled = true;
  try {
    const out = await api('POST', '/api/stt', {timeout: 8});
    if (out && out.error) { alert(out.error); return; }
    if (out && out.text) $('msg').value = ($('msg').value ? $('msg').value + ' ' : '') + out.text;
  } finally {
    $('micBtn').disabled = false;
  }
}

function roomForm() {
  openModal(`<h3>Nuova stanza</h3>
    <div class="field"><label>nome</label><input type="text" id="sName" placeholder="es. Riesame del progetto"></div>
    <div class="field"><label>argomento</label><textarea id="sTopic" placeholder="Di cosa devono discutere"></textarea></div>
    <div class="field"><label>come si parla</label>
      <select id="sMode">
        <option value="manual">manuale — parlano quando lo dico io</option>
        <option value="round">a turno — uno dopo l'altro</option>
        <option value="auto">automatica — decide chi ha qualcosa da dire</option>
      </select></div>
    <div class="field"><label>chi entra</label>
      ${state.agents.map(a => `<label style="display:flex;gap:7px;align-items:center;margin-bottom:5px;font-size:12px">
        <input type="checkbox" class="sm" value="${a.id}"> ${esc(a.name)}
        <span style="color:#64748b">${esc(a.role || a.model || a.kind)}</span></label>`).join('')
        || '<div class="void" style="padding:4px">crea prima qualche agente</div>'}</div>
    <div class="row"><button class="primary" id="createRoom">crea</button>
      <button class="ghost" onclick="closeModal()">annulla</button></div>`);
  $('createRoom').onclick = async () => {
    const res = await api('POST', '/api/rooms', {
      name: $('sName').value.trim() || 'stanza', topic: $('sTopic').value.trim(),
      mode: $('sMode').value,
      members: [...document.querySelectorAll('.sm:checked')].map(c => c.value)});
    if (res.room) { closeModal(); select('room', res.room.id); }
  };
}

// -------------------------------------------------------------- azioni

async function select(kind, id) {
  if (paginaCorrente && paginaCorrente !== 'conv/chat') vai('conv', 'chat');
  selected = {kind, id};
  localStorage.setItem('hub.sel', JSON.stringify(selected));
  const res = await fetch('/api/messages?thread=' + encodeURIComponent(threadId()),
    {headers: {'X-Hub-Token': TOKEN}}).then(r => r.json());
  messages = res.messages || [];
  renderAll(true);
}

// ------------------------------------------------------------ allegati
//
// Un'immagine viaggia come immagine verso i modelli che sanno riceverla; un
// file di testo viene messo nel messaggio, che costa molto meno di una figura
// e si legge meglio. I file restano sul disco, accanto al database.

let allegati = [];

function renderAllegati() {
  $('allegatiPronti').innerHTML = allegati.map((a, i) => `
    <span class="chip">${esc(a.name)} · ${Math.round(a.size / 1024)} kB
      <button class="via" data-tolgo="${i}" style="border:none;background:none;color:var(--muted-2);cursor:pointer">×</button></span>`).join('');
  $('allegatiPronti').querySelectorAll('[data-tolgo]').forEach(b => b.onclick = () => {
    allegati.splice(Number(b.dataset.tolgo), 1); renderAllegati();
  });
}

function leggi(file) {
  return new Promise((ok, ko) => {
    const lettore = new FileReader();
    lettore.onload = () => ok({name: file.name, mime: file.type || 'application/octet-stream',
                               size: file.size, data: String(lettore.result).split(',')[1] || ''});
    lettore.onerror = ko;
    lettore.readAsDataURL(file);
  });
}

async function aggiungiFile(lista) {
  for (const file of [...lista].slice(0, 6)) {
    if (file.size > 8 * 1024 * 1024) { alert(`${file.name} supera gli 8 MB`); continue; }
    allegati.push(await leggi(file));
  }
  renderAllegati();
}

$('promptBtn').onclick = promptPanel;
$('attachBtn').onclick = () => $('attachInput').click();
$('attachInput').onchange = async (ev) => { await aggiungiFile(ev.target.files); ev.target.value = ''; };
$('msg').addEventListener('dragover', ev => ev.preventDefault());
$('msg').addEventListener('drop', async (ev) => {
  ev.preventDefault();
  if (ev.dataTransfer && ev.dataTransfer.files.length) await aggiungiFile(ev.dataTransfer.files);
});

async function send() {
  const text = $('msg').value.trim();
  if ((!text && !allegati.length) || !selected) return;
  $('msg').value = '';
  if (selected.kind === 'agent') {
    const attachments = allegati.splice(0, allegati.length);
    renderAllegati();
    await api('POST', `/api/agents/${selected.id}/say`, {text, attachments});
  } else if (selected.kind === 'room') {
    const thenTurn = $('thenTurn') ? $('thenTurn').checked : true;
    const attachments = allegati.splice(0, allegati.length);
    renderAllegati();
    await api('POST', `/api/rooms/${selected.id}/say`,
      {text, attachments, thenTurn, rounds: Number(($('rounds') || {}).value) || 1});
  }
}

$('sendBtn').onclick = send;
$('msg').addEventListener('keydown', e => {
  if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); send(); }
});

// ------------------------------------------------------ @-mentions (file/simboli)

let mention = { open: false, start: 0, items: [], sel: 0 };
let mentionReq = 0;

function closeMention() {
  mention.open = false;
  const box = $('mentionBox');
  if (box) box.classList.remove('open');
}

async function updateMention() {
  const ta = $('msg');
  const pos = ta.selectionStart;
  const match = ta.value.slice(0, pos).match(/@([^\s@:]*)$/);
  if (!match) { closeMention(); return; }
  mention.start = pos - match[0].length;
  const token = ++mentionReq;
  const data = await api('GET', '/api/mentions?q=' + encodeURIComponent(match[1]));
  if (token !== mentionReq) return;
  mention.items = [];
  for (const f of (data.files || [])) mention.items.push({ icon: '📄', label: '@file:' + f.path, sub: f.path });
  for (const s of (data.symbols || [])) mention.items.push({ icon: 'ƒ', label: '@symbol:' + s.name, sub: (s.kind || '') + ' · ' + s.path + ':' + s.line });
  if (!mention.items.length) { closeMention(); return; }
  mention.sel = 0;
  mention.open = true;
  renderMention();
}

function renderMention() {
  const box = $('mentionBox');
  if (!mention.open || !mention.items.length) { closeMention(); return; }
  const ta = $('msg');
  const r = ta.getBoundingClientRect();
  box.style.left = r.left + 'px';
  box.style.top = (r.bottom + 4) + 'px';
  box.style.width = Math.min(r.width, 560) + 'px';
  box.innerHTML = mention.items.map((it, i) =>
    `<div class="mmention ${i === mention.sel ? 'sel' : ''}" data-mi="${i}">
       <span class="micon">${it.icon}</span><b>${esc(it.label)}</b><span class="msub">${esc(it.sub)}</span></div>`).join('');
  box.classList.add('open');
  box.querySelectorAll('[data-mi]').forEach(el => {
    el.onmousedown = ev => { ev.preventDefault(); pickMention(Number(el.dataset.mi)); };
  });
}

function pickMention(i) {
  const it = mention.items[i];
  if (!it) { closeMention(); return; }
  const ta = $('msg');
  const end = ta.selectionStart;
  ta.value = ta.value.slice(0, mention.start) + it.label + ' ' + ta.value.slice(end);
  const caret = mention.start + it.label.length + 1;
  closeMention();
  ta.focus();
  ta.setSelectionRange(caret, caret);
}

$('msg').addEventListener('input', updateMention);
$('msg').addEventListener('keydown', e => {
  if (!mention.open) return;
  if (e.key === 'ArrowDown') { e.preventDefault(); mention.sel = (mention.sel + 1) % mention.items.length; renderMention(); }
  else if (e.key === 'ArrowUp') { e.preventDefault(); mention.sel = (mention.sel - 1 + mention.items.length) % mention.items.length; renderMention(); }
  else if ((e.key === 'Enter' && !e.ctrlKey && !e.metaKey) || e.key === 'Tab') { e.preventDefault(); pickMention(mention.sel); }
  else if (e.key === 'Escape') { closeMention(); }
  else closeMention();
});
$('msg').addEventListener('blur', () => setTimeout(closeMention, 150));
$('stopBtn').onclick = async () => {
  for (const [id, job] of live) {
    if (job.thread === threadId()) await api('POST', `/api/jobs/${id}/stop`);
  }
  if (selected && selected.kind === 'room') await api('POST', `/api/rooms/${selected.id}/stop`);
  if (selected && selected.kind === 'mission') await api('POST', `/api/missions/${selected.id}/stop`, {});
};
$('clearBtn').onclick = async () => {
  if (!selected || !confirm('Svuoto questa conversazione?')) return;
  await api('POST', '/api/threads/clear', {thread: threadId()});
  messages = []; renderThread(true);
};
function missionForm() {
  const candidates = state.agents.filter(a => a.enabled && a.ready);
  if (!candidates.length) {
    openModal(`<h3>Missione</h3>
      <div class="void">Serve almeno un agente pronto a cui affidare la direzione.</div>
      <div class="row"><button class="ghost" onclick="closeModal()">chiudi</button></div>`);
    return;
  }
  openModal(`<h3>Affida una missione</h3>
    <div class="field"><label>chi dirige</label>
      <select id="mBoss">${candidates.map(a =>
        `<option value="${a.id}">${esc(a.name)}${a.model ? ' · ' + esc(a.model) : ''}</option>`).join('')}</select></div>
    <div class="field"><label>obiettivo</label>
      <textarea id="mGoal" placeholder="Cosa deve essere portato a termine. Scrivilo come lo spiegheresti a una persona."></textarea></div>
    <div class="row">
      <label style="font-size:11px;color:#94a3b8;flex:1">agenti al massimo
        <input type="number" id="mAgents" value="4" min="0" max="12" style="width:100%"></label>
      <label style="font-size:11px;color:#94a3b8;flex:1">mosse al massimo
        <input type="number" id="mRounds" value="6" min="1" max="20" style="width:100%"></label>
    </div>
    <div class="field"><label>poteri concessi</label>
      <label style="display:block;margin-top:4px"><input type="checkbox" id="mTerminal"> puo' creare agenti che <b>eseguono comandi</b> sul tuo computer</label>
      <label style="display:block;margin-top:4px"><input type="checkbox" id="mBrowser"> puo' creare agenti che guidano una <b>sessione browser</b> gia' connessa</label>
      <div style="font-size:11px;color:#64748b;margin-top:4px">Con il primo acceso, il capo puo' dare a un suo agente una riga di comando qualunque, che girera' con i tuoi permessi. Accendilo quando la squadra deve davvero lavorare sulla macchina.</div></div>
    <div class="field"><label>servizi fra cui potra' scegliere</label>
      <div style="font-size:11px;color:#94a3b8" id="mServices"></div></div>
    <div class="row"><button class="primary" id="startMission">affida</button>
      <button class="ghost" onclick="closeModal()">annulla</button>
      <span class="spacer"></span><span id="mHint" class="warn"></span></div>`);

  const services = {};
  for (const c of state.credentials) (services[c.provider] = services[c.provider] || []).push(c);
  const rows = Object.keys(services).map(id => {
    const models = providerModels(id);
    return `${esc(id)} (${services[id].length} chiave${services[id].length > 1 ? 'i' : ''})`
      + (models.length ? ` · ${esc(models.slice(0, 3).join(', '))}` : '');
  });
  $('mServices').innerHTML = rows.length
    ? rows.join('<br>')
    : 'Nessuna chiave salvata: il capo potra' + String.fromCharCode(39) + ' usare solo Ollama, se e' + String.fromCharCode(39) + ' acceso.';

  $('startMission').onclick = async () => {
    const objective = $('mGoal').value.trim();
    if (!objective) { $('mHint').textContent = 'manca l\'obiettivo'; return; }
    const started = await api('POST', '/api/missions', {
      boss: $('mBoss').value,
      objective,
      maxAgents: Number($('mAgents').value) || 0,
      maxRounds: Number($('mRounds').value) || 0,
      allowTerminal: $('mTerminal').checked,
      allowBrowser: $('mBrowser').checked,
    });
    if (started.error) { $('mHint').textContent = started.error; return; }
    closeModal();
    select('mission', started.missionId);
  };
}

async function codeSearchPanel() {
  openModal(`<h3>Cerca nel codice</h3>
    <div style="font-size:11px;color:#64748b;margin-bottom:8px">Cerca per nome e per significato nei simboli del progetto (funzioni, classi, import).</div>
    <input type="text" id="codeQ" placeholder="es. leggi file" style="width:100%;padding:9px 11px;margin-bottom:10px">
    <div id="codeEsiti" class="void">Scrivi e premi Invio.</div>`);
  const q = $('codeQ');
  q.focus();
  const run = async () => {
    const text = q.value.trim();
    if (!text) return;
    $('codeEsiti').innerHTML = '<div class="void">cerco...</div>';
    const data = await api('GET', '/api/code/search?q=' + encodeURIComponent(text));
    const rows = (data.results || []).map(r => `
      <div class="trovato" style="margin-bottom:8px">
        <div class="q"><b>${esc(r.kind)} ${esc(r.name)}</b> · ${esc(r.path)}:${r.line}</div>
        <pre style="margin:4px 0 0">${esc(r.snippet || '')}</pre>
      </div>`).join('');
    $('codeEsiti').innerHTML = rows || '<div class="void">Nessun simbolo trovato.</div>';
  };
  q.onkeydown = (ev) => { if (ev.key === 'Enter') run(); };
}

$('micBtn').onclick = micListen;

// ------------------------------------------------- coda di compiti
//
// Sta in cima e non si nasconde: e' l'unica cosa che si guarda senza doverla
// cercare. Ogni movimento — un compito aperto da te o chiuso da un modello —
// arriva dal flusso di eventi e si vede subito, con un lampo su cio' che e'
// cambiato, perche' una coda che si aggiorna quando ricarichi la pagina e'
// una coda di cui non ci si fida.

const STATI_COMPITO = ['da fare', 'in corso', 'fatta', 'bloccata'];
const PROSSIMO_STATO = {'da fare': 'in corso', 'in corso': 'fatta',
                        'fatta': 'da fare', 'bloccata': 'in corso'};
let compitiVisti = new Map();

function renderTasks() {
  const tasks = state.tasks || [];
  const conti = STATI_COMPITO.map(stato => {
    const n = tasks.filter(t => t.state === stato).length;
    return `<span>${n} ${esc(stato)}</span>`;
  }).join('');
  $('codaConti').innerHTML = conti;

  const lista = $('codaLista');
  if (!tasks.length) {
    lista.innerHTML = '<div class="codaVuota">nessun compito: scrivine uno qui a destra, oppure lascia che lo apra un agente</div>';
    compitiVisti = new Map();
    return;
  }
  lista.innerHTML = tasks.map(t => {
    const prima = compitiVisti.get(t.id);
    const mosso = prima === undefined || prima !== t.state;
    const chi = t.ownerName || t.author || '';
    return `<div class="compito${mosso ? ' mossa' : ''}" data-stato="${esc(t.state)}" data-id="${t.id}"
      title="${esc(t.state)}${chi ? ' · ' + esc(chi) : ''}${t.detail ? '\n\n' + esc(t.detail) : ''}">
      <span class="pallino"></span>
      <span class="t">${esc(t.title)}</span>
      <span class="q">${esc(chi)}</span>
      <button class="via" data-via="${t.id}" title="togli dalla coda">×</button>
    </div>`;
  }).join('');
  compitiVisti = new Map(tasks.map(t => [t.id, t.state]));
}

async function avanzaCompito(id) {
  const task = (state.tasks || []).find(t => t.id === id);
  if (!task) return;
  await api('PATCH', '/api/tasks/' + id, {state: PROSSIMO_STATO[task.state] || 'in corso'});
}

document.addEventListener('click', (ev) => {
  const via = ev.target.closest('[data-via]');
  if (via) { ev.stopPropagation(); api('DELETE', '/api/tasks/' + via.dataset.via); return; }
  const card = ev.target.closest('#codaLista .compito');
  if (card) avanzaCompito(card.dataset.id);
});

// --------------------------------------------------- agenti su orario
//
// Due modi soltanto: ogni tanto, oppure a un'ora fissa tutti i giorni. La
// prossima partenza vive nel database, cosi' sopravvive a un riavvio; le
// partenze perse mentre il programma era spento non si recuperano.

function quando(r) {
  if (r.atHhmm) return 'ogni giorno alle ' + esc(r.atHhmm);
  const m = r.everyMin || 0;
  if (m >= 60 && m % 60 === 0) return `ogni ${m / 60} ore`;
  return m ? `ogni ${m} minuti` : 'mai';
}

async function orariPanel() {
  const data = await api('GET', '/api/schedules');
  state.schedules = data.schedules || [];
  const agenti = (state.agents || []).filter(a => a.enabled !== false);
  const righe = state.schedules.map(r => {
    const a = (state.agents || []).find(x => x.id === r.agentId) || {};
    return `<div class="trovato" style="cursor:default">
      <div class="q"><span>${esc(a.name || 'agente sparito')}</span><span>${quando(r)}</span>
        <span>${r.nextRun ? 'prossima: ' + new Date(r.nextRun * 1000).toLocaleString('it-IT') : 'ferma'}</span>
        ${r.lastWhy ? `<span>ultima: ${esc(r.lastWhy)}</span>` : ''}</div>
      <div style="display:flex;gap:8px;align-items:center">
        <div style="flex:1">${esc(r.prompt)}</div>
        <button class="ghost" data-ora-now="${r.id}">adesso</button>
        <button class="ghost" data-ora-sw="${r.id}">${r.enabled ? 'sospendi' : 'riattiva'}</button>
        <button class="ghost" data-ora-del="${r.id}">×</button>
      </div></div>`;
  }).join('');

  openModal(`<h3>Agenti su orario</h3>
    ${righe || '<div class="void">Nessun orario. Ne metti uno qui sotto.</div>'}
    <div style="margin-top:14px;border-top:1px solid var(--line);padding-top:12px">
      <div class="row" style="gap:8px;flex-wrap:wrap">
        <select id="oraAgente">${agenti.map(a => `<option value="${a.id}">${esc(a.name)}</option>`).join('')}</select>
        <input type="text" id="oraOgni" placeholder="ogni N minuti" style="width:130px">
        <input type="text" id="oraHhmm" placeholder="oppure HH:MM" style="width:130px">
      </div>
      <textarea id="oraPrompt" placeholder="Cosa gli chiedo a quell'ora" style="margin-top:8px"></textarea>
      <div class="row" style="margin-top:8px"><span class="spacer"></span>
        <button class="ghost" onclick="closeModal()">chiudi</button>
        <button class="primary" id="oraVia">metti in orario</button></div>
    </div>`);

  $('oraVia').onclick = async () => {
    const out = await api('POST', '/api/schedules', {
      agentId: $('oraAgente').value,
      prompt: $('oraPrompt').value,
      everyMin: parseInt($('oraOgni').value || '0', 10) || 0,
      atHhmm: $('oraHhmm').value.trim(),
    });
    if (out.schedule) orariPanel();
  };
  $('sheet').querySelectorAll('[data-ora-del]').forEach(b => b.onclick = async () => {
    await api('DELETE', '/api/schedules/' + b.dataset.oraDel); orariPanel();
  });
  $('sheet').querySelectorAll('[data-ora-sw]').forEach(b => b.onclick = async () => {
    const r = state.schedules.find(x => x.id === b.dataset.oraSw);
    await api('PATCH', '/api/schedules/' + b.dataset.oraSw, {enabled: !r.enabled});
    orariPanel();
  });
  $('sheet').querySelectorAll('[data-ora-now]').forEach(b => b.onclick = async () => {
    const out = await api('POST', `/api/schedules/${b.dataset.oraNow}/now`, {});
    if (out.why && out.why !== 'partito') alert(out.why);
    orariPanel();
  });
}

// -------------------------------------------------- confronto affiancato
//
// La stessa domanda a piu' modelli, le risposte una accanto all'altra, e una
// scelta che resta scritta. La scelta non serve solo a te adesso: una
// preferenza fra due risposte alla stessa domanda e' gia' la coppia che serve
// per addestrare, ed esce con il resto del materiale.

var confrontoAperto = null;   // var: openModal/closeModal la toccano e sono definite prima

function arenaRows(list, emptyMsg, sub) {
  const rows = (list || []).slice(0, 10);
  if (!rows.length) return '<div class="void" style="padding:8px 2px">' + emptyMsg + '</div>';
  return rows.map((r, i) => `<div class="row" style="margin:3px 0;gap:8px">
    <span style="width:18px;color:#64748b;text-align:right">${i + 1}</span>
    <span style="flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(r.name)}</span>
    <span style="color:#64748b;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:160px">${esc(sub(r))}</span>
    <span style="width:56px;text-align:right;font-variant-numeric:tabular-nums;color:#f8fafc">${Math.round(r.rating)}</span>
    <span style="width:52px;text-align:right;color:#64748b">${r.matches} in.</span>
  </div>`).join('');
}

function arenaHtml() {
  return arenaRows(state.arena, 'Arena vuota: scegli un vincitore in un confronto e i rating cominciano a muoversi.', r => r.model || r.provider || '');
}

function arenaModelsHtml() {
  return arenaRows(state.arenaModels, 'Nessun modello in classifica: serve un confronto fra agenti con provider e modello.', r => r.provider || '');
}

function comparePanel() {
  const attivi = (state.agents || []).filter(a => a.enabled !== false);
  openModal(`<h3>Confronto affiancato</h3>
    <textarea id="cmpPrompt" placeholder="La domanda da fare a tutti"></textarea>
    <div style="margin:10px 0 4px;color:var(--muted);font-size:12px">A chi la chiedo</div>
    <div class="chips" id="cmpAgenti">${attivi.map(a => `
      <label class="chip"><input type="checkbox" value="${a.id}"> ${esc(a.name)}</label>`).join('')}</div>
    <div class="row" style="margin-top:12px">
      <span class="spacer"></span>
      <button class="ghost" onclick="closeModal()">annulla</button>
      <button class="primary" id="cmpVia">chiedi a tutti</button>
    </div>
    <div id="cmpStorico" style="margin-top:16px"></div>`);
  renderStorico();
  $('cmpVia').onclick = async () => {
    const ids = [...$('cmpAgenti').querySelectorAll('input:checked')].map(i => i.value);
    const prompt = $('cmpPrompt').value.trim();
    if (ids.length < 2) return alert('scegline almeno due');
    const out = await api('POST', '/api/comparisons', {prompt, agentIds: ids});
    if (out.comparisonId) mostraConfronto(out.comparisonId);
  };
}

function renderStorico() {
  const box = $('cmpStorico');
  if (!box) return;
  const rows = state.comparisons || [];
  box.innerHTML = rows.length ? `<div style="color:var(--muted);font-size:12px;margin-bottom:6px">Confronti fatti</div>` +
    rows.slice(0, 8).map(c => `<div class="trovato" data-cmp="${c.id}">
      <div class="q"><span>${new Date((c.at||0)*1000).toLocaleString('it-IT')}</span>
        <span>${c.winnerName ? 'scelto: ' + esc(c.winnerName) : 'nessuna scelta'}</span></div>
      <div>${esc((c.prompt || '').slice(0, 140))}</div></div>`).join('') : '';
  box.querySelectorAll('[data-cmp]').forEach(n => n.onclick = () => mostraConfronto(n.dataset.cmp));
}

async function mostraConfronto(id) {
  // sempre dal server: la scelta appena fatta non deve aspettare l'evento
  const elenco = await api('GET', '/api/comparisons');
  state.comparisons = elenco.comparisons || state.comparisons || [];
  const classifica = await api('GET', '/api/arena');
  state.arena = classifica.ratings || state.arena || [];
  const c = state.comparisons.find(x => x.id === id) ||
            {id, thread: 'confronto:' + id, prompt: '', agents: []};
  const res = await fetch('/api/messages?thread=' + encodeURIComponent(c.thread),
    {headers: {'X-Hub-Token': TOKEN}}).then(r => r.json());
  const msgs = res.messages || [];
  const domanda = (msgs.find(m => m.role === 'user') || {}).text || c.prompt;
  const perAgente = new Map();
  (c.agents || []).forEach(aid => perAgente.set(aid, null));
  msgs.filter(m => m.role === 'agent' || m.role === 'error').forEach(m => {
    perAgente.set(m.agentId, m);
  });
  const vivi = [...live.values()].filter(j => j.thread === c.thread);
  vivi.forEach(j => { if (!perAgente.get(j.agentId)) perAgente.set(j.agentId, {text: j.text, role: 'agent', author: j.agentName, vivo: true}); });

  const colonne = [...perAgente.entries()].map(([aid, m]) => {
    const a = (state.agents || []).find(x => x.id === aid) || {};
    const vince = c.winnerId === aid;
    const testo = m ? (m.text || '') : '';
    const elo = ((state.arena || []).find(r => r.ref === aid) || {}).rating;
    return `<div class="colonna${vince ? ' vince' : ''}">
      <div class="cima"><b>${esc(m && m.author || a.name || 'agente')}</b>
        <span class="q">${esc(a.model || a.provider || '')}${elo != null ? ' · Elo ' + Math.round(elo) : ''}${m && m.vivo ? ' · sta scrivendo' : ''}</span></div>
      <div class="corpo">${testo ? esc(testo) : '<span style="color:var(--muted-2)">in attesa…</span>'}</div>
      <button class="ghost scegli" data-vince="${aid}" data-cmp="${c.id}">${vince ? '✓ preferita' : 'preferisco questa'}</button>
    </div>`;
  }).join('');

  openModal(`<h3>Confronto</h3>
    <div style="color:var(--ink-2);font-size:13px;margin-bottom:12px">${esc(domanda)}</div>
    <div class="confronto">${colonne}</div>
    <div style="margin-top:14px"><div style="color:var(--muted);font-size:12px;margin-bottom:4px">Arena — agenti</div>${arenaHtml()}</div>
    <div style="margin-top:12px"><div style="color:var(--muted);font-size:12px;margin-bottom:4px">Arena — modelli</div>${arenaModelsHtml()}</div>
    <div class="row" style="margin-top:12px"><span class="spacer"></span>
      <button class="ghost" id="cmpChiudi">chiudi</button></div>`);
  confrontoAperto = id;   // dopo openModal, che azzera: da qui gli eventi aggiornano questa finestra
  $('cmpChiudi').onclick = () => { confrontoAperto = null; closeModal(); };
  $('sheet').querySelectorAll('[data-vince]').forEach(b => b.onclick = async () => {
    await api('POST', `/api/comparisons/${b.dataset.cmp}/choose`, {winnerId: b.dataset.vince});
    mostraConfronto(b.dataset.cmp);
  });
}

// ------------------------------------------------------------ avvisi
//
// Quattro fatti soltanto: una missione finita, un permesso da dare, la spesa
// vicina al tetto, un servizio caduto sulla riserva. Compaiono in alto a
// destra, si tolgono da soli dopo un po', e si possono togliere con un clic.

function mostraAvviso(a) {
  const box = document.createElement('div');
  box.className = 'avviso';
  box.dataset.livello = a.livello || 'info';
  box.innerHTML = `<div class="q">${esc(a.tipo)}</div><div class="t">${esc(a.testo)}</div>`;
  box.onclick = () => box.remove();
  $('avvisi').appendChild(box);
  const vita = (a.livello === 'grave') ? 30000 : 12000;
  setTimeout(() => box.remove(), vita);
  while ($('avvisi').children.length > 4) $('avvisi').firstChild.remove();
}

// ---------------------------------------------- ricerca nelle conversazioni

function evidenzia(testo, parole) {
  let out = esc(testo);
  parole.filter(w => w.length > 1).forEach(w => {
    const safe = w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    out = out.replace(new RegExp(safe, 'gi'), m => `<mark>${m}</mark>`);
  });
  return out;
}

function nomeFilo(thread) {
  const [kind, id] = String(thread || '').split(':');
  if (kind === 'agent') return (state.agents.find(a => a.id === id) || {}).name || 'agente';
  if (kind === 'room') return (state.rooms.find(r => r.id === id) || {}).name || 'stanza';
  if (kind === 'mission') return 'missione';
  if (kind === 'confronto') return 'confronto';
  return thread;
}

async function cercaPanel() {
  openModal(`<h3>Cerca nelle conversazioni</h3>
    <input type="text" id="cercaQ" placeholder="due o tre parole" style="width:100%;padding:9px 11px;margin-bottom:10px">
    <div id="cercaEsiti" class="void">Scrivi e premi Invio. Le parole si sommano: escono le righe che le contengono tutte.</div>`);
  const campo = $('cercaQ');
  campo.focus();
  campo.onkeydown = async (ev) => {
    if (ev.key !== 'Enter') return;
    const q = campo.value.trim();
    if (!q) return;
    $('cercaEsiti').className = '';
    $('cercaEsiti').innerHTML = '<div class="void">sto cercando…</div>';
    const data = await api('GET', '/api/search?q=' + encodeURIComponent(q));
    const found = data.results || [];
    const parole = q.split(/\s+/);
    $('cercaEsiti').className = found.length ? '' : 'void';
    $('cercaEsiti').innerHTML = found.length ? found.map(r => `
      <div class="trovato" data-filo="${esc(r.thread)}">
        <div class="q"><span>${esc(nomeFilo(r.thread))}</span><span>${esc(r.author || r.role)}</span>
          <span>${new Date((r.at || 0) * 1000).toLocaleString('it-IT')}</span></div>
        <div>${evidenzia(r.snippet, parole)}</div>
      </div>`).join('')
      : '<div class="void">niente che contenga tutte quelle parole.</div>';
    $('cercaEsiti').querySelectorAll('[data-filo]').forEach(node => {
      node.onclick = () => {
        const [kind, id] = node.dataset.filo.split(':');
        if (kind === 'confronto') { mostraConfronto(id); return; }
        if (!['agent', 'room', 'mission'].includes(kind)) {
          node.insertAdjacentHTML('beforeend', '<div style="font-size:11px;color:var(--muted)">Questo filo non ha una pagina da aprire.</div>');
          node.onclick = null;
          return;
        }
        closeModal();
        select(kind, id);
      };
    });
  };
}

function renderAll(toBottom) { renderSide(); renderHead(); renderThread(toBottom); renderPane(); }

// ----------------------------------------------------------------- SSE

$('codaNuovo').addEventListener('keydown', async (ev) => {
  if (ev.key !== 'Enter') return;
  const title = ev.target.value.trim();
  if (!title) return;
  ev.target.value = '';
  await api('POST', '/api/tasks', {title});
});
$('codaPulisci').addEventListener('click', () => api('POST', '/api/tasks/clear', {}));
$('codaRiduci').addEventListener('click', () => {
  const coda = $('coda');
  coda.classList.toggle('chiusa');
  $('codaRiduci').textContent = coda.classList.contains('chiusa') ? '+' : '–';
  localStorage.setItem('hub.coda', coda.classList.contains('chiusa') ? 'chiusa' : 'aperta');
});
if (localStorage.getItem('hub.coda') === 'chiusa') {
  $('coda').classList.add('chiusa'); $('codaRiduci').textContent = '+';
}

function connect() {
  const source = new EventSource('/events?token=' + encodeURIComponent(TOKEN));
  source.onmessage = (ev) => {
    const data = JSON.parse(ev.data);
    if (data.kind === 'snapshot') {
      state = data;
      live = new Map((data.jobs || []).map(j => [j.id, j]));
      inAttesa.clear();
      for (const w of (data.waiting || [])) inAttesa.set(w.id, w);
      renderTasks();
      caricaPannello();
      if (paginaCorrente === 'conv/chat') { if (selected) select(selected.kind, selected.id); else renderAll(true); }
      else renderAll(true);
    } else if (data.kind === 'schedules') {
      state.schedules = data.schedules;
    } else if (data.kind === 'comparisons') {
      state.comparisons = data.comparisons; renderStorico();
    } else if (data.kind === 'arena') {
      state.arena = data.ratings;
      state.arenaModels = data.models || [];
    } else if (data.kind === 'avviso') {
      mostraAvviso(data);
    } else if (data.kind === 'tasks') {
      state.tasks = data.tasks; renderTasks();
    } else if (data.kind === 'agents') {
      state.agents = data.agents; renderSide(); renderHead(); renderPane();
    } else if (data.kind === 'rooms') {
      state.rooms = data.rooms; renderSide(); renderHead(); renderPane();
    } else if (data.kind === 'approvalNeeded' || data.kind === 'approvalDone'
               || data.kind === 'panel' || data.kind === 'proposal') {
      const voce = paginaCorrente && PAGINE[paginaCorrente];
      const pannelloAperto = (!$('modal').classList.contains('hidden') && $('sheet').innerHTML.includes('Pannello di controllo'))
        || (modoPagina() && voce && voce.pannello);
      if (pannelloAperto) controlPanel(true);
      caricaPannello();
      if (data.kind === 'approvalNeeded') { inAttesa.set(data.request.id, data.request); renderHead(); }
      if (data.kind === 'approvalDone') { inAttesa.delete(data.requestId); renderHead(); }
    } else if (data.kind === 'fileChanged') {
      filesChanged(data.changes || []);
    } else if (data.kind === 'servers') {
      state.servers = data.servers; renderPane();
    } else if (data.kind === 'workflowNode') {
      wfLiveNode(data);
    } else if (data.kind === 'workflowApproval') {
      wfLiveApproval(data);
    } else if (data.kind === 'workflowDone') {
      wfLiveDone(data);
    } else if (data.kind === 'missions') {
      state.missions = data.missions; state.interrupted = data.interrupted || [];
      renderSide(); renderHead(); renderThread(false);
      if (selected && selected.kind === 'mission') renderPane();
    } else if (data.kind === 'missionEnd') {
      const m = (state.missions || []).find(x => x.id === data.missionId);
      if (m) { m.running = false; renderSide(); renderHead(); renderThread(false); }
      if (selected && selected.kind === 'mission' && selected.id === data.missionId) renderPane();
    } else if (data.kind === 'credentials') {
      state.credentials = data.credentials;
    } else if (data.kind === 'jobStart') {
      live.set(data.job.id, {...data.job, text: '', trace: ''});
      renderSide(); renderThread(true);
    } else if (data.kind === 'chunk') {
      const job = live.get(data.jobId);
      if (job) {
        if (data.channel === 'text') job.text += data.text; else job.trace += data.text;
        if (job.thread === threadId()) renderThread(false);
        if (confrontoAperto && job.thread === 'confronto:' + confrontoAperto) {
          const corpo = $('sheet').querySelectorAll('.colonna .corpo');
          const indice = [...(state.comparisons || []).find(c => c.id === confrontoAperto)?.agents || []].indexOf(job.agentId);
          if (indice >= 0 && corpo[indice]) corpo[indice].textContent = job.text;
        }
      }
    } else if (data.kind === 'jobEnd') {
      const finito = live.get(data.jobId);
      live.delete(data.jobId); renderSide(); renderThread(false);
      if (confrontoAperto && finito && finito.thread === 'confronto:' + confrontoAperto) {
        mostraConfronto(confrontoAperto);
      }
    } else if (data.kind === 'message') {
      if (data.message.thread === threadId()) { messages.push(data.message); renderThread(false); }
    } else if (data.kind === 'cleared') {
      if (data.thread === threadId()) { messages = []; renderThread(true); }
    }
    if (['jobStart', 'jobEnd', 'missions', 'missionEnd', 'approvalNeeded', 'approvalDone',
         'panel', 'avviso', 'agents', 'tasks', 'riserva'].includes(data.kind)) aggiornaGuscio();
  };
  source.onerror = () => {
    if ($('statoSse')) { $('statoSse').textContent = 'riconnessione…'; $('statoSse').classList.add('off'); }
    source.close(); setTimeout(connect, 2500);
  };
}

// -------------------------------------------------------------- guscio (shell)
// La struttura e' un dato in un posto solo: SEZIONI elenca le 8 sezioni e le
// loro pagine, PAGINE dice come si monta ciascuna, COMANDI alimenta la ricerca.

const SEZIONI = [
  { id: 'plancia',   nome: 'Plancia',       descr: 'Tutto quello che chiede attenzione adesso.',
    pagine: [['oggi', 'Oggi']] },
  { id: 'conv',      nome: 'Conversazioni', descr: 'Agenti, stanze e missioni, con la chat al centro.',
    pagine: [['chat', 'Chat'], ['cerca', 'Cerca']] },
  { id: 'squadra',   nome: 'Squadra',       descr: 'Chi lavora per te e con quali strumenti.',
    pagine: [['agenti', 'Agenti'], ['stanze', 'Stanze'], ['modelli', 'Modelli'], ['connettori', 'Connettori']] },
  { id: 'auto',      nome: 'Automazioni',   descr: 'Lavoro che parte da solo.',
    pagine: [['missioni', 'Missioni'], ['flussi', 'Flussi'], ['orari', 'Orari'], ['prompt', 'Prompt']] },
  { id: 'progetto',  nome: 'Progetto',      descr: 'I file, il terminale e ciò che gli agenti sanno.',
    pagine: [['file', 'File'], ['terminale', 'Terminale'], ['codice', 'Cerca nel codice'],
             ['conoscenza', 'Conoscenza'], ['proposte', 'Proposte di modifica'], ['materiale', 'Materiale']] },
  { id: 'qualita',   nome: 'Qualità',       descr: 'Chi lavora meglio: prove, confronti, classifica, tracce.',
    pagine: [['valutazione', 'Valutazione'], ['confronto', 'Confronto'], ['arena', 'Arena e metrica'],
             ['tracce', 'Tracce'], ['osservabilita', 'Osservabilità']] },
  { id: 'controllo', nome: 'Controllo',     descr: 'Freno, permessi, limiti di spesa e registri.',
    pagine: [['permessi', 'Permessi'], ['limiti', 'Limiti'], ['costi', 'Costi'],
             ['registro', 'Registro'], ['firmato', 'Registro firmato']] },
  { id: 'org',       nome: 'Organizzazione', descr: 'Uffici, modelli AI, Governor, workflow e conoscenza.',
    pagine: [['uffici', 'Uffici'], ['modelliai', 'Modelli AI'], ['governor', 'Governor'],
             ['durabile', 'Workflow durevole'], ['grafo', 'Knowledge Graph'], ['centro', 'Control Center']] },
  { id: 'impost',    nome: 'Impostazioni',  descr: 'Il programma: aspetto, chiavi, utenti, esportazioni.',
    pagine: [['generale', 'Generale'], ['chiavi', 'Chiavi dei servizi'], ['api', 'Chiavi API'],
             ['utenti', 'Utenti'], ['esporta', 'Esporta']] },
];

const PAGINE = {
  'plancia/oggi':        { tipo: 'propria',  render: renderPlancia },
  'conv/chat':           { tipo: 'app' },
  'conv/cerca':          { tipo: 'ospitata', apri: () => cercaPanel() },
  'squadra/agenti':      { tipo: 'propria',  render: renderElencoAgenti },
  'squadra/stanze':      { tipo: 'propria',  render: renderElencoStanze },
  'squadra/modelli':     { tipo: 'ospitata', apri: () => modelsPanel() },
  'squadra/connettori':  { tipo: 'ospitata', apri: () => serversPanel() },
  'auto/missioni':       { tipo: 'propria',  render: renderElencoMissioni },
  'auto/flussi':         { tipo: 'ospitata', apri: () => workflowsPanel() },
  'auto/orari':          { tipo: 'ospitata', apri: () => orariPanel() },
  'auto/prompt':         { tipo: 'ospitata', apri: () => promptPanel() },
  'progetto/file':       { tipo: 'ospitata', apri: () => filesPanel(false) },
  'progetto/terminale':  { tipo: 'ospitata', apri: () => terminalPanel() },
  'progetto/codice':     { tipo: 'ospitata', apri: () => codeSearchPanel() },
  'progetto/conoscenza': { tipo: 'ospitata', apri: () => knowledgePanel() },
  'progetto/proposte':   { tipo: 'ospitata', apri: () => schedaPannello('codice'), pannello: true },
  'progetto/materiale':  { tipo: 'ospitata', apri: () => schedaPannello('materiale'), pannello: true },
  'qualita/valutazione': { tipo: 'ospitata', apri: () => schedaPannello('valutazione'), pannello: true },
  'qualita/confronto':   { tipo: 'ospitata', apri: () => comparePanel() },
  'qualita/arena':       { tipo: 'ospitata', apri: () => schedaPannello('metrica'), pannello: true },
  'qualita/tracce':      { tipo: 'ospitata', apri: () => schedaPannello('tracce'), pannello: true },
  'qualita/osservabilita': { tipo: 'ospitata', apri: () => observabilityPanel() },
  'controllo/permessi':  { tipo: 'ospitata', apri: () => schedaPannello('agenti'), comune: true, pannello: true },
  'controllo/limiti':    { tipo: 'ospitata', apri: () => schedaPannello('limiti'), pannello: true },
  'controllo/costi':     { tipo: 'ospitata', apri: () => costsPanel() },
  'controllo/registro':  { tipo: 'ospitata', apri: () => schedaPannello('registro'), pannello: true },
  'controllo/firmato':   { tipo: 'ospitata', apri: () => schedaPannello('firmato'), pannello: true },
  'org/uffici':          { tipo: 'ospitata', apri: () => ufficiPanel() },
  'org/modelliai':       { tipo: 'ospitata', apri: () => modelliAiPanel() },
  'org/governor':        { tipo: 'ospitata', apri: () => governorPanel() },
  'org/durabile':        { tipo: 'ospitata', apri: () => workflowDurevolePanel() },
  'org/grafo':           { tipo: 'ospitata', apri: () => grafoPanel() },
  'org/centro':          { tipo: 'ospitata', apri: () => centroPanel() },
  'impost/generale':     { tipo: 'ospitata', apri: () => schedaPannello('generale'), pannello: true },
  'impost/chiavi':       { tipo: 'ospitata', apri: () => keyForm() },
  'impost/api':          { tipo: 'ospitata', apri: () => apiKeysPanel() },
  'impost/utenti':       { tipo: 'ospitata', apri: () => schedaPannello('utenti'), pannello: true },
  'impost/esporta':      { tipo: 'ospitata', apri: () => exportPanel() },
};

const NUOVO = [
  { etichetta: 'Agente', azione: () => ospita('squadra', 'agenti', agentForm) },
  { etichetta: 'Stanza', azione: () => ospita('squadra', 'stanze', roomForm) },
  { etichetta: 'Missione', azione: () => ospita('auto', 'missioni', missionForm) },
  { etichetta: 'Flusso di lavoro', azione: () => { vai('auto', 'flussi'); wfEdit(null); } },
  { etichetta: 'Agente su orario', azione: () => vai('auto', 'orari') },
  { etichetta: 'Prompt riusabile', azione: () => vai('auto', 'prompt') },
  { etichetta: 'Confronto', azione: () => vai('qualita', 'confronto') },
];

let navigazione = [];
let paginaCorrente = null;

function sezioneDi(sez) { return SEZIONI.find(s => s.id === sez); }
function schedaPannello(scheda) { panelTab = scheda; controlPanel(false); }
function modoPagina() { return $('sheet').classList.contains('in-pagina'); }

function vai(sezione, pagina, opzioni = {}) {
  let sez = sezioneDi(sezione);
  let chiave = sez ? sezione + '/' + pagina : '';
  if (!sez || !PAGINE[chiave]) {
    if (sez && sez.pagine.length) { pagina = sez.pagine[0][0]; chiave = sezione + '/' + pagina; }
    else { sezione = 'plancia'; pagina = 'oggi'; sez = sezioneDi('plancia'); chiave = 'plancia/oggi'; }
  }
  if (opzioni.storia !== false && paginaCorrente && paginaCorrente !== chiave) navigazione.push(paginaCorrente);
  paginaCorrente = chiave;
  if (opzioni.storia !== false) { try { history.pushState({}, '', '#/' + chiave); } catch (e) {} }
  else { try { history.replaceState({}, '', '#/' + chiave); } catch (e) {} }
  try { localStorage.setItem('hub.nav', chiave); } catch (e) {}
  if (chiave !== 'progetto/terminale' && term) disposeTerminal();
  confrontoAperto = null;
  renderMenu();
  renderTestata(sez, pagina);
  montaPagina(chiave, sez, pagina);
}

function indietro() {
  const prec = navigazione.pop();
  if (prec) { const p = prec.split('/'); vai(p[0], p[1], {storia: false}); }
  else vai('conv', 'chat');
}

function montaPagina(chiave, sez, pagina) {
  const voce = PAGINE[chiave];
  const app = $('app'), propria = $('paginaPropria'), ospitata = $('paginaOspitata'), sheet = $('sheet'), modal = $('modal');
  const sgancia = () => {
    sheet.classList.remove('in-pagina', 'mostra-comune');
    sheet.innerHTML = '';
    if (sheet.parentElement !== modal) modal.appendChild(sheet);
    ospitata.hidden = true;
  };
  if (voce.tipo === 'app') {
    sgancia();
    propria.hidden = true;
    app.style.display = '';
    return;
  }
  app.style.display = 'none';
  if (voce.tipo === 'propria') {
    sgancia();
    propria.hidden = false;
    propria.innerHTML = '';
    const box = document.createElement('div');
    box.className = 'entra';
    propria.appendChild(box);
    voce.render(box);
    return;
  }
  propria.hidden = true;
  ospitata.hidden = false;
  if (sheet.parentElement !== ospitata) ospitata.appendChild(sheet);
  sheet.classList.add('in-pagina');
  sheet.classList.toggle('mostra-comune', !!voce.comune);
  voce.apri();
}

function ospita(sezione, pagina, funzione) {
  vai(sezione, pagina);
  const sheet = $('sheet'), ospitata = $('paginaOspitata');
  $('app').style.display = 'none';
  $('paginaPropria').hidden = true;
  ospitata.hidden = false;
  sheet.classList.remove('in-pagina', 'mostra-comune');
  if (sheet.parentElement !== ospitata) ospitata.appendChild(sheet);
  sheet.classList.add('in-pagina');
  funzione();
}

const ICONE = {
  plancia: '<rect x="3" y="3" width="7" height="8" rx="2"/><rect x="14" y="3" width="7" height="5" rx="2"/><rect x="14" y="12" width="7" height="9" rx="2"/><rect x="3" y="15" width="7" height="6" rx="2"/>',
  conv: '<path d="M4 5h16v11H9l-5 4z"/>',
  squadra: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c.8-3.6 3.4-5.5 6.5-5.5s5.7 1.9 6.5 5.5"/><circle cx="17" cy="9" r="2.6"/><path d="M17.5 14.5c2.3.3 3.7 2 4 4.5"/>',
  auto: '<path d="M13 2 4 14h7l-1 8 9-12h-7z"/>',
  progetto: '<path d="M3 6.5A1.5 1.5 0 0 1 4.5 5H9l2 2.5h8.5A1.5 1.5 0 0 1 21 9v9.5a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 18.5z"/>',
  qualita: '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>',
  controllo: '<path d="M12 3 4 6v6c0 5 3.4 8 8 9 4.6-1 8-4 8-9V6z"/><path d="m9 12 2 2 4-4"/>',
  impost: '<path d="M4 7h10M18 7h2M4 17h4M12 17h8"/><circle cx="16" cy="7" r="2"/><circle cx="10" cy="17" r="2"/>',
};
const icona = (id) => `<svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${ICONE[id] || ''}</svg>`;

function renderMenu() {
  const voci = $('menuVoci');
  if (!voci) return;
  const attive = (state.missions || []).filter(m => m.running).length;
  const vivi = live.size;
  voci.innerHTML = SEZIONI.map((s, i) => {
    let cnt = '';
    if (s.id === 'plancia') { const n = (state.waiting || []).length; if (n) cnt = `<span class="cnt ambra">${n}</span>`; }
    else if (s.id === 'conv') { if (vivi) cnt = '<span class="cnt vivo" style="width:8px;height:8px;border-radius:50%;background:var(--cyan-soft)"></span>'; }
    else if (s.id === 'squadra') cnt = `<span class="cnt">${(state.agents || []).length}</span>`;
    else if (s.id === 'auto') { if (attive) cnt = `<span class="cnt">${attive} attive</span>`; }
    const on = paginaCorrente && paginaCorrente.startsWith(s.id + '/');
    return `<button class="menu-item${on ? ' on' : ''}" data-sez="${s.id}" type="button" aria-current="${on ? 'page' : 'false'}">${icona(s.id)}<span class="idx">0${i + 1}</span><span>${s.nome}</span>${cnt}</button>`;
  }).join('');
  voci.querySelectorAll('[data-sez]').forEach(b => b.onclick = () => vai(b.dataset.sez, sezioneDi(b.dataset.sez).pagine[0][0]));
  if ($('menuVersione')) $('menuVersione').textContent = 'RyzhukOS ' + (state.version || '') + ' · locale';
}

function renderTestata(sez, pagina) {
  const t = $('testata');
  if (!t) return;
  const pag = (sez.pagine || []).find(p => p[0] === pagina) || [pagina, pagina];
  const pagine = (sez.pagine || []).filter(p => p[0] !== 'utenti' || eAmministratore());
  const schede = pagine.length > 1
    ? `<div class="schede" role="tablist">${pagine.map(p => `<button role="tab" aria-selected="${p[0] === pagina}" class="${p[0] === pagina ? 'on' : ''}" data-pag="${p[0]}">${p[1]}</button>`).join('')}</div>` : '';
  t.innerHTML = `<div class="crumb">~/ryzhukos/<b>${sez.id}</b>/${pagina}</div>
    <h1 class="ttl">${esc(pag[1])}</h1>
    <span class="ttl-bar"></span>
    <div class="descr">${esc(sez.descr)}</div>${schede}`;
  t.querySelectorAll('[data-pag]').forEach(b => b.onclick = () => vai(sez.id, b.dataset.pag));
}

function aggiornaStato() {
  const vivi = live.size;
  if ($('statoHost')) $('statoHost').textContent = 'localhost:' + (location.port || '8801');
  if ($('statoAgenti')) $('statoAgenti').textContent = `${(state.agents || []).length} agenti · ${vivi} al lavoro`;
  const attive = (state.missions || []).filter(m => m.running).length;
  if ($('statoMissioni')) $('statoMissioni').textContent = attive ? `${attive} missione` : '';
  if ($('statoEsec')) $('statoEsec').textContent = (state.paused ? '■ freno tirato' : '▶ in esecuzione');
  if ($('statoProt')) $('statoProt').textContent = state.protection || '';
  if ($('statoVersione')) $('statoVersione').textContent = 'RyzhukOS ' + (state.version || '');
  if ($('statoSse')) { $('statoSse').textContent = 'connesso'; $('statoSse').classList.remove('off'); }
  aggiornaSpesa();
  aggiornaFreno();
}

function aggiornaSpesa() {
  const el = $('spesaTop');
  if (!el) return;
  const spento = state.spentToday || 0;
  const imp = state.impostazioni || {};
  const tetto = imp.tetto_giorno ? Number(imp.tetto_giorno) : 0;
  let html = '$' + Number(spento).toFixed(3);
  if (tetto > 0) {
    const pct = Math.min(100, spento / tetto * 100);
    html += ' / $' + Number(tetto).toFixed(0) + `<span class="bar" style="width:${Math.max(2, pct)}%"></span>`;
  }
  el.innerHTML = html;
}

function aggiornaFreno() {
  const b = $('frenoBtn'), f = $('fasciaFreno');
  if (!b) return;
  const pausa = !!state.paused;
  b.textContent = pausa ? 'Togli il freno' : 'Freno';
  b.classList.toggle('on', pausa);
  if (f) f.classList.toggle('hidden', !pausa);
  const n = (state.waiting || []).length;
  if ($('permConta')) { $('permConta').hidden = !n; $('permConta').textContent = n; }
}

function renderPropriaSeServe() {
  if (!paginaCorrente) return;
  const voce = PAGINE[paginaCorrente];
  if (voce && voce.tipo === 'propria') {
    const box = $('paginaPropria').firstElementChild;
    if (box) voce.render(box);
  }
}

function aggiornaGuscio() {
  aggiornaStato();
  renderMenu();
  renderPropriaSeServe();
}

function eAmministratore() {
  const me = state.me;
  return !me || me.role === 'admin';
}

async function caricaPannello() {
  const data = await api('GET', '/api/panel');
  state.paused = !!data.paused;
  state.spentToday = data.spentToday;
  state.waiting = data.waiting || [];
  const imp = {};
  for (const r of (data.settings || [])) imp[r.key] = r.value;
  state.impostazioni = imp;
  const prima = state.me;
  state.me = data.me;
  if (!prima || ((prima.role === 'admin') !== eAmministratore())) {
    comandi = costruisciComandi();
    if (paginaCorrente) {
      const p = paginaCorrente.split('/');
      renderTestata(sezioneDi(p[0]), p[1]);
    }
  }
  aggiornaGuscio();
}

async function renderPlancia(box) {
  const pronti = (state.agents || []).filter(a => a.ready).length;
  const totale = (state.agents || []).length;
  const scrivendo = live.size;
  const inCorso = (state.missions || []).filter(m => m.running).length;
  const interrotte = (state.interrupted || []).length;
  const attese = (state.waiting || []).length;
  const spento = state.spentToday || 0;
  const tetto = (state.impostazioni || {}).tetto_giorno || 0;
  const avvisi = await api('GET', '/api/alerts');
  const recenti = (avvisi.alerts || []).slice(0, 3);
  const decisioni = (state.waiting || []).map(w => `
    <div class="row" style="border:1px solid var(--line);border-radius:8px;padding:8px;margin-bottom:6px">
      <div style="flex:1"><b>${esc(w.agentName)}</b> chiede: ${esc(w.label)}
        <div style="font-size:11px;color:var(--muted)">${esc(w.detail || '')}</div></div>
      <button class="primary" data-plc-yes="${w.id}">Permetti</button>
      <button class="ghost" data-plc-no="${w.id}">Nega</button></div>`).join('');
  const lavoro = [...live.values()].map(j => `
    <div class="row" style="border:1px solid var(--line);border-radius:8px;padding:8px;margin-bottom:6px">
      <span class="vivo" style="width:8px;height:8px;border-radius:50%;background:var(--cyan-soft)"></span>
      <div style="flex:1"><b>${esc(j.agentName)}</b> ${esc((j.text || '').slice(0, 80))}</div>
      <button class="ghost" data-plc-stop="${j.id}">Ferma</button></div>`).join('');
  const missioni = (state.missions || []).filter(m => m.running).map(m => `
    <div class="row" style="border:1px solid var(--line);border-radius:8px;padding:8px;margin-bottom:6px">
      <div style="flex:1"><b>${esc(m.objective || m.title || 'missione')}</b>
        <span class="chip">${esc(m.boss || '')}</span><span class="chip">${num(m.messages)} passaggi</span></div>
      <button class="ghost" data-plc-mstop="${m.id}">Ferma</button></div>`).join('');
  const rigaAvvisi = recenti.map(a => `
    <div style="border-top:1px solid var(--line);padding:6px 0;font-size:12px"><b>${esc(a.tipo)}</b> <span style="color:var(--muted)">${esc(a.testo)}</span></div>`).join('');
  box.innerHTML = `
    <div class="griglia-pagina" style="margin-top:4px">
      <button class="riquadro clic" type="button" data-vai="squadra/agenti"><b>Agenti</b><div style="font-size:12px;color:var(--muted)">${pronti} pronti su ${totale}${scrivendo ? ` · ${scrivendo} sta scrivendo` : ''}</div></button>
      <button class="riquadro clic" type="button" data-vai="auto/missioni"><b>Missioni</b><div style="font-size:12px;color:var(--muted)">${inCorso} in corso${interrotte ? ` · ${interrotte} interrotte` : ''}</div></button>
      <button class="riquadro clic" type="button" data-vai="controllo/costi"><b>Spesa di oggi</b><div style="font-size:12px;color:var(--muted)">$${Number(spento).toFixed(3)}${tetto ? ' su $' + tetto : ''}</div></button>
      <button class="riquadro clic" type="button" data-vai="controllo/permessi"><b>Decisioni in attesa</b><div style="font-size:12px;color:var(--muted)">${attese}</div></button>
    </div>
    <h3>Serve la tua decisione</h3>
    ${decisioni || '<div class="ok">Nessuna decisione in attesa.</div>'}
    <h3>Al lavoro adesso</h3>
    ${lavoro}${missioni}${(!lavoro && !missioni) ? '<div class="void">Tutto fermo: nessun lavoro in corso.</div>' : ''}
    <h3>Avvisi recenti</h3>
    ${rigaAvvisi || '<div class="ok">Nessun avviso.</div>'}
    <h3>Azioni rapide</h3>
    <div class="griglia-pagina" style="grid-template-columns:repeat(5,1fr)">
      <button class="riquadro clic" type="button" data-rapida="missione">affida una missione</button>
      <button class="riquadro clic" type="button" data-vai="qualita/confronto">confronto</button>
      <button class="riquadro clic" type="button" data-vai="progetto/file">file del progetto</button>
      <button class="riquadro clic" type="button" data-vai="controllo/costi">costi</button>
      <button class="riquadro clic" type="button" data-vai="impost/chiavi">chiavi</button>
    </div>`;
  box.querySelectorAll('[data-vai]').forEach(n => n.onclick = () => { const p = n.dataset.vai.split('/'); vai(p[0], p[1]); });
  box.querySelectorAll('[data-rapida="missione"]').forEach(n => n.onclick = () => { ospita('auto', 'missioni', missionForm); });
  box.querySelectorAll('[data-plc-yes]').forEach(b => b.onclick = async () => { await api('POST', '/api/approvals/' + b.dataset.plcYes, {approved: true}); });
  box.querySelectorAll('[data-plc-no]').forEach(b => b.onclick = async () => { await api('POST', '/api/approvals/' + b.dataset.plcNo, {approved: false}); });
  box.querySelectorAll('[data-plc-stop]').forEach(b => b.onclick = () => api('POST', '/api/jobs/' + b.dataset.plcStop + '/stop', {}));
  box.querySelectorAll('[data-plc-mstop]').forEach(b => b.onclick = () => { if (confirm('Fermare la missione?')) api('POST', '/api/missions/' + b.dataset.plcMstop + '/stop', {}); });
}

function renderElencoAgenti(box) {
  const cards = (state.agents || []).map(a => {
    const stato = a.enabled === false ? 'spento' : (a.ready ? 'pronto' : 'non pronto');
    return `<button class="riquadro clic card-agente" data-agent="${a.id}" type="button">
      <div class="iniziali">${esc((a.name || '?').slice(0, 2).toUpperCase())}</div>
      <b>${esc(a.name)}</b>
      <div style="font-size:11.5px;color:var(--muted)">${esc(a.role || '')}</div>
      <div style="font-size:11px;color:var(--muted-2)">${esc((a.provider || '') + (a.model ? '/' + a.model : ''))}</div>
      <div style="font-size:11px;color:${stato === 'pronto' ? 'var(--ok)' : stato === 'spento' ? 'var(--muted)' : 'var(--ko)'}">${stato}</div>
      <div style="font-size:11px;color:var(--muted)">$${(a.costUsd || 0).toFixed(4)}</div>
    </button>`;
  }).join('');
  box.innerHTML = `<div class="row" style="margin-bottom:14px"><span class="sez-etichetta">Agenti</span>
      <span class="spacer"></span><button class="primary" data-nuovo-agente>+ Nuovo agente</button></div>
    <div class="griglia-pagina">${cards || '<div class="void">Nessun agente.</div>'}</div>`;
  box.querySelectorAll('[data-agent]').forEach(n => n.onclick = () => select('agent', n.dataset.agent));
  const nuovo = box.querySelector('[data-nuovo-agente]');
  if (nuovo) nuovo.onclick = () => ospita('squadra', 'agenti', agentForm);
}

function renderElencoStanze(box) {
  const cards = (state.rooms || []).map(r => `
    <button class="riquadro clic card-agente" data-room="${r.id}" type="button">
      <div class="iniziali">${esc((r.name || '?').slice(0, 2).toUpperCase())}</div>
      <b>${esc(r.name)}</b>
      <div style="font-size:11.5px;color:var(--muted)">${esc((r.members || []).map(agentName).join(', ') || 'nessuno')}</div>
      <div style="font-size:11px;color:var(--muted-2)">modalità ${esc(r.mode || 'manuale')}</div>
    </button>`).join('');
  box.innerHTML = `<div class="row" style="margin-bottom:14px"><span class="sez-etichetta">Stanze</span>
      <span class="spacer"></span><button class="primary" data-nuova-stanza>+ Nuova stanza</button></div>
    <div class="griglia-pagina">${cards || '<div class="void">Nessuna stanza.</div>'}</div>`;
  box.querySelectorAll('[data-room]').forEach(n => n.onclick = () => select('room', n.dataset.room));
  const nuovo = box.querySelector('[data-nuova-stanza]');
  if (nuovo) nuovo.onclick = () => ospita('squadra', 'stanze', roomForm);
}

function renderElencoMissioni(box) {
  const cards = (state.missions || []).map(m => {
    const stato = m.running ? 'in corso' : (m.closed === false ? 'interrotta' : 'conclusa');
    const azioni = m.running
      ? `<button class="ghost" data-mstop="${m.id}">Ferma</button>`
      : (!m.running && m.closed === false ? `<button class="ghost" data-mresume="${m.id}">Riprendi</button>` : '');
    return `<div class="card-agente">
      <button class="riquadro clic" data-mission="${m.id}" type="button">
        <b>${esc(m.objective || m.title || 'missione')}</b>
        <div style="font-size:11.5px;color:var(--muted)">${stato}</div>
        <div style="font-size:11px;color:var(--muted-2)">${esc(m.boss || '')} · ${num(m.messages)} passaggi</div>
      </button>
      <div class="row" style="margin-top:4px">${azioni}</div>
    </div>`;
  }).join('');
  box.innerHTML = `<div class="row" style="margin-bottom:14px"><span class="sez-etichetta">Missioni</span>
      <span class="spacer"></span><button class="primary" data-nuova-missione>+ Affida una missione</button></div>
    <div class="griglia-pagina">${cards || '<div class="void">Nessuna missione.</div>'}</div>`;
  box.querySelectorAll('[data-mission]').forEach(n => n.onclick = () => select('mission', n.dataset.mission));
  box.querySelectorAll('[data-mstop]').forEach(b => b.onclick = () => api('POST', '/api/missions/' + b.dataset.mstop + '/stop', {}));
  box.querySelectorAll('[data-mresume]').forEach(b => b.onclick = () => api('POST', '/api/missions/' + b.dataset.mresume + '/resume', {}));
  const nuovo = box.querySelector('[data-nuova-missione]');
  if (nuovo) nuovo.onclick = () => ospita('auto', 'missioni', missionForm);
}

// ------------------------------------------------------- ricerca dei comandi
let comandi = [];
let cmdSel = 0;

const NOMI_VECCHI = [
  ['+ agente', 'squadra', 'agenti'],
  ['+ stanza', 'squadra', 'stanze'],
  ['+ missione', 'auto', 'missioni'],
  ['chiavi', 'impost', 'chiavi'],
  ['chiavi api', 'impost', 'api'],
  ['esporta', 'impost', 'esporta'],
  ['connettori', 'squadra', 'connettori'],
  ['file', 'progetto', 'file'],
  ['terminale', 'progetto', 'terminale'],
  ['cerca', 'conv', 'cerca'],
  ['cerca codice', 'progetto', 'codice'],
  ['confronto', 'qualita', 'confronto'],
  ['orari', 'auto', 'orari'],
  ['modelli', 'squadra', 'modelli'],
  ['costi e consumi', 'controllo', 'costi'],
  ["osservabilita' · tracciato", 'qualita', 'osservabilita'],
  ['conoscenza', 'progetto', 'conoscenza'],
  ['flussi di lavoro', 'auto', 'flussi'],
  ['pannello', 'controllo', 'permessi'],
  ['generale', 'impost', 'generale'],
  ['agenti', 'controllo', 'permessi'],
  ['limiti', 'controllo', 'limiti'],
  ['registro', 'controllo', 'registro'],
  ['firmato', 'controllo', 'firmato'],
  ['codice', 'progetto', 'proposte'],
  ['materiale', 'progetto', 'materiale'],
  ['valutazione', 'qualita', 'valutazione'],
  ['tracce', 'qualita', 'tracce'],
  ['metrica', 'qualita', 'arena'],
  ['utenti', 'impost', 'utenti'],
];

function costruisciComandi() {
  const voci = [];
  for (const [chiave] of Object.entries(PAGINE)) {
    const [sez, pag] = chiave.split('/');
    if (pag === 'utenti' && !eAmministratore()) continue;
    const s = sezioneDi(sez);
    const p = (s.pagine || []).find(x => x[0] === pag);
    voci.push({ etichetta: p ? p[1] : pag, descrizione: s ? s.descr : '', dove: `${s ? s.nome : sez} › ${p ? p[1] : pag}`, azione: () => vai(sez, pag) });
  }
  for (const n of NUOVO) voci.push({ etichetta: n.etichetta, descrizione: 'nuovo', dove: 'Nuovo', azione: n.azione });
  voci.push({ etichetta: 'Tira il freno / Togli il freno', descrizione: 'ferma o riavvia il lavoro', dove: 'Barra in alto', azione: async () => { await caricaPannello(); await api('POST', '/api/settings', {key: 'pausa', value: !state.paused}); } });
  voci.push({ etichetta: 'Svuota gli avvisi', descrizione: 'cancella gli avvisi letti', dove: 'Barra in alto', azione: () => api('POST', '/api/alerts/clear', {}) });
  voci.push({ etichetta: 'Espandi o riduci la coda', descrizione: 'mostra o nasconde la lista', dove: 'Coda', azione: () => { const c = $('coda'); if (c) c.classList.toggle('chiusa'); } });
  voci.push({ etichetta: 'Modalità esperto', descrizione: 'mostra i campi avanzati', dove: 'Barra di stato', azione: () => { const t = $('expertToggle'); if (t) { t.checked = !t.checked; t.onchange(); } } });
  voci.push({ etichetta: 'Esporta conversazioni', descrizione: 'scarica JSON o CSV', dove: 'Impostazioni', azione: () => vai('impost', 'esporta') });
  for (const [nome, sez, pag] of NOMI_VECCHI) {
    if (pag === 'utenti' && !eAmministratore()) continue;
    const s = sezioneDi(sez);
    const p = (s.pagine || []).find(x => x[0] === pag);
    voci.push({ etichetta: nome, descrizione: 'pagina', dove: `${s ? s.nome : sez} › ${p ? p[1] : pag}`, azione: () => vai(sez, pag), alias: true });
  }
  return voci;
}

function apriRicerca() {
  const win = $('cmdwin');
  if (!win) return;
  win.classList.remove('hidden');
  $('cmdQ').value = '';
  cmdSel = 0;
  filtraComandi('');
  $('cmdQ').focus();
}

function normalizza(t) {
  return (t || '').toLowerCase().normalize('NFD').replace(/\p{M}/gu, '')
    .replace(/[^a-z0-9]+/g, ' ').replace(/\s+/g, ' ').trim();
}

function punteggioVoce(voce, parole) {
  const eti = normalizza(voce.etichetta);
  const dove = normalizza(voce.dove);
  const desc = normalizza(voce.descrizione);
  let punti = 0;
  for (const p of parole) {
    if (eti.includes(p)) punti += 100;
    else if (dove.includes(p)) punti += 10;
    else if (desc.includes(p)) punti += 1;
    else return -1;
  }
  // i nomi della vecchia griglia e delle schede, quando combaciano esattamente,
  // battono una pagina che li contiene solo in parte (es. «agenti» → Permessi).
  if (voce.alias && eti === parole.join(' ')) punti += 1;
  return punti;
}

function cercaComandi(q) {
  const parole = normalizza(q).split(' ').filter(Boolean);
  return comandi
    .map((c, i) => ({c, i, s: punteggioVoce(c, parole)}))
    .filter(x => x.s >= 0)
    .sort((a, b) => (b.s - a.s) || (a.i - b.i))
    .slice(0, 60)
    .map(x => x.c);
}

function filtraComandi(q) {
  const risultati = cercaComandi(q);
  const ris = $('cmdRis');
  ris.innerHTML = risultati.length
    ? risultati.map((c, i) => `<div class="voce${i === cmdSel ? ' sel' : ''}" data-cmd="${i}"><b>${esc(c.etichetta)}</b><span style="color:var(--muted);font-size:11px">${esc(c.descrizione)}</span><span class="dove">${esc(c.dove)}</span></div>`).join('')
    : '<div class="void">Nessun comando trovato.</div>';
  ris.querySelectorAll('[data-cmd]').forEach(n => n.onclick = () => eseguiComando(Number(n.dataset.cmd)));
  ris.dataset.filtrati = String(risultati.length);
}

function eseguiComando(i) {
  const voce = cercaComandi($('cmdQ').value)[i];
  if (voce) { chiudiRicerca(); voce.azione(); }
}

function chiudiRicerca() { const w = $('cmdwin'); if (w) w.classList.add('hidden'); }

// ----------------------------------------------------- barra in alto e avvio
function avviaGuscio() {
  comandi = costruisciComandi();
  caricaPannello();
  setInterval(caricaPannello, 60000);
  $('frenoBtn').onclick = async () => { await caricaPannello(); await api('POST', '/api/settings', {key: 'pausa', value: !state.paused}); };
  $('fasciaFrenoBtn').onclick = async () => { await api('POST', '/api/settings', {key: 'pausa', value: false}); };
  $('cmdBtn').onclick = apriRicerca;
  $('permBtn').onclick = () => vai('controllo', 'permessi');
  $('alertBtn').onclick = async (ev) => {
    ev.stopPropagation();
    const d0 = $('alertDrop'); if (d0) { d0.remove(); return; }
    const dati = await api('GET', '/api/alerts');
    const elenco = (dati.alerts || []).slice(0, 10);
    const d = document.createElement('div');
    d.id = 'alertDrop';
    d.style.cssText = 'position:fixed;top:60px;right:16px;z-index:130;width:320px;background:var(--card);border:1px solid var(--line-strong);border-radius:10px;padding:12px;box-shadow:0 20px 50px -20px rgba(0,0,0,.9)';
    d.innerHTML = `<div style="font-family:var(--label);font-size:11px;letter-spacing:.12em;text-transform:uppercase;color:var(--muted);margin-bottom:8px">Avvisi</div>
      ${elenco.map(a => `<div style="border-top:1px solid var(--line);padding:6px 0;font-size:12px"><b>${esc(a.tipo)}</b> <span style="color:var(--muted)">${esc(a.testo)}</span></div>`).join('') || '<div class="void">Nessun avviso.</div>'}
      <button class="ghost" style="margin-top:8px" id="alertSvuota">svuota</button>`;
    document.body.appendChild(d);
    $('alertSvuota').onclick = async (e) => { e.stopPropagation(); await api('POST', '/api/alerts/clear', {}); d.remove(); };
  };
  document.addEventListener('click', (ev) => {
    const d = $('alertDrop');
    if (!d) return;
    if (d.contains(ev.target) || ev.target === $('alertBtn') || $('alertBtn').contains(ev.target)) return;
    d.remove();
  });
  document.addEventListener('keydown', (ev) => {
    if (ev.key === 'Escape') { const d = $('alertDrop'); if (d) d.remove(); }
  });
  $('nuovoBtn').onclick = () => {
    const d0 = $('nuovoDrop'); if (d0) { d0.remove(); return; }
    const d = document.createElement('div');
    d.id = 'nuovoDrop';
    d.style.cssText = 'position:fixed;left:250px;bottom:60px;z-index:130;width:220px;background:var(--card);border:1px solid var(--line-strong);border-radius:10px;padding:8px;box-shadow:0 20px 50px -20px rgba(0,0,0,.9)';
    d.innerHTML = NUOVO.map((n, i) => `<button class="menu-item" data-nuovo="${i}" type="button"><span>${esc(n.etichetta)}</span></button>`).join('');
    document.body.appendChild(d);
    d.querySelectorAll('[data-nuovo]').forEach(b => b.onclick = () => { d.remove(); NUOVO[Number(b.dataset.nuovo)].azione(); });
  };
  $('cmdQ').addEventListener('input', () => { cmdSel = 0; filtraComandi($('cmdQ').value); });
  $('cmdQ').addEventListener('keydown', (ev) => {
    const n = Number($('cmdRis').dataset.filtrati || 0);
    if (ev.key === 'ArrowDown') { cmdSel = Math.min(n - 1, cmdSel + 1); filtraComandi($('cmdQ').value); ev.preventDefault(); }
    else if (ev.key === 'ArrowUp') { cmdSel = Math.max(0, cmdSel - 1); filtraComandi($('cmdQ').value); ev.preventDefault(); }
    else if (ev.key === 'Enter') { eseguiComando(cmdSel); ev.preventDefault(); }
    else if (ev.key === 'Escape') chiudiRicerca();
  });
  $('cmdwin').onclick = (e) => { if (e.target === $('cmdwin')) chiudiRicerca(); };
  document.addEventListener('keydown', (ev) => {
    if ((ev.ctrlKey || ev.metaKey) && (ev.key === 'k' || ev.key === 'K')) { ev.preventDefault(); apriRicerca(); }
  });
  window.addEventListener('popstate', () => {
    const h = (location.hash || '').replace(/^#\//, '');
    if (h && PAGINE[h]) { const p = h.split('/'); vai(p[0], p[1], {storia: false}); }
  });
  const h = (location.hash || '').replace(/^#\//, '');
  const salvata = localStorage.getItem('hub.nav');
  const partenza = (h && PAGINE[h]) ? h : (salvata && PAGINE[salvata] ? salvata : 'plancia/oggi');
  const p = partenza.split('/');
  vai(p[0], p[1], {storia: false});
}

// Modalita' esperto: un interruttore che tiene aperti i pannelli «avanzate».
// La scelta resta nel browser e vale per tutte le prossime visite.
function applyExpert() {
  const on = localStorage.getItem('hub.expert') === '1';
  document.body.classList.toggle('esperto', on);
  if ($('expertToggle')) $('expertToggle').checked = on;
}
$('expertToggle').onchange = () => {
  localStorage.setItem('hub.expert', $('expertToggle').checked ? '1' : '0');
  applyExpert();
};
applyExpert();
loadOptions();
connect();
avviaGuscio();
