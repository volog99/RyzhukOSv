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
  html.indexOf('\nfunction motivoLetturaPannello'));
const button = {};
const form = {dataset: {woPath: '/order', woOk: 'Incarico registrato.'},
  querySelectorAll: () => [button], isConnected: true};
const box = {querySelectorAll: () => [form], isConnected: true};
const feedback = {focus() {}};
let title = 'Guida';
let sequence = 0;
const calls = [];
const updates = [];
vm.runInNewContext(key + handler.slice(0, handler.lastIndexOf('}')), {
  box, feedback, base: '/api/operating/handoffs',
  crypto: { getRandomValues: arr => arr.fill(++sequence) },
  FormData: class { *[Symbol.iterator]() { yield ['titolo', title]; } },
  assistantFetch: (method, path, values) => new Promise(resolve => calls.push({path, values, resolve})),
  consegneOperative: async (_box, label) => updates.push(label),
});
const submit = () => form.onsubmit({preventDefault() {}});
(async () => {
  const first = submit();
  await submit();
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
  assert.notEqual(calls[3].values.submissionId, calls[4].values.submissionId);
  calls[4].resolve({status: 0, data: {}});
  await proposal;
  const proposedAgain = submit();
  assert.equal(calls[4].values.submissionId, calls[5].values.submissionId);
  calls[5].resolve({status: 201, data: {proposalId: 'consegna-salvata'}});
  await proposedAgain;
  assert.equal(updates.at(-1), 'Proposta registrata.');
})().catch(err => { console.error(err); process.exitCode = 1; });
""", text=True, check=True, timeout=10)

    def test_change_review_sends_visible_revision_and_stops_on_conflict(self):
        html = Path(__file__).resolve().parents[1] / "ryzhuk_os" / "web" / "index.html"
        subprocess.run(["node", "-", str(html)], input=r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const html = fs.readFileSync(process.argv[2], 'utf8');
const handler = html.slice(html.indexOf("  for (const form of root.querySelectorAll('form[data-df-create]"),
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
