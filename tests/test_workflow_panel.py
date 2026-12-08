"""Optional script-level regression checks; no browser/device required."""

import shutil
import subprocess
import unittest
from pathlib import Path


@unittest.skipUnless(shutil.which("node"), "Node non disponibile")
class WorkflowPanelTests(unittest.TestCase):
    def test_loads_latest_selection_and_shows_errors_instead_of_empty_state(self):
        html = Path(__file__).resolve().parents[1] / "ryzhuk_os" / "web" / "index.html"
        subprocess.run(["node", "-", str(html)], input=r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const html = fs.readFileSync(process.argv[2], 'utf8');
const esc = html.match(/^const esc = .*;$/m)[0];
const code = html.slice(html.indexOf('function motivoLetturaPannello'),
  html.indexOf('async function grafoPanel()'));
const select = {value: 'ordine/vecchio'};
const button = {};
const output = {innerHTML: '', isConnected: true, replaceChildren() { this.innerHTML = ''; }};
const feedback = {};
const form = {querySelector: kind => kind === 'select' ? select : button};
const requests = [];
let hidden = false;
vm.runInNewContext(esc + '\n' + code + '\ncollegaCronologiaWorkflow(form, output, feedback);', {
  form, output, feedback, modoPagina: () => false, $: () => ({classList: {contains: () => hidden}}),
  assistantFetch: (_method, url) => new Promise(resolve => requests.push({url, resolve})),
});
const submit = () => form.onsubmit({preventDefault() {}});
(async () => {
  const prior = submit();
  assert.ok(requests[0].url.endsWith('ordine%2Fvecchio&summary=1'));
  select.value = 'nuovo';
  select.onchange();
  const active = submit();
  requests[0].resolve({status: 200, data: {checkpoints: [], transitions: []}});
  await prior;
  assert.equal(button.disabled, true);
  assert.match(feedback.textContent, /Caricamento/);
  requests[1].resolve({status: 200, data: {
    checkpoints: [{position: 5, status: 'running'}, {position: 2, status: 'planned'}],
    transitions: [{targetStatus: 'running', actor: '<b>Operatore</b>', reason: 'Esempio'}],
  }});
  await active;
  assert.equal(button.disabled, false);
  assert.match(output.innerHTML, /Ultimo stato salvato:.*In corso/);
  assert.match(output.innerHTML, /&lt;b&gt;Operatore&lt;\/b&gt;/);
  assert.doesNotMatch(output.innerHTML, /<b>Operatore/);
  const retry = submit();
  requests[2].resolve({status: 503, data: {}});
  await retry;
  assert.match(feedback.textContent, /Impossibile/);
  assert.equal(output.innerHTML, '');
  assert.equal(button.disabled, false);
  const denied = submit();
  requests[3].resolve({status: 403, data: {error: 'Permesso negato'}});
  await denied;
  assert.equal(feedback.textContent, 'Permesso negato');
  const offline = submit();
  requests[4].resolve({status: 0, data: {}});
  await offline;
  assert.match(feedback.textContent, /Server non raggiungibile/);
  const closed = submit();
  hidden = true;
  requests[5].resolve({status: 200, data: {checkpoints: [], transitions: []}});
  await closed;
  assert.equal(output.innerHTML, '');
})().catch(err => { console.error(err); process.exitCode = 1; });
""", text=True, check=True, timeout=10)

    def test_creation_retry_keeps_key_and_only_unchanged_payload_reuses_it(self):
        html = Path(__file__).resolve().parents[1] / "ryzhuk_os" / "web" / "index.html"
        subprocess.run(["node", "-", str(html)], input=r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const html = fs.readFileSync(process.argv[2], 'utf8');
const key = html.slice(html.indexOf('const workOrderDraftSubmissions'), html.indexOf('async function consegneOperative'));
const handler = html.slice(html.indexOf("  for (const form of box.querySelectorAll('form[data-wo-path]'))"),
  html.indexOf('\nfunction collegaRiletturaConsegna'));
const button = {};
const form = {dataset: {woPath: '/order', woOk: 'Incarico registrato.'},
  querySelectorAll: () => [button], isConnected: true};
const otherButton = {};
const otherForm = {dataset: {woPath: '/wo-2/finish-saved', woFinish: '3'},
  querySelectorAll: () => [otherButton], isConnected: true};
const box = {querySelector: () => null, querySelectorAll: () => [form, otherForm], isConnected: true};
const feedback = {focus() {}};
let title = 'Guida';
let sequence = 0;
const calls = [];
const updates = [];
vm.runInNewContext(key + handler.slice(0, handler.lastIndexOf('}')), {
  box, feedback, base: '/api/operating/handoffs',
  proposalControls: null, orderById: new Map([['wo-1', {revision: 4}]]),
  crypto: { getRandomValues: arr => arr.fill(++sequence) },
  FormData: class { *[Symbol.iterator]() { yield ['titolo', title]; yield ['incarico', 'wo-1']; } },
  assistantFetch: (method, path, values) => new Promise(resolve => calls.push({path, values, resolve})),
  consegneOperative: async (_box, label) => updates.push(label),
});
const submit = () => form.onsubmit({preventDefault() {}});
(async () => {
  const first = submit();
  await submit();
  await otherForm.onsubmit({preventDefault() {}});
  assert.equal(calls.length, 1);
  assert.equal(calls[0].path, '/api/operating/handoffs/order');
  calls[0].resolve({status: 0, data: {}});
  await first;
  assert.match(feedback.textContent, /Puoi riprovare/);
  const retry = submit();
  assert.equal(calls[0].values.submissionId, calls[1].values.submissionId);
  calls[1].resolve({status: 201, data: {order: {id: 'ordine-salvato'}}});
  await retry;
  assert.deepEqual(updates, ['Incarico registrato.']);
  const next = submit();
  assert.notEqual(calls[1].values.submissionId, calls[2].values.submissionId);
  calls[2].resolve({status: 0, data: {}});
  await next;
  title = 'Altro';
  const changed = submit();
  assert.notEqual(calls[2].values.submissionId, calls[3].values.submissionId);
  calls[3].resolve({status: 400, data: {error: 'Non salvato'}});
  await changed;
  assert.equal(feedback.textContent, 'Non salvato');
  form.dataset.woPath = '';
  form.dataset.woOk = 'Proposta registrata.';
  const proposal = submit();
  assert.equal(calls[4].path, '/api/operating/handoffs');
  assert.equal(calls[4].values.expectedRevision, 4);
  assert.notEqual(calls[3].values.submissionId, calls[4].values.submissionId);
  calls[4].resolve({status: 0, data: {}});
  await proposal;
  const proposedAgain = submit();
  assert.equal(calls[4].values.submissionId, calls[5].values.submissionId);
  calls[5].resolve({status: 201, data: {proposalId: 'consegna-salvata'}});
  await proposedAgain;
  assert.equal(updates.at(-1), 'Proposta registrata.');
  const explicitAction = otherForm.onsubmit({preventDefault() {}});
  assert.equal(calls.length, 7);
  assert.equal(calls[6].path, '/api/operating/handoffs/wo-2/finish-saved');
  assert.equal(calls[6].values.position, 3);
  calls[6].resolve({status: 200, data: {}});
  await explicitAction;
})().catch(err => { console.error(err); process.exitCode = 1; });
""", text=True, check=True, timeout=10)

    def test_change_review_sends_visible_revision_and_stops_on_conflict(self):
        html = Path(__file__).resolve().parents[1] / "ryzhuk_os" / "web" / "index.html"
        subprocess.run(["node", "-", str(html)], input=r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const html = fs.readFileSync(process.argv[2], 'utf8');
const handler = html.slice(html.indexOf("  const forms = [...root.querySelectorAll('form[data-df-create]"),
  html.indexOf('\nconst workOrderDraftSubmissions'));
const button = {};
const form = {dataset: {dfChange: 'modifica-1', dfRevision: '14'},
  querySelectorAll: () => [button], hasAttribute: () => false};
const root = {querySelectorAll: () => [form]};
const feedback = {focus() {}};
const reload = {hidden: true};
const calls = [];
const note = 'Un dettaglio da correggere';
vm.runInNewContext(handler.slice(0, handler.lastIndexOf('}')), {
  root, feedback, reload,
  FormData: class { *[Symbol.iterator]() { yield ['action', 'review-no']; yield ['note', note]; } },
  assistantFetch: async (method, path, values) => {
    calls.push({path, values});
    return {status: 409, data: {error: 'Rileggi lo stato'}};
  },
  pannelloAncoraVisibile: () => true,
});
const send = () => form.onsubmit({preventDefault() {}});
(async () => {
  await send();
  assert.equal(calls[0].path, '/api/dogfood/step');
  assert.equal(calls[0].values.id, 'modifica-1');
  assert.equal(calls[0].values.revision, 14);
  assert.equal(calls[0].values.note, note);
  assert.equal(calls[0].values.approved, false);
  assert.equal(button.disabled, true);
  assert.equal(reload.hidden, false);
  assert.equal(feedback.textContent, 'Rileggi lo stato');
  await send();
  assert.equal(calls.length, 1);
})().catch(err => { console.error(err); process.exitCode = 1; });
""", text=True, check=True, timeout=10)

    def test_change_step_and_read_retry_preserve_unsent_proposal_without_sending_it(self):
        html = Path(__file__).resolve().parents[1] / "ryzhuk_os" / "web" / "index.html"
        subprocess.run(["node", "-", str(html)], input=r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const html = fs.readFileSync(process.argv[2], 'utf8');
const code = html.slice(html.indexOf('async function dogfoodingPanel'),
  html.indexOf('const workOrderDraftSubmissions'));
const result = {status: 200, data: {viewer: {username: 'autore'}, changes: [
  {author: 'autore', id: 'm1', revision: 3, stage: 'proposed'},
]}};
let nodes, sheet, proposal, step;
const gets = [result, {status: 503, data: {}}, result, result];
const posts = [];
function form(create) {
  const button = {};
  return {button, dataset: {dfChange: 'm1', dfRevision: '3'},
    hasAttribute: () => create,
    elements: create ? {branch: {value: ''}, description: {value: ''}} : {},
    querySelectorAll: selector => selector.endsWith(':not(:disabled)') && button.disabled ? [] : [button]};
}
function openModal(markup) {
  if (markup.includes('dfLoading')) {
    nodes = {dfLoading: {}, dfRiprovaLettura: {hidden: true}};
  } else {
    proposal = form(true);
    step = form(false);
    sheet = {querySelector: () => proposal, querySelectorAll: () => [proposal, step]};
    nodes = {sheet, dfEsito: {focus() {}}, dfRicarica: {hidden: true}};
  }
}
const panel = vm.runInNewContext(code + '\ndogfoodingPanel', {
  openModal, $: id => nodes[id], esc: String, pannelloAncoraVisibile: () => true,
  motivoLetturaPannello: (_res, fallback) => fallback,
  FormData: class {
    constructor(form) { this.form = form; }
    *[Symbol.iterator]() {
      if (this.form.hasAttribute()) {
        for (const [key, input] of Object.entries(this.form.elements)) yield [key, input.value];
      } else {
        yield ['action', 'branch'];
      }
    }
  },
  assistantFetch: async (method, path, body) => method === 'GET' ? gets.shift() :
    new Promise(resolve => posts.push({path, body, resolve})),
});
const ev = {preventDefault() {}};
(async () => {
  await panel();
  proposal.elements.branch.value = 'bozza';
  proposal.elements.description.value = 'Testo da non perdere';
  const save = step.onsubmit(ev);
  assert.equal(proposal.button.disabled, true);
  assert.equal(nodes.dfRicarica.disabled, true);
  await proposal.onsubmit(ev);
  assert.equal(posts.length, 1);
  assert.equal(posts[0].path, '/api/dogfood/step');
  assert.equal(posts[0].body.revision, 3);
  posts[0].resolve({status: 200});
  await save;
  assert.equal(nodes.dfRiprovaLettura.hidden, false);
  await nodes.dfRiprovaLettura.onclick();
  assert.equal(proposal.elements.branch.value, 'bozza');
  assert.equal(proposal.elements.description.value, 'Testo da non perdere');
  assert.equal(posts.length, 1);
  const create = proposal.onsubmit(ev);
  assert.equal(posts[1].path, '/api/dogfood/create');
  assert.equal(posts[1].body.description, 'Testo da non perdere');
  posts[1].resolve({status: 201});
  await create;
  assert.equal(proposal.elements.description.value, '');
})().catch(err => { console.error(err); process.exitCode = 1; });
""", text=True, check=True, timeout=10)

    def test_memory_reference_fills_only_matching_draft_without_sending_or_overwriting(self):
        html = Path(__file__).resolve().parents[1] / "ryzhuk_os" / "web" / "index.html"
        subprocess.run(["node", "-", str(html)], input=r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const html = fs.readFileSync(process.argv[2], 'utf8');
const code = html.slice(html.indexOf('function collegaFontiConsegna('),
  html.indexOf('function motivoLetturaPannello('));
const node = () => ({
  children: [], isConnected: true, textContent: '',
  append(...children) { this.children.push(...children); },
  replaceChildren() { this.children.length = 0; },
  setAttribute(name, val) { this[name] = val; },
  focus() { this.focused = true; },
});
const status = node(), list = node(), searchButton = node();
const memory = {querySelector: selector => ({
  '[data-wo-memory-status]': status, '[data-wo-memory-list]': list, button: searchButton,
})[selector]};
const order = {value: 'secondo', addEventListener(_type, cb) { this.change = cb; }};
const field = {...node(), value: '', maxLength: 400};
const details = {open: false};
const proposal = {elements: {namedItem: name => name === 'incarico' ? order : field},
  closest: () => details};
const box = {querySelector: selector => selector === '[data-wo-memory]' ? memory : proposal};
const requests = [];
let searchedOrder = 'primo/1';
vm.runInNewContext(code + 'collegaFontiConsegna(box, "/api/operating/handoffs");', {
  box, document: {createElement: node},
  FormData: class {
    get(name) { return name === 'incarico' ? searchedOrder : 'verbale'; }
  },
  assistantFetch: (method, path) => new Promise(resolve => requests.push({method, path, resolve})),
});
const submit = () => memory.onsubmit({preventDefault() {}});
const item = {title: 'Verbale', reference: 'memoria:id@3', status: 'active'};
(async () => {
  const old = submit();
  searchedOrder = 'primo/2';
  memory.oninput();
  const current = submit();
  requests[0].resolve({status: 200, data: {references: [item]}});
  await old;
  assert.equal(list.children.length, 0);
  assert.match(requests[1].path, /primo%2F2.*q=verbale/);
  requests[1].resolve({status: 200, data: {references: [
    item, {title: 'Vecchio verbale', reference: 'memoria:id@2', status: 'deprecated'},
  ]}});
  await current;
  const [first, deprecated] = list.children;
  assert.equal(deprecated.children.some(child => child?.type === 'button'), false);
  const use = first.children.at(-1);
  assert.equal(use.type, 'button');
  assert.match(use['aria-label'], /Verbale/);
  use.onclick();
  assert.match(status.textContent, /stesso incarico/);
  assert.equal(field.value, '');
  order.value = searchedOrder;
  order.change();
  field.value = 'guida.md';
  use.onclick();
  assert.equal(field.value, 'guida.md');
  field.value = '';
  use.onclick();
  assert.equal(field.value, item.reference);
  assert.equal(details.open, true);
  assert.equal(field.focused, true);
  order.value = 'altro';
  order.change();
  assert.equal(field.value, '');
  memory.oninput();
  order.value = searchedOrder;
  order.change();
  use.onclick();
  assert.equal(field.value, '');
  assert.deepEqual(requests.map(r => r.method), ['GET', 'GET']);
})().catch(err => { console.error(err); process.exitCode = 1; });
""", text=True, check=True, timeout=10)

    def test_handoff_conflict_reads_the_new_order_without_resending_or_losing_draft(self):
        html = Path(__file__).resolve().parents[1] / "ryzhuk_os" / "web" / "index.html"
        subprocess.run(["node", "-", str(html)], input=r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const html = fs.readFileSync(process.argv[2], 'utf8');
const code = html.slice(html.indexOf('function collegaRiletturaConsegna('),
  html.indexOf('function collegaFontiConsegna('));
const orderSelect = {value: 'ordine', selectedOptions: [{}],
  addEventListener(_type, change) { this.change = change; }};
const receiverSelect = {value: '', options: [], replaceChildren(...opts) {
  this.options = opts; this.value = opts[0]?.value || '';
}};
const submit = {};
const reload = {isConnected: true};
const feedback = {focus() {}};
const summary = {value: 'Testo da conservare'};
const elements = {incarico: orderSelect, destinatario: receiverSelect, riepilogo: summary};
const proposal = {elements: {namedItem: name => elements[name]},
  querySelector: selector => selector === '[data-wo-reload]' ? reload : submit};
const orderById = new Map([
  ['ordine', {id: 'ordine', state: 'assigned', revision: 1, assignedAgent: 'a', title: 'Guida'}],
  ['altro', {id: 'altro', state: 'assigned', revision: 1, assignedAgent: 'b', title: 'Altro'}],
]);
const agents = [{id: 'a', name: 'Ada', enabled: true}, {id: 'b', name: 'Bruno', enabled: true}];
const requests = [];
const controls = vm.runInNewContext(code
  + 'collegaRiletturaConsegna(box, "/api/operating/handoffs", orderById, feedback, agents);', {
  box: {querySelector: () => proposal}, orderById, feedback, agents,
  Option: class { constructor(label, value) { this.label = label; this.value = value; } },
  motivoLetturaPannello: (_response, fallback) => fallback,
  assistantFetch: (method, path) => new Promise(resolve => requests.push({method, path, resolve})),
});
(async () => {
  assert.equal(submit.disabled, false);
  assert.equal(receiverSelect.value, 'b');
  controls.markConflict('ordine');
  assert.equal(reload.hidden, false);
  assert.equal(submit.disabled, true);
  assert.equal(controls.isBlocked('ordine'), true);
  const old = reload.onclick();
  orderSelect.value = 'altro';
  orderSelect.change();
  requests[0].resolve({status: 200, data: {orders: [], agents}});
  await old;
  assert.equal(submit.disabled, false);
  assert.equal(reload.hidden, true);
  assert.equal(orderById.get('ordine').revision, 1);
  orderSelect.value = 'ordine';
  orderSelect.change();
  const unavailable = reload.onclick();
  requests[1].resolve({status: 200, data: {orders: [], agents}});
  await unavailable;
  assert.equal(submit.disabled, true);
  assert.match(feedback.textContent, /non è più disponibile/);
  const refreshed = reload.onclick();
  requests[2].resolve({status: 200, data: {orders: [
    {id: 'ordine', state: 'assigned', revision: 2, assignedAgent: 'b', title: 'Guida'},
  ], agents}});
  await refreshed;
  assert.equal(orderById.get('ordine').revision, 2);
  assert.equal(orderSelect.selectedOptions[0].textContent, 'Guida · Bruno');
  assert.deepEqual(receiverSelect.options.map(opt => opt.value), ['a']);
  assert.match(feedback.textContent, /Verifica il destinatario/);
  assert.equal(summary.value, 'Testo da conservare');
  assert.equal(controls.isBlocked('ordine'), false);
  assert.deepEqual(requests.map(r => [r.method, r.path]), [
    ['GET', '/api/operating/handoffs'], ['GET', '/api/operating/handoffs'],
    ['GET', '/api/operating/handoffs'],
  ]);
})().catch(err => { console.error(err); process.exitCode = 1; });
""", text=True, check=True, timeout=10)

    def test_handoff_list_retry_retains_confirmed_save_and_only_reads(self):
        html = Path(__file__).resolve().parents[1] / "ryzhuk_os" / "web" / "index.html"
        subprocess.run(["node", "-", str(html)], input=r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const html = fs.readFileSync(process.argv[2], 'utf8');
const read = html.slice(html.indexOf('const campiBozzaIncarico'),
  html.indexOf('\nfunction collegaRiletturaConsegna'));
const error = html.slice(html.indexOf('function motivoLetturaPannello'),
  html.indexOf('\nfunction collegaCronologiaWorkflow'));
function createForm(agent, values = {}) {
  const fields = Object.fromEntries(['titolo', 'obiettivo', 'riservatezza', 'budgetUsd']
    .map(k => [k, {value: values[k] || ''}]));
  fields.agente = {
    mutableValue: agent,
    get value() { return this.mutableValue; },
    set value(v) { this.mutableValue = v === agent ? v : ''; },
  };
  const details = {open: values.open || false};
  return {fields, details, closest: () => details, elements: {namedItem: k => fields[k]}};
}
let status, retry, markup;
let creation = createForm('agente-sparito',
  {titolo: 'Titolo scritto', obiettivo: 'Obiettivo scritto', riservatezza: 'confidential',
    budgetUsd: '1.50', open: true});
const box = {
  set innerHTML(value) {
    if (status) { status.isConnected = false; retry.isConnected = false; }
    markup = value;
    status = {isConnected: true, focus() {this.focused = true;}};
    retry = {isConnected: true, hidden: true};
    creation = value.includes('data-wo-path="/order"') ? createForm('altro-agente') : null;
  },
  querySelector(sel) {
    if (sel === '[data-wo-read-status]' || sel === '#woEsito') return status;
    if (sel === '[data-wo-read-again]') return retry;
    if (sel === 'form[data-wo-path="/order"]') return creation;
    return null;
  },
  querySelectorAll: () => [],
};
const calls = [];
const context = {
  box, esc: String, collegaRiletturaConsegna() {}, collegaFontiConsegna() {},
  assistantFetch: (method, url) => new Promise(resolve => calls.push({method, url, resolve})),
};
vm.createContext(context);
const start = () => vm.runInContext(error + '\n' + read + `

  const draft = leggiBozzaIncarico(box);
  if (!draft || leggiBozzaIncarico(box, draft.fields) !== null) throw Error('draft capture');
  consegneOperative(box, "Proposta registrata.", draft);`, context);
(async () => {
  const initial = start();
  assert.match(status.textContent, /^Proposta registrata\. Caricamento/);
  assert.match(markup, /role="status"/);
  calls[0].resolve({status: 0, data: {}});
  await initial;
  assert.match(status.textContent, /^Proposta registrata\. Server non raggiungibile/);
  assert.equal(retry.hidden, false);
  const old = retry;
  const again = old.onclick();
  await old.onclick();
  assert.equal(calls.length, 2);
  calls[1].resolve({status: 200, data: {orders: [], agents: []}});
  await again;
  assert.match(status.textContent, /Proposta registrata\. Impossibile leggere/);
  assert.equal(retry.hidden, false);
  const finalRead = retry.onclick();
  calls[2].resolve({status: 200, data: {orders: [],
    agents: [{id: 'altro-agente', name: 'Altro agente', enabled: true}], proposals: []}});
  await finalRead;
  assert.match(markup, /Proposta registrata/);
  assert.equal(status.focused, true);
  assert.match(status.textContent, /scegli un altro agente attivo/);
  assert.equal(creation.details.open, true);
  assert.equal(creation.fields.titolo.value, 'Titolo scritto');
  assert.equal(creation.fields.obiettivo.value, 'Obiettivo scritto');
  assert.equal(creation.fields.budgetUsd.value, '1.50');
  assert.equal(creation.fields.riservatezza.value, 'confidential');
  assert.equal(creation.fields.agente.value, '');
  assert.deepEqual(calls.map(c => [c.method, c.url]), [
    ['GET', '/api/operating/handoffs'], ['GET', '/api/operating/handoffs'],
    ['GET', '/api/operating/handoffs'],
  ]);
})().catch(err => { console.error(err); process.exitCode = 1; });
""", text=True, check=True, timeout=10)
