"""Test nel browser per il guscio (incarico 03b).

Girano solo se Playwright e' importabile e Chromium parte: senza quelle
dipendenze il modulo viene saltato, senza diventare obbligatorio. Le prove
coprono i difetti bloccanti B1-B6 del guscio, che i test sul sorgente non
vedono perche' vivono nel comportamento del browser.
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
import uuid as uuid_module
from http.server import ThreadingHTTPServer
from pathlib import Path

from ryzhuk_os import assistant_proxy, surfaces

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_assistant_proxy_routes import _FakeAssistantService  # noqa: E402

try:
    from playwright.sync_api import Error as PlaywrightError
    from playwright.sync_api import sync_playwright

    _HAS_PLAYWRIGHT = True
except ImportError:  # pragma: no cover
    _HAS_PLAYWRIGHT = False


def _chromium_parte() -> bool:
    """Vero solo se Chromium si avvia davvero, non solo se il modulo c'e'."""
    if not _HAS_PLAYWRIGHT:
        return False
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            browser.close()
        return True
    except Exception:  # noqa: BLE001
        return False


CHROMIUM_OK = _chromium_parte()


def _dismiss_dialog(dialog) -> None:
    """Chiude un dialog nativo; ignora l'errore se la pagina e' gia' altrove."""
    try:
        dialog.dismiss()
    except Exception:  # noqa: BLE001
        pass


# I 30 nomi della vecchia griglia e delle 11 schede, con la pagina nuova a cui
# devono portare. «agenti» e «codice» sono i nomi delle schede del pannello,
# non delle pagine omonime: portano a Controllo › Permessi e a Progetto ›
# Proposte di modifica.
NOMI_PAGINE = (
    ("+ agente", "squadra", "agenti"),
    ("+ stanza", "squadra", "stanze"),
    ("+ missione", "auto", "missioni"),
    ("chiavi", "impost", "chiavi"),
    ("chiavi api", "impost", "api"),
    ("esporta", "impost", "esporta"),
    ("connettori", "squadra", "connettori"),
    ("file", "progetto", "file"),
    ("terminale", "progetto", "terminale"),
    ("cerca", "conv", "cerca"),
    ("cerca codice", "progetto", "codice"),
    ("confronto", "qualita", "confronto"),
    ("orari", "auto", "orari"),
    ("modelli", "squadra", "modelli"),
    ("costi e consumi", "controllo", "costi"),
    ("osservabilita' · tracciato", "qualita", "osservabilita"),
    ("conoscenza", "progetto", "conoscenza"),
    ("flussi di lavoro", "auto", "flussi"),
    ("pannello", "controllo", "permessi"),
    ("generale", "impost", "generale"),
    ("agenti", "controllo", "permessi"),
    ("limiti", "controllo", "limiti"),
    ("registro", "controllo", "registro"),
    ("firmato", "controllo", "firmato"),
    ("codice", "progetto", "proposte"),
    ("materiale", "progetto", "materiale"),
    ("valutazione", "qualita", "valutazione"),
    ("tracce", "qualita", "tracce"),
    ("metrica", "qualita", "arena"),
    ("utenti", "impost", "utenti"),
)

CONTENITORI = {
    "app": "#app",
    "propria": "#paginaPropria",
    "ospitata": "#paginaOspitata",
}

# Attende che l'area pagina smetta di cambiare (un pannello asincrono si disegna
# a piu' riprese) e che le animazioni finite (`.entra`) siano arrivate in fondo:
# misurare a meta' di una dissolvenza darebbe rettangoli falsi.
_JS_QUIETE = """() => new Promise((risolvi) => {
  const corpo = document.getElementById('paginaCorpo');
  let timer = null, chiuso = false;
  const fine = () => {
    if (chiuso) return; chiuso = true; obs.disconnect();
    const anim = document.getAnimations()
      .filter(a => a.effect && a.effect.getTiming().iterations !== Infinity)
      .map(a => a.finished.catch(() => 0));
    Promise.all(anim).then(() => risolvi(true));
  };
  const obs = new MutationObserver(() => { clearTimeout(timer); timer = setTimeout(fine, 250); });
  obs.observe(corpo, {subtree: true, childList: true, characterData: true});
  timer = setTimeout(fine, 250);
  setTimeout(fine, 3000);
})"""

# Verifica di una pagina gia' montata: titolo della testata, elementi
# interattivi visibili nell'area pagina (T-107a, RFC-023 §3.1). Restituisce la
# lista dei difetti in chiaro; vuota se la pagina e' a posto.
_JS_RAGGIUNGIBILITA = """(arg) => {
  const problemi = [];
  const vw = document.documentElement.clientWidth;
  const vh = document.documentElement.clientHeight;
  const corpoEl = document.getElementById('paginaCorpo');
  const corpo = corpoEl.getBoundingClientRect();
  const nome = (el) => {
    const t = (el.innerText || el.value || el.getAttribute('aria-label') || el.title || '')
      .trim().replace(/\\s+/g, ' ').slice(0, 28);
    const cls = typeof el.className === 'string' && el.className.trim()
      ? '.' + el.className.trim().split(/\\s+/).slice(0, 2).join('.') : '';
    return el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') + cls + (t ? ' «' + t + '»' : '');
  };
  const inter = (a, b) => ({
    left: Math.max(a.left, b.left), top: Math.max(a.top, b.top),
    right: Math.min(a.right, b.right), bottom: Math.min(a.bottom, b.bottom),
  });
  if (paginaCorrente !== arg.id) problemi.push('pagina corrente ' + paginaCorrente + ' invece di ' + arg.id);
  const h1 = document.querySelector('#testata h1.ttl');
  if (!h1 || h1.textContent.trim() !== arg.titolo) {
    problemi.push('testata «' + (h1 ? h1.textContent.trim() : 'assente') + '» invece di «' + arg.titolo + '»');
  }
  const SEL = 'button, a[href], input:not([type=hidden]), select, textarea, summary, ' +
    '[role=button], [role=tab], [role=link], [tabindex]:not([tabindex="-1"])';
  const visti = new Set();
  for (const el of corpoEl.querySelectorAll(SEL)) {
    if (el.classList.contains('xterm-helper-textarea')) continue;
    if (el.getClientRects().length === 0) continue;
    const cs = getComputedStyle(el);
    if (cs.visibility !== 'visible' || cs.pointerEvents === 'none') continue;
    const r = el.getBoundingClientRect();
    const chi = nome(el);
    const segnala = (msg) => { const k = msg.split(':')[0] + chi; if (!visti.has(k)) { visti.add(k); problemi.push(msg + ' - ' + chi); } };
    if ((r.width === 0 || r.height === 0) && !(el.type === 'file' || el.type === 'checkbox' || el.type === 'radio')) {
      segnala('area zero'); continue;
    }
    // Contenitori che tagliano: quelli con scorrimento orizzontale rendono
    // raggiungibile cio' che sta oltre; gli altri lo nascondono davvero.
    let regione = inter(r, {left: 0, top: 0, right: vw, bottom: vh});
    regione = inter(regione, corpo);
    let visibileNoScroll = {left: r.left, right: r.right};
    let inScorrimentoX = false;
    if (cs.position !== 'fixed') {
      for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) {
        const pc = getComputedStyle(p);
        if (pc.overflowX === 'visible' && pc.overflowY === 'visible') continue;
        const pr = p.getBoundingClientRect();
        regione = inter(regione, pr);
        if (pc.overflowX === 'auto' || pc.overflowX === 'scroll') inScorrimentoX = true;
        else if (pc.overflowX !== 'visible') {
          visibileNoScroll = {left: Math.max(visibileNoScroll.left, pr.left), right: Math.min(visibileNoScroll.right, pr.right)};
        }
      }
    }
    const larghezza = r.right - r.left;
    if (!inScorrimentoX && (r.left < -1 || r.right > vw + 1)) segnala('fuori dal viewport (x ' + Math.round(r.left) + '..' + Math.round(r.right) + ' su ' + vw + ')');
    else if (!inScorrimentoX && (visibileNoScroll.right - visibileNoScroll.left) < larghezza - 2 && larghezza > 0) segnala('tagliato dal contenitore (visibile ' + Math.round(visibileNoScroll.right - visibileNoScroll.left) + ' di ' + Math.round(larghezza) + 'px)');
    if (regione.right - regione.left < 2 || regione.bottom - regione.top < 2) continue;
    const cx = (regione.left + regione.right) / 2, cy = (regione.top + regione.bottom) / 2;
    const hit = document.elementFromPoint(cx, cy);
    if (!hit) continue;
    const ok = el.contains(hit)
      || (el.labels && [...el.labels].some(l => l.contains(hit)))
      || (hit.closest && hit.closest('label') && hit.closest('label').control === el);
    if (!ok) segnala('coperto da ' + nome(hit));
  }
  return problemi;
}"""


# --- Step 466 (T-073 residuo): stati UI delle pagine NON ridisegnate dal blocco G ---
# Le 7 pagine su tavola (plancia/oggi, plancia/errori, impost/generale,
# auto/missioni, auto/flussi, org/modellilocali, assistente/pannello) hanno i
# loro test di stato; qui ci sono le altre 45. Per ogni pagina e stato: una
# prova nel browser oppure una `Nota` con il motivo per cui lo stato non c'e'.
# Gli stati sono solo quelli che il codice della pagina gestisce davvero.


class Nota(str):
    """Motivazione «stato non pertinente» (al posto di una prova)."""


_S466_STATI = ("carica", "vuoto", "errore", "offline", "permesso")
_S466_RIDISEGNATE = frozenset(
    {
        "plancia/oggi",
        "plancia/errori",
        "impost/generale",
        "auto/missioni",
        "auto/flussi",
        "org/modellilocali",
        "assistente/pannello",
    }
)
_S466_NO_RICHIESTE = Nota(
    "nessuna richiesta a /api/* all'apertura: i dati vengono dallo stato gia' caricato dal guscio"
)
_S466_NO_CARICA = Nota(
    "nessun testo di caricamento dichiarato: il contenitore si disegna alla risposta "
    "(il contenuto finale e' verificato negli stati errore/offline/permesso)"
)


def _s466_pagina(eps, carica=None, vuoto=None):
    """Pagina che legge dati del server: errore, offline e permesso valgono per tutte
    (ogni rotta risponde 5xx, cade o rifiuta il token con 403); `carica` e' il testo
    di caricamento dichiarato dal codice, `vuoto` il testo dello stato vuoto (None =
    nessun messaggio dedicato, si controlla solo che resti leggibile)."""
    return {
        "eps": eps,
        "carica": carica if carica else _S466_NO_CARICA,
        "vuoto": ("svuota", vuoto),
        "errore": ("errore", "guasto simulato"),
        "offline": ("offline", "non raggiungibile|Failed to fetch"),
        "permesso": ("permesso", "token mancante o errato"),
    }


def _s466_senza_dati(vuoto, motivo_altri=_S466_NO_RICHIESTE):
    return {
        "eps": [],
        "carica": motivo_altri,
        "vuoto": vuoto,
        "errore": motivo_altri,
        "offline": motivo_altri,
        "permesso": motivo_altri,
    }


_S466_CARICA = "caricamento"
STATI_466 = {
    "conv/chat": _s466_senza_dati(("stato", "Nessun agente")),
    "conv/cerca": _s466_senza_dati(("iniziale", "Scrivi e premi Invio")),
    "squadra/agenti": _s466_senza_dati(("stato", "Nessun agente")),
    "squadra/stanze": _s466_senza_dati(("stato", "Nessuna stanza")),
    "squadra/modelli": _s466_pagina(
        ["/api/models/table"], "sto facendo l'elenco", "Nessun servizio"
    ),
    "squadra/connettori": _s466_pagina(["/api/servers"], None, "Nessuno configurato"),
    "auto/orari": _s466_pagina(["/api/schedules"], None, "Nessun orario"),
    "auto/prompt": _s466_pagina(["/api/prompts"], None, "Nessun prompt salvato"),
    "progetto/file": _s466_pagina(["/api/files/tree"], None, "Cartella vuota"),
    "progetto/terminale": _s466_senza_dati(
        Nota("mostra sempre la shell: nessun elenco che possa essere vuoto")
    ),
    "progetto/codice": _s466_senza_dati(("iniziale", "Scrivi e premi Invio")),
    "progetto/conoscenza": _s466_pagina(["/api/knowledge"], None, "Nessun documento"),
    "progetto/proposte": _s466_pagina(
        ["/api/panel"], None, "Nessuna proposta di modifica"
    ),
    "progetto/materiale": _s466_pagina(
        ["/api/dataset", "/api/panel"], None, "Non hai ancora esportato"
    ),
    "qualita/valutazione": _s466_pagina(
        ["/api/eval-datasets", "/api/evaluations", "/api/panel"],
        None,
        "Nessun dataset salvato",
    ),
    "qualita/confronto": _s466_senza_dati(
        Nota(
            "e' il modulo di invio: la sua lista compare solo dopo aver chiesto qualcosa"
        )
    ),
    "qualita/arena": _s466_pagina(
        ["/api/arena", "/api/metrics", "/api/panel"], None, "Nessuna prova ancora"
    ),
    "qualita/tracce": _s466_pagina(
        ["/api/observability/events", "/api/panel", "/api/traces"],
        None,
        "Nessuna traccia ancora",
    ),
    "qualita/osservabilita": _s466_pagina(
        ["/api/observability"], "sto leggendo il tracciato", "Ancora nessuna risposta"
    ),
    "controllo/permessi": _s466_pagina(["/api/panel"], None, "Nessun agente"),
    "controllo/limiti": _s466_pagina(["/api/panel"], None, None),
    "controllo/costi": _s466_pagina(
        ["/api/costs", "/api/costs/report", "/api/pricing/calendar"],
        "sto facendo il conto",
        "Nessuna risposta ancora",
    ),
    "controllo/registro": _s466_pagina(["/api/panel"], None, "Ancora niente"),
    "controllo/firmato": _s466_pagina(
        ["/api/ledger", "/api/ledger/verify", "/api/panel"], None, "0 righe"
    ),
    "controllo/bundle": _s466_pagina(
        ["/api/agents", "/api/offices"], None, "Nessun ufficio/agente caricato"
    ),
    "org/uffici": _s466_pagina(["/api/offices/staffing"], _S466_CARICA, None),
    "org/modelliai": _s466_pagina(["/api/models/roster"], _S466_CARICA, None),
    "org/modellab": _s466_pagina(
        ["/api/model-lab/state"], _S466_CARICA, "Nessuna ricetta salvata"
    ),
    "org/governor": _s466_pagina(
        ["/api/contracts/improvement-proposal"], _S466_CARICA, None
    ),
    "org/durabile": _s466_pagina(
        ["/api/contracts/work-order"], _S466_CARICA, "Nessun ordine di lavoro"
    ),
    "org/grafo": _s466_pagina(["/api/knowledge-graph"], _S466_CARICA, "Nessun nodo"),
    "org/centro": _s466_pagina(["/api/control-center"], _S466_CARICA, None),
    "org/calcolo": _s466_pagina(
        [
            "/api/compute/control-state",
            "/api/compute/inventory",
            "/api/compute/profiles",
        ],
        _S466_CARICA,
        None,
    ),
    "org/projectbrain": _s466_pagina(
        ["/api/project-intelligence/state"], _S466_CARICA, "Nessun progetto collegato"
    ),
    "org/agency": _s466_pagina(
        ["/api/remote-agency/state"], _S466_CARICA, "Nessun host configurato"
    ),
    "org/strumenti": _s466_pagina(["/api/tools"], _S466_CARICA, None),
    "org/sicurezza": _s466_pagina(
        ["/api/security"], _S466_CARICA, "Nessun freno tirato"
    ),
    "org/dogfooding": _s466_pagina(["/api/dogfood"], _S466_CARICA, None),
    "org/selfmgmt": _s466_pagina(["/api/model/state"], None, "Nessun artefatto"),
    "org/cognitive": _s466_pagina(["/api/cognitive/state"], None, "nessuna"),
    "org/datacenter": _s466_pagina(["/api/data/state"], None, "0 eventi"),
    "impost/chiavi": _s466_senza_dati(
        Nota("e' l'elenco fisso dei servizi con il campo chiave: non puo' essere vuoto")
    ),
    "impost/api": _s466_pagina(["/api/keys"], None, "Nessuna chiave"),
    "impost/utenti": _s466_pagina(["/api/panel"], None, "Nessun utente"),
    "impost/esporta": _s466_senza_dati(
        Nota("e' il modulo di esportazione: il file nasce solo dopo il clic")
    ),
}


@unittest.skipIf(
    os.environ.get("RZ_SKIP_BROWSER_SUITE") == "1",
    "suite nel browser eseguita a parte dal gate (controllo «browser», processo proprio)",
)
@unittest.skipUnless(CHROMIUM_OK, "Playwright o Chromium non disponibili")
class TestGuscioNelBrowser(unittest.TestCase):
    """Il guscio vero, nel browser vero, contro il server vero su porta 0."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.db_path = Path(tempfile.mkdtemp()) / "hub.sqlite3"
        cls.token_dir = tempfile.mkdtemp()

        from ryzhuk_os import store

        original = store.Store

        class TempStore(original):
            def __init__(self, path=None):
                super().__init__(cls.db_path)

        store.Store = TempStore
        os.environ["RYZHUK_OS_PORT"] = "0"
        try:
            from ryzhuk_os import server as server_module
        finally:
            store.Store = original
        cls.server_module = server_module
        server_module.TOKEN_FILE = Path(cls.token_dir) / "token.txt"

        # La coda del Memory Curator (T-018b2) e' un `CURATOR_QUEUE` di modulo
        # su un file fisso (persistente per design): va scambiata per prova,
        # o le prove B23 scriverebbero nel file vero del progetto - stessa
        # convenzione di `_FreshQueueMixin` in test_memory_curator_routes.py.
        from ryzhuk_os import memory_curator

        server_module.CURATOR_QUEUE = memory_curator.ReviewQueue(
            Path(cls.token_dir) / "curator_guscio.sqlite3"
        )

        # L'archivio dei profili modello locale (T-041a) e' per default sotto
        # il repository vero (`data/local_models`): scambiato qui come
        # `CURATOR_QUEUE` sopra, o le prove B27-B29 scriverebbero li'.
        from ryzhuk_os import local_model_profile as lmp

        cls._lmp_archive_dir = Path(cls.token_dir) / "local_models_guscio"
        lmp.DEFAULT_ARCHIVE_DIR = cls._lmp_archive_dir
        lmp.DEFAULT_SERVER_SETTINGS_PATH = (
            cls._lmp_archive_dir / "_server_settings.json"
        )

        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server_module.Handler)
        cls.httpd.daemon_threads = True
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.port}/"

        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch()
        cls.context = cls.browser.new_context(viewport={"width": 1440, "height": 900})
        cls.context.add_init_script("sessionStorage.setItem('hub.avvio.visto', '1')")
        cls.page = cls.context.new_page()
        # A native dialog (alert/confirm/beforeunload) opened during navigation
        # blocks the page and crashes the Playwright driver ("Connection closed
        # while reading from the driver"): dismiss every dialog automatically.
        cls.page.on("dialog", _dismiss_dialog)
        cls.page_errors = []
        cls.console_errors = []
        cls.page.on("pageerror", lambda exc: cls.page_errors.append(str(exc)))
        cls.page.on(
            "console",
            lambda msg: (
                cls.console_errors.append(msg.text) if msg.type == "error" else None
            ),
        )

    @classmethod
    def tearDownClass(cls):
        # L'ordine conta: il contesto va chiuso prima del browser, e il driver di
        # Playwright va fermato per ultimo anche se il browser non risponde piu'.
        # Chiudere il browser per primo lasciava il driver in attesa e faceva
        # morire la connessione ("Connection closed while reading from the
        # driver"), facendo fallire la chiusura e lasciando processi vivi.
        try:
            cls.context.close()
        except Exception:  # noqa: BLE001 - la chiusura non deve mai far fallire i test
            pass
        try:
            cls.browser.close()
        except Exception:  # noqa: BLE001
            pass
        try:
            cls.playwright.stop()
        except Exception:  # noqa: BLE001
            pass
        cls.httpd.shutdown()

    def test_work_order_history_is_usable_at_phone_and_desktop_widths(self):
        self._apri()
        order_id = "ordine-demo"
        contracts = "**/api/contracts/work-order"
        state = "**/api/workflow/state?workOrderId=*"
        # UI fixture only: never starts an agent or calls a model.
        def with_contract(route):
            route.fulfill(json={
                "contracts": [
                    {"id": order_id, "status": "running", "objective": "Ordine dimostrativo"},
                ],
            })

        def with_state(route):
            route.fulfill(json={
                "checkpoints": [{"status": "running", "position": 2}],
                "transitions": [
                    {
                        "targetStatus": "running", "actor": "Operatore",
                        "reason": "controllo-" + "a" * 250,
                    },
                ],
            })

        self.page.route(contracts, with_contract)
        self.addCleanup(self.page.unroute, contracts, with_contract)
        self.page.route(state, with_state)
        self.addCleanup(self.page.unroute, state, with_state)
        self.addCleanup(self.page.set_viewport_size, {"width": 1440, "height": 900})
        self.page.evaluate("vai('org', 'durabile')")
        panel = self.page.locator("#woCronologiaTitle").locator("..")
        selector = panel.get_by_label("Ordine di lavoro")
        selector.wait_for(state="visible")
        for width in (320, 390, 1280):
            with self.subTest(width=width):
                self.page.set_viewport_size({"width": width, "height": 780})
                selector.select_option(order_id)
                button = panel.get_by_role("button", name="Mostra la cronologia")
                button.focus()
                button.press("Enter")
                detail = panel.locator("#woDettaglio")
                detail.get_by_text("Ultimo stato salvato:", exact=True).wait_for()
                self.assertIn("In corso", detail.inner_text())
                self.assertIn("Operatore", detail.inner_text())
                self.assertTrue(panel.evaluate("el => el.scrollWidth <= el.clientWidth + 1"))

    def test_handoff_draft_remains_usable_at_phone_and_desktop_widths(self):
        self._apri()
        endpoint = "**/api/operating/handoffs"
        ref = "docs/" + "guida" * 50 + ".md"
        posted = []
        order = {
            "id": "wo-demo", "title": "Preparare la guida",
            "assignedAgent": "a", "state": "assigned", "revision": 4,
        }
        agents = [{"id": key, "name": label, "enabled": True}
                  for key, label in (("a", "Ada"), ("b", "Bruno"))]

        def handoffs(route):
            # Browser fixture: exercises the real UI, not the persistence layer.
            if route.request.method == "POST":
                posted.append(route.request.post_data_json)
                route.fulfill(status=201, json={"proposalId": "msg_demo"})
            else:
                route.fulfill(json={"agents": agents, "orders": [order], "proposals": []})

        self.page.route(endpoint, handoffs)
        self.addCleanup(self.page.unroute, endpoint, handoffs)
        self.addCleanup(self.page.set_viewport_size, {"width": 1440, "height": 900})
        self.page.evaluate("vai('org', 'durabile')")
        panel = self.page.locator("#woConsegneTitolo").locator("..")
        panel.get_by_text("Prepara una consegna", exact=True).click()
        proposal = panel.locator('form[data-wo-path=""]')
        proposal.get_by_label("Incarico", exact=True).select_option("wo-demo")
        proposal.get_by_label("Nuovo agente").select_option("b")
        proposal.get_by_label("Riepilogo").fill("Guida pronta")
        proposal.get_by_label("Riferimento (file, documento o risultato)").fill(ref)
        proposal.get_by_label("Prossimo passo").fill("Rileggi l’esempio")
        submit = proposal.get_by_role("button", name="Proponi consegna")
        for width in (320, 390, 1280):
            with self.subTest(width=width):
                self.page.set_viewport_size({"width": width, "height": 780})
                submit.focus()
                self.assertTrue(submit.evaluate("el => el === document.activeElement"))
                self.assertTrue(panel.evaluate("el => el.scrollWidth <= el.clientWidth + 1"))
                self.assertEqual(proposal.get_by_label("Riepilogo").input_value(), "Guida pronta")
        self.page.set_viewport_size({"width": 320, "height": 780})
        submit.press("Enter")
        panel.get_by_text("Proposta registrata.", exact=True).wait_for()
        self.assertEqual(len(posted), 1)
        self.assertEqual(posted[0]["expectedRevision"], 4)
        self.assertEqual(posted[0]["destinatario"], "b")
        self.assertEqual(posted[0]["riferimento"], ref)

    def call(self, method: str, path: str, payload=None):
        url = f"http://127.0.0.1:{self.port}{path}"
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = urllib.request.Request(url, data=data, method=method)
        if data:
            request.add_header("Content-Type", "application/json")
        request.add_header("X-Hub-Token", self.server_module.TOKEN)
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            try:
                return error.code, json.loads(error.read().decode("utf-8"))
            finally:
                error.close()

    def _apri(self):
        # Un parametro di query unico forza una navigazione completa (non una
        # navigazione same-document via hash): ogni prova parte da una pagina
        # appena caricata, con i suoi listener e il suo stato pulito.
        self.page.bring_to_front()
        # Si parte SEMPRE da un hash esplicito: senza, il guscio riapre l'ultima
        # pagina salvata in `hub.nav` (quella lasciata dalla prova precedente) e
        # il suo pannello asincrono si disegna una seconda volta quando la prova
        # naviga di nuovo alla stessa pagina - cancellando i campi gia' compilati
        # (causa di B25/B26 «divisione obbligatoria», diagnosi T-107a).
        self.page.goto(
            self.url + "?_=" + str(time.time_ns()) + "#/plancia/oggi",
            wait_until="domcontentloaded",
        )
        self.page.wait_for_function(
            "document.getElementById('menuVoci') && SEZIONI.length === 10"
            " && document.getElementById('menuVoci').children.length > 0",
            timeout=10000,
        )

    def _contenitore(self, chiave):
        tipo = self.page.evaluate(f"PAGINE[{chiave!r}].tipo")
        return CONTENITORI[tipo], tipo

    def test_B1_ogni_pagina_monta_nel_suo_contenitore(self):
        self._apri()
        chiavi = self.page.evaluate("Object.keys(PAGINE)")
        # Il numero di pagine non si scrive a mano: cresce (38 -> 41 -> 45) e
        # una costante lasciata indietro fa fallire il gate per una ragione
        # falsa. La fonte autorevole e' surfaces.py, che la stessa pagina usa.
        attese = {s["id"] for s in surfaces.surfaces()}
        self.assertEqual(
            set(chiavi) - attese,
            set(),
            "ogni pagina deve corrispondere a una superficie dichiarata",
        )
        for chiave in chiavi:
            sez, pag = chiave.split("/")
            self.page.evaluate(f"vai({sez!r}, {pag!r})")
            nascosto = self.page.evaluate(
                "document.getElementById('modal').classList.contains('hidden')"
            )
            self.assertTrue(nascosto, f"#modal visibile su {chiave}")
            contenitore, tipo = self._contenitore(chiave)
            self.page.wait_for_function(
                "(sel) => { const el = document.querySelector(sel);"
                " if (!el) return false; const r = el.getBoundingClientRect();"
                " return r.height > 40 && (el.innerText || '').trim().length > 0; }",
                arg=contenitore,
                timeout=8000,
            )
            if tipo == "ospitata":
                dentro = self.page.evaluate(
                    "document.getElementById('sheet').parentElement.id === 'paginaOspitata'"
                )
                self.assertTrue(dentro, f"#sheet non ospitato su {chiave}")

    def test_B1_bis_un_pannello_lento_non_apre_il_modale_su_unaltra_pagina(self):
        """Difetto preesistente (non T-015, riprodotto anche prima del merge di
        T-015 con `git worktree` su cf68b5a): `squadra/connettori` carica i
        suoi dati in modo asincrono prima di chiamare `openModal()`; se nel
        frattempo si e' gia' passati a una pagina 'app'/'propria' (si e' persa
        la modalita' "in pagina"), quella chiamata in ritardo mostrava il
        modale sopra la pagina sbagliata - il bug intermittente dietro B1
        (`#modal visibile su auto/flussi`, o su `org/cognitive`, a seconda di
        quale pagina capitava subito dopo `squadra/connettori` nell'ordine
        d'iterazione). Qui il ritardo e' reso deterministico intercettando la
        richiesta, invece di sperare in una finestra di corsa reale."""
        self._apri()
        sblocca = threading.Event()

        def rallenta(route):
            sblocca.wait(timeout=5)
            route.continue_()

        self.page.route("**/api/servers", rallenta)
        try:
            self.page.evaluate("vai('squadra', 'connettori')")
            # Via subito verso una pagina 'propria' prima che /api/servers
            # risponda: e' esattamente la corsa di B1 (li' capitava per la
            # velocita' del ciclo, qui la si forza).
            self.page.evaluate("vai('auto', 'missioni')")
            sblocca.set()
            # da' tempo alla risposta ritardata
            self.page.wait_for_timeout(300)
            nascosto = self.page.evaluate(
                "document.getElementById('modal').classList.contains('hidden')"
            )
            self.assertTrue(
                nascosto,
                "un caricamento lento di squadra/connettori non deve mostrare"
                " il modale sopra auto/missioni",
            )
            self.assertEqual(self.page.evaluate("paginaCorrente"), "auto/missioni")
        finally:
            self.page.unroute("**/api/servers", rallenta)

    def test_B1_ter_openmodal_in_ritardo_non_copre_la_pagina_nuova(self):
        """Causa generale di B1 (diagnosi 28/09 con openModal strumentato):
        molti pannelli ospitati (centroPanel, sicurezzaPanel, calcoloPanel,
        projectBrainPanel, remoteAgencyPanel...) chiamano openModal() dopo un
        await; se si e' gia' su un'altra pagina e l'utente non ha piu' toccato
        nulla, il modale non deve apparire. Un openModal dopo un clic
        dell'utente, invece, deve restare visibile come prima."""
        self._apri()
        # Il ritardo e' deterministico (come in B1_bis): la risposta di
        # /api/servers resta ferma finche' il test non la rilascia, cosi' la
        # chiamata «in ritardo» di squadra/connettori arriva quando decide lui
        # e non quando capita sotto carico (causa dell'instabilita': la risposta
        # lenta atterrava fra l'openModal dell'utente e la sua verifica, e il
        # modale dell'utente veniva chiuso dal ripristino della pagina
        # vecchia).
        sblocca = threading.Event()

        def rallenta(route):
            sblocca.wait(timeout=10)
            route.continue_()

        self.page.route("**/api/servers", rallenta)
        try:
            self.page.evaluate("vai('squadra', 'connettori')")
            self.page.wait_for_function(
                "paginaCorrente === 'squadra/connettori' && modoPagina()", timeout=10000
            )
            self.page.evaluate("vai('assistente', 'pannello')")
            self.page.wait_for_function(
                "paginaCorrente === 'assistente/pannello' && !modoPagina()",
                timeout=10000,
            )
            sblocca.set()
            # L'openModal in ritardo del pannello lasciato ATTERRA davvero
            # (scrive il suo contenuto nel foglio) e non deve coprire la pagina.
            self.page.wait_for_function(
                "(document.getElementById('sheet').textContent || '').includes('Connettori (server MCP)')",
                timeout=10000,
            )
        finally:
            sblocca.set()
            self.page.unroute("**/api/servers", rallenta)
        self.assertTrue(
            self.page.evaluate(
                "document.getElementById('modal').classList.contains('hidden')"
            ),
            "un openModal in ritardo di un pannello lasciato non deve coprire assistente/pannello",
        )
        # Input dell'utente senza cliccare nulla che possa cambiare pagina.
        self.page.keyboard.press("Shift")
        self.page.evaluate("openModal('<h3>aperto dall utente</h3>')")
        self.assertFalse(
            self.page.evaluate(
                "document.getElementById('modal').classList.contains('hidden')"
            ),
            "dopo un input dell'utente openModal deve mostrare il modale",
        )
        self.page.evaluate("closeModal()")

    def test_B2_il_freno_si_tira_e_si_toglie(self):
        self._apri()
        self.call("POST", "/api/settings", {"key": "pausa", "value": False})
        self.page.wait_for_function(
            "document.getElementById('frenoBtn').textContent === 'Freno'", timeout=2000
        )
        self.page.click("#frenoBtn")
        self.page.wait_for_function(
            "document.getElementById('frenoBtn').textContent === 'Togli il freno'",
            timeout=2000,
        )
        self.assertTrue(
            self.page.evaluate(
                "!document.getElementById('fasciaFreno').classList.contains('hidden')"
            )
        )
        _, panel = self.call("GET", "/api/panel")
        self.assertTrue(panel["paused"], "il server deve dire paused: true")
        self.page.click("#frenoBtn")
        self.page.wait_for_function(
            "document.getElementById('frenoBtn').textContent === 'Freno'", timeout=2000
        )
        self.assertTrue(
            self.page.evaluate(
                "document.getElementById('fasciaFreno').classList.contains('hidden')"
            )
        )
        _, panel = self.call("GET", "/api/panel")
        self.assertFalse(panel["paused"], "il server deve dire paused: false")

    def test_B3_limiti_si_aggiorna_in_tempo_reale(self):
        self._apri()
        self.page.evaluate("vai('controllo', 'limiti')")
        self.page.wait_for_selector("input[data-num='tetto_giorno']", timeout=8000)
        self.call("POST", "/api/settings", {"key": "tetto_giorno", "value": 7})
        self.page.wait_for_function(
            # la pagina si ridisegna: fra un disegno e l'altro il campo puo'
            # mancare
            "Number((document.querySelector(\"input[data-num='tetto_giorno']\") || {}).value)"
            " === 7",
            timeout=2000,
        )

    def test_B4_nuovo_agente_apre_la_pagina_ospitata(self):
        self._apri()
        self.page.evaluate("vai('conv', 'chat')")
        self.page.click("#nuovoBtn")
        self.page.wait_for_selector("#nuovoDrop [data-nuovo='0']", timeout=2000)
        self.page.click("#nuovoDrop [data-nuovo='0']")
        self.page.wait_for_function(
            "location.hash === '#/squadra/agenti'", timeout=2000
        )
        self.assertTrue(
            self.page.evaluate(
                "document.getElementById('modal').classList.contains('hidden')"
            )
        )
        self.page.wait_for_selector("#nName", timeout=2000)

    def test_B5_editor_dei_file_senza_errori(self):
        folder = tempfile.mkdtemp()
        (Path(folder) / "prova.txt").write_text("ciao\n", encoding="utf-8")
        self.call(
            "POST", "/api/settings", {"key": "cartella_progetto", "value": folder}
        )
        self._apri()
        self.page.evaluate("vai('progetto', 'file')")
        self.page.wait_for_selector("[data-file]", timeout=8000)
        self.page.click("[data-file]")
        self.page.wait_for_selector(".cm-editor", timeout=8000)

    def test_B6_ricerca_porta_alla_pagina_giusta(self):
        self._apri()
        # il caso segnalato: Ctrl+K, «tracce», Invio → Tracce (non
        # Valutazione).
        self.page.keyboard.press("Control+k")
        self.page.wait_for_function(
            "!document.getElementById('cmdwin').classList.contains('hidden')",
            timeout=5000,
        )
        self.page.fill("#cmdQ", "tracce")
        self.page.keyboard.press("Enter")
        self.page.wait_for_function(
            "location.hash === '#/qualita/tracce'", timeout=15000
        )
        # i 30 nomi di oggi, uno per uno, come primo risultato (attese di 15 s:
        # sotto il carico del gate completo una pagina puo' metterci piu' di 5
        # s).
        for nome, sez, pag in NOMI_PAGINE:
            self.page.evaluate("apriRicerca()")
            self.page.wait_for_function(
                "!document.getElementById('cmdwin').classList.contains('hidden')",
                timeout=5000,
            )
            self.page.fill("#cmdQ", nome)
            primi = self.page.evaluate(
                "cercaComandi(document.getElementById('cmdQ').value).slice(0, 3)"
                ".map(c => c.etichetta + ' | ' + c.dove)"
            )
            self.page.keyboard.press("Enter")
            try:
                self.page.wait_for_function(
                    f"location.hash === '#/{sez}/{pag}'", timeout=15000
                )
            except Exception as error:  # diagnosi: quale nome, dove siamo finiti
                raise AssertionError(
                    f"ricerca {nome!r}: atteso #/{sez}/{pag}, hash="
                    f"{self.page.evaluate('location.hash')!r}, primi risultati={primi}"
                ) from error

    def test_B7_mobile_topbar_e_dropdown_nuovo_restano_nello_schermo(self):
        self.page.set_viewport_size({"width": 390, "height": 844})
        self._apri()
        for selector in ("#permBtn", "#alertBtn", "#frenoBtn"):
            box = self.page.locator(selector).bounding_box()
            self.assertIsNotNone(box, selector)
            self.assertGreaterEqual(box["x"], 0, selector)
            self.assertLessEqual(box["x"] + box["width"], 390, selector)
        self.page.click("#nuovoBtn")
        self.page.wait_for_selector("#nuovoDrop", timeout=2000)
        box = self.page.locator("#nuovoDrop").bounding_box()
        self.assertIsNotNone(box)
        self.assertGreaterEqual(box["x"], 0)
        self.assertLessEqual(box["x"] + box["width"], 390)

    # ---- T-100: nuovo guscio grafico (barra laterale, testata, token) ------

    def _con_vista(self, vista):
        """Apre la pagina con la vista della barra laterale scelta."""
        self._apri()
        if vista is None:
            self.page.evaluate("localStorage.removeItem('hub.menu.vista')")
        else:
            self.page.evaluate(f"localStorage.setItem('hub.menu.vista', {vista!r})")
        self._apri()

    def _ripulisci_vista(self):
        try:
            self.page.evaluate("localStorage.removeItem('hub.menu.vista')")
        except Exception:  # noqa: BLE001
            pass

    def test_B30_barra_essenziale_ha_sette_voci_e_la_nota_delle_altre_pagine(self):
        try:
            self._con_vista(None)
            self.page.evaluate("vai('plancia', 'oggi')")
            etichette = self.page.evaluate(
                "[...document.querySelectorAll('#menuVoci a.menu-item .lbl')].map(n => n.textContent.trim())"
            )
            self.assertEqual(
                etichette,
                [
                    "Plancia",
                    "Uffici",
                    "Automazioni",
                    "Modelli",
                    "Governor",
                    "Ryzhuk Assistant",
                    "Impostazioni",
                ],
            )
            resto = len(surfaces.surfaces()) - 7
            nota = self.page.locator("#menuVoci .nota-altre").inner_text()
            self.assertIn(f"Le altre {resto} pagine", nota)
            self.assertIn("Ctrl K", nota)
            self.assertEqual(
                self.page.evaluate(
                    "document.querySelector('#menuVoci a[aria-current=page] .lbl').textContent"
                ),
                "Plancia",
            )
            self.page.click("#menuVoci a[data-vai='org/uffici']")
            self.page.wait_for_function(
                "location.hash === '#/org/uffici'", timeout=3000
            )
            self.assertEqual(
                self.page.evaluate(
                    "document.querySelector('#menuVoci a[aria-current=page] .lbl').textContent"
                ),
                "Uffici",
            )
            self.page.evaluate("vai('org', 'modellilocali')")
            self.assertEqual(
                self.page.evaluate(
                    "document.querySelector('#menuVoci a[aria-current=page] .lbl').textContent"
                ),
                "Modelli",
            )
            # il logo porta alla Plancia
            self.page.click("#menuLogo")
            self.page.wait_for_function(
                "location.hash === '#/plancia/oggi'", timeout=3000
            )
        finally:
            self._ripulisci_vista()

    def test_B31_barra_completa_mostra_tutte_le_pagine_e_ricorda_la_scelta(self):
        try:
            self._con_vista(None)
            self.page.evaluate("vai('plancia', 'oggi')")
            self.page.click("#vistaFull")
            self.assertEqual(
                self.page.evaluate("localStorage.getItem('hub.menu.vista')"), "completa"
            )
            self.assertEqual(self.page.locator("#menuVoci .sez-gruppo").count(), 10)
            self.assertEqual(
                self.page.locator("#menuVoci a.menu-pag").count(),
                len(surfaces.surfaces()),
                "la vista Completa deve avere un link per ogni pagina del registro",
            )
            # la sezione corrente e' aperta da sola, le altre chiuse
            self.assertEqual(
                self.page.get_attribute(
                    "#menuVoci [data-sez='plancia']", "aria-expanded"
                ),
                "true",
            )
            self.assertEqual(
                self.page.get_attribute(
                    "#menuVoci [data-sez='qualita']", "aria-expanded"
                ),
                "false",
            )
            self.page.click("#menuVoci [data-sez='qualita']")
            self.assertEqual(
                self.page.get_attribute(
                    "#menuVoci [data-sez='qualita']", "aria-expanded"
                ),
                "true",
            )
            self.page.click("#menuVoci a[data-vai='qualita/tracce']")
            self.page.wait_for_function(
                "location.hash === '#/qualita/tracce'", timeout=3000
            )
            self.assertEqual(
                self.page.evaluate(
                    "document.querySelector('#menuVoci a.menu-pag[aria-current=page]').textContent"
                ),
                "Tracce",
            )
            # navigando in un'altra sezione (anche da Ctrl K) quella si apre da
            # sola
            self.page.evaluate("vai('progetto', 'file')")
            self.assertEqual(
                self.page.get_attribute(
                    "#menuVoci [data-sez='progetto']", "aria-expanded"
                ),
                "true",
            )
            # la scelta sopravvive al ricaricamento
            self._apri()
            self.assertEqual(self.page.locator("#menuVoci .sez-gruppo").count(), 10)
            self.assertEqual(
                self.page.get_attribute("#vistaFull", "aria-pressed"), "true"
            )
            self.page.click("#vistaEss")
            self.assertEqual(
                self.page.evaluate("localStorage.getItem('hub.menu.vista')"),
                "essenziale",
            )
            self.assertEqual(self.page.locator("#menuVoci a.menu-item").count(), 7)
        finally:
            self._ripulisci_vista()

    def test_B32_senza_storage_la_barra_parte_essenziale(self):
        self._ripulisci_vista()
        self.page.add_init_script(
            "const g = Storage.prototype.getItem, s = Storage.prototype.setItem;"
            "Storage.prototype.getItem = function (k) {"
            " if (k === 'hub.menu.vista') throw new Error('storage bloccato');"
            " return g.apply(this, arguments); };"
            "Storage.prototype.setItem = function (k) {"
            " if (k === 'hub.menu.vista') throw new Error('storage bloccato');"
            " return s.apply(this, arguments); };"
        )
        try:
            self.page.goto(
                self.url + "?_=" + str(time.time_ns()), wait_until="domcontentloaded"
            )
            self.page.wait_for_function(
                "document.getElementById('menuVoci') && SEZIONI.length === 10"
                " && document.getElementById('menuVoci').children.length > 0",
                timeout=10000,
            )
            self.assertEqual(self.page.locator("#menuVoci a.menu-item").count(), 7)
            # non deve lanciare, anche se lo storage e' bloccato
            self.page.click("#vistaFull")
            self.assertEqual(self.page.locator("#menuVoci .sez-gruppo").count(), 10)
        finally:
            # l'init script aggiunto resta sulla pagina: se ne prende una nuova
            vecchia = self.__class__.page
            self.__class__.page = self.context.new_page()
            vecchia.close()
            self.__class__.page.on("dialog", _dismiss_dialog)
            self.__class__.page.on(
                "pageerror", lambda exc: self.page_errors.append(str(exc))
            )

    def test_B33_testata_e_barra_senza_emoji_con_posizione_aggiornata(self):
        self._apri()
        self.page.evaluate("vai('qualita', 'tracce')")
        self.assertEqual(self.page.inner_text("#crumbSez"), "Qualità")
        self.assertEqual(self.page.inner_text("#crumbPag"), "Tracce")
        testo = self.page.evaluate(
            "document.querySelector('.topbar').outerHTML + document.getElementById('menu').outerHTML"
        )
        import re

        emoji = re.findall(
            "[\U0001f000-\U0001faff\u2600-\u27bf\u2b50\u2b55\u231a-\u23ff]", testo
        )
        self.assertEqual(
            emoji, [], "il guscio non deve avere emoji: usare SVG a tratto"
        )
        self.assertEqual(self.page.locator("#permBtn svg").count(), 1)
        for ident in ("permConta", "alertConta"):
            self.assertEqual(self.page.locator(f"#{ident}").count(), 1)

    def test_B34_chip_del_modello_attivo_legge_la_rotta_e_non_inventa(self):
        # rotta assente: «modello: n/d»
        self.page.route(
            "**/api/models/active",
            lambda route: route.fulfill(
                status=404,
                content_type="application/json",
                body='{"error":"non trovato"}',
            ),
        )
        try:
            self._apri()
            self.page.wait_for_function(
                "document.getElementById('modelloChip').textContent.includes('n/d')",
                timeout=5000,
            )
        finally:
            self.page.unroute("**/api/models/active")
        # rotta presente: nome, provider, ruolo e costo arrivano dal server
        self.page.route(
            "**/api/models/active",
            lambda route: route.fulfill(
                status=200,
                content_type="application/json",
                body=json.dumps(
                    {
                        "model": "qwen3.5:9b",
                        "provider": "ollama",
                        "role": "codice",
                        "cost_hint": "€ 0,00",
                    }
                ),
            ),
        )
        try:
            self._apri()
            self.page.wait_for_function(
                "document.getElementById('modelloChip').textContent.includes('qwen3.5:9b')",
                timeout=5000,
            )
            chip = self.page.inner_text("#modelloChip")
            for parte in ("ollama", "codice", "€ 0,00"):
                self.assertIn(parte, chip)
            self.assertNotIn("n/d", chip)
        finally:
            self.page.unroute("**/api/models/active")

    def test_B35_stato_di_assistant_in_fondo_alla_barra(self):
        # il processo di prova non configura l'Assistant: la rotta risponde 503
        self._apri()
        self.page.wait_for_function(
            "document.getElementById('menuStatoAss').textContent.includes('offline')",
            timeout=5000,
        )
        self.assertIn("attivo", self.page.inner_text("#menuStatoOs"))
        self.page.route(
            "**/api/assistant/v1/status",
            lambda route: route.fulfill(
                status=200, content_type="application/json", body="{}"
            ),
        )
        try:
            self._apri()
            self.page.wait_for_function(
                "document.getElementById('menuStatoAss').textContent.includes('raggiungibile')",
                timeout=5000,
            )
        finally:
            self.page.unroute("**/api/assistant/v1/status")

    def test_B36_avvisi_con_conteggio_e_voce_pannello_errori_solo_se_esiste(self):
        self._apri()
        self.page.click("#alertBtn")
        self.page.wait_for_selector("#alertDrop", timeout=3000)
        esiste = self.page.evaluate("!!PAGINE['plancia/errori']")
        self.assertEqual(self.page.locator("#alertErrori").count(), 1 if esiste else 0)
        self.page.keyboard.press("Escape")

    def test_B37_anello_di_focus_visibile_sui_controlli(self):
        self._apri()
        self.page.keyboard.press("Shift")
        for selector in ("#cmdBtn", "#frenoBtn", "#vistaFull", "#menuLogo"):
            self.page.focus(selector)
            stile = self.page.evaluate(
                "(s) => { const c = getComputedStyle(document.querySelector(s));"
                " return [c.outlineStyle, c.outlineColor, c.outlineWidth]; }",
                selector,
            )
            self.assertNotEqual(stile[0], "none", selector)
            self.assertEqual(stile[1], "rgb(63, 224, 255)", selector)
            self.assertEqual(stile[2], "2px", selector)

    def test_B38_a_1366x768_testata_e_barra_non_tagliano_ne_si_sovrappongono(self):
        self.page.set_viewport_size({"width": 1366, "height": 768})
        try:
            for vista in ("essenziale", "completa"):
                self._con_vista(vista)
                self.page.route(
                    "**/api/models/active",
                    lambda route: route.fulfill(
                        status=200,
                        content_type="application/json",
                        body=json.dumps(
                            {
                                "model": "qwen3.5:9b",
                                "provider": "ollama",
                                "role": "codice",
                                "cost_hint": "€ 0,00",
                            }
                        ),
                    ),
                )
                self.page.reload(wait_until="domcontentloaded")
                self.page.wait_for_function(
                    "document.getElementById('modelloChip').textContent.includes('qwen3.5:9b')",
                    timeout=8000,
                )
                self.page.unroute("**/api/models/active")
                riquadri = self.page.evaluate(
                    "[...document.querySelectorAll('.topbar > *')].filter(e => e.offsetWidth > 0)"
                    ".map(e => { const r = e.getBoundingClientRect(); return [e.id || e.className, r.left, r.right]; })"
                )
                riquadri.sort(key=lambda r: r[1])
                self.assertLessEqual(riquadri[-1][2], 1366, vista)
                for prima, dopo in zip(riquadri, riquadri[1:]):
                    self.assertLessEqual(prima[2], dopo[1] + 0.5, f"{vista}: {
                            prima[0]} copre {
                            dopo[0]}")
                tagliati = self.page.evaluate(
                    "['.topbar .cmd', '.topbar .modello-chip', '.topbar .freno', '.crumb-top',"
                    " '.menu-piede', '.menu-vista', '#menuVoci', '.stato']"
                    ".flatMap(s => [...document.querySelectorAll(s)]"
                    ".filter(e => e.scrollWidth > e.clientWidth + 1).map(e => s))"
                )
                self.assertEqual(tagliati, [], f"{vista}: contenuto tagliato")
                self.assertLessEqual(
                    self.page.evaluate("document.documentElement.scrollWidth"),
                    1366,
                    vista,
                )
        finally:
            self._ripulisci_vista()
            self.page.set_viewport_size({"width": 1440, "height": 900})

    def test_B8_mobile_chat_columns_are_scrollable_instead_of_trapped(self):
        self.page.set_viewport_size({"width": 390, "height": 844})
        self._apri()
        self.page.evaluate("vai('conv', 'chat')")
        scrolled = self.page.evaluate("""
            () => {
              const p = document.getElementById('paginaCorpo');
              p.scrollLeft = p.scrollWidth;
              return p.scrollLeft > 0 && getComputedStyle(p).overflowX !== 'hidden';
            }
            """)
        self.assertTrue(scrolled, "le colonne a destra devono essere raggiungibili")

    def test_B9_schede_lunghe_si_possono_scorrere_e_aprire(self):
        self.page.set_viewport_size({"width": 900, "height": 700})
        self._apri()
        self.page.evaluate("vai('org', 'uffici')")
        tablist_scrollable = self.page.evaluate("""
            () => {
              const s = document.querySelector('.schede');
              return s && s.scrollWidth > s.clientWidth && getComputedStyle(s).overflowX !== 'visible';
            }
            """)
        self.assertTrue(
            tablist_scrollable, "le schede Organizzazione devono essere scorribili"
        )
        self.page.evaluate("document.querySelector('.schede').scrollLeft = 9999")
        self.page.get_by_role("tab", name="DATA CENTER").click()
        self.page.wait_for_function(
            "location.hash === '#/org/datacenter'", timeout=2000
        )

    def test_B10_assistant_panel_shows_offline_when_unreachable(self):
        """T-014/AS-2: nessun `RYZHUK_ASSISTANT_DATA` in questo processo di
        test, quindi il proxy risponde sempre 503 `assistant_not_configured`
        - il pannello deve mostrarlo come degrado («assistant offline», D7),
        mai come errore bloccante."""
        self._apri()
        self.page.evaluate("vai('assistente', 'pannello')")
        self.page.wait_for_selector("text=Assistant offline", timeout=8000)
        testo = self.page.inner_text("#paginaPropria")
        self.assertIn("Assistant offline", testo)
        self.assertNotIn("undefined", testo)

    def test_B10a_lo_spazio_di_lavoro_resta_cambiando_pagina(self):
        """T-101: il pannello e' fuori dall'area pagina, quindi la sessione di
        terminale e la scheda scelta sono le stesse dopo `vai()`."""
        self._apri()
        self.page.evaluate("localStorage.removeItem('hub.workspace')")
        try:
            self.page.click("#wsNuova")
            self.page.wait_for_selector("[data-ws-sh='s1']", timeout=8000)
            self.page.evaluate(
                "window.__ws_box = document.querySelector('.ws-termbox');"
                " document.getElementById('wsTabFile').click();"
                " document.getElementById('wsTabTerm').click();"
            )
            for sezione, pagina in (
                ("squadra", "agenti"),
                ("plancia", "errori"),
                ("conv", "chat"),
            ):
                self.page.evaluate(f"vai({sezione!r}, {pagina!r})")
                self.page.wait_for_function(
                    "PAGINE[paginaCorrente] && paginaCorrente === arguments[0]"
                    if False
                    else f"paginaCorrente === {sezione + '/' + pagina!r}"
                )
                stesso = self.page.evaluate(
                    "window.__ws_box === document.querySelector('.ws-termbox')"
                    " && window.__ws_box.isConnected"
                    " && !!document.querySelector(\"[data-ws-sh='s1']\")"
                    " && document.getElementById('wsTabTerm').getAttribute('aria-selected') === 'true'"
                )
                self.assertTrue(
                    stesso, f"il terminale e' cambiato andando su {sezione}/{pagina}"
                )
            # Il pannello non sta nell'area pagina.
            fuori = self.page.evaluate(
                "!document.getElementById('paginaCorpo').contains(document.getElementById('workspace'))"
            )
            self.assertTrue(fuori)
            # Chiudere una sessione chiede conferma: il primo clic non la
            # chiude.
            self.page.click("[data-ws-chiudi='s1']")
            self.page.wait_for_selector("[data-ws-chiudi-si='s1']")
            self.assertEqual(self.page.locator(".ws-termbox").count(), 1)
            self.page.click("[data-ws-chiudi-no='s1']")
            self.page.wait_for_selector("[data-ws-sh='s1']")
            self.page.click("[data-ws-chiudi='s1']")
            self.page.click("[data-ws-chiudi-si='s1']")
            self.page.wait_for_selector("[data-ws-sh='s1']", state="detached")
        finally:
            self.page.evaluate("localStorage.removeItem('hub.workspace')")

    def test_B10b_ridotto_e_scheda_ricordati_dopo_il_ricaricamento(self):
        self._apri()
        self.page.evaluate("localStorage.removeItem('hub.workspace')")
        try:
            self.page.wait_for_selector("#workspace:not(.ridotto)")
            alt = self.page.evaluate(
                "document.getElementById('workspace').getBoundingClientRect().height"
            )
            self.assertAlmostEqual(alt, 248, delta=1)
            self.page.click("#wsTabLog")
            self.page.click("#wsRiduci")
            self.page.wait_for_selector("#workspace.ridotto")
            alt = self.page.evaluate(
                "document.getElementById('workspace').getBoundingClientRect().height"
            )
            self.assertAlmostEqual(alt, 40, delta=1)
            self.assertTrue(self.page.is_visible("#wsEspandi"))
            self.assertIn(
                "spazio di lavoro", self.page.inner_text("#workspace").lower()
            )
            self._apri()
            self.page.wait_for_selector("#workspace.ridotto")
            self.page.click("#wsEspandi")
            self.page.wait_for_selector("#workspace:not(.ridotto)")
            self.assertEqual(
                self.page.get_attribute("#wsTabLog", "aria-selected"),
                "true",
                "la scheda scelta non e' stata ricordata",
            )
            self._apri()
            self.page.wait_for_selector("#workspace:not(.ridotto)")
            self.assertEqual(
                self.page.get_attribute("#wsTabLog", "aria-selected"), "true"
            )
        finally:
            self.page.evaluate("localStorage.removeItem('hub.workspace')")

    def test_B10c_la_coda_dei_compiti_funziona_nella_scheda_task(self):
        self._apri()
        self.page.evaluate("localStorage.removeItem('hub.workspace')")
        try:
            dentro = self.page.evaluate(
                "document.getElementById('workspace').contains(document.getElementById('coda'))"
            )
            self.assertTrue(dentro, "#coda deve stare nel pannello, non nel guscio")
            self.page.click("#wsTabTask")
            self.page.fill("#codaNuovo", "compito di prova T-101")
            self.page.press("#codaNuovo", "Enter")
            self.page.wait_for_selector(
                "#codaLista .compito >> text=compito di prova T-101", timeout=8000
            )
            self.assertIn("da fare", self.page.inner_text("#codaConti"))
        finally:
            _stato, dati = self.call("GET", "/api/tasks")
            for compito in dati.get("tasks", []):
                if compito["title"] == "compito di prova T-101":
                    self.call("DELETE", f"/api/tasks/{compito['id']}")
            self.page.evaluate("localStorage.removeItem('hub.workspace')")

    def test_B10d_pagina_errori_elenco_dettaglio_e_stato_vuoto(self):
        import json as _json

        voci = [
            {
                "id": "a1",
                "severity": "grave",
                "source": "salute",
                "title": "Ollama non disponibile",
                "cause": "Il servizio non risponde.",
                "impact": "",
                "suggestion": "Avvia Ollama.",
                "log": ["18:34:55 ERR ollama timeout"],
                "at": "2026-09-29T16:34:55+00:00",
            },
            {
                "id": "b2",
                "severity": "flusso",
                "source": "flusso",
                "title": "Errore nel passo Revisore",
                "cause": "",
                "impact": "",
                "suggestion": "",
                "log": [],
                "at": None,
            },
        ]
        self._apri()
        self.page.route(
            "**/api/errors",
            lambda r: r.fulfill(
                status=200,
                content_type="application/json",
                body=_json.dumps({"errors": voci, "count": 2}),
            ),
        )
        try:
            self.page.evaluate("vai('plancia', 'errori')")
            self.page.wait_for_selector(".err-voce", timeout=8000)
            self.assertEqual(self.page.locator(".err-voce").count(), 2)
            self.assertTrue(self.page.is_visible("text=Stato dei componenti"))
            dett = self.page.text_content(".err-dett")
            self.assertIn("Causa", dett)
            self.assertIn("Cosa fare", dett)
            self.assertIn("ollama timeout", dett)
            self.assertNotIn("Impatto", dett, "una sezione vuota non si mostra")
            self.assertIn("Gravi 1", self.page.text_content(".err-elenco"))
            self.assertIn("Flussi 1", self.page.text_content(".err-elenco"))
            self.page.click("[data-err-sel='b2']")
            dett = self.page.text_content(".err-dett")
            for assente in ("Causa", "Impatto", "Cosa fare", "Log"):
                self.assertNotIn(assente, dett, f"«{assente}» vuoto non va mostrato")
            self.page.click("[data-err-filtro='gravi']")
            self.assertEqual(self.page.locator(".err-voce").count(), 1)
            # Copia: in Chromium senza permesso sugli appunti scatta il
            # ripiego, che seleziona il testo.
            self.page.click("[data-err-filtro='tutti']")
            self.page.click("[data-err-sel='a1']")
            self.page.click("[data-err='copia']")
            self.page.wait_for_function(
                "document.getElementById('errCopia') || /copiato/.test(document.querySelector('.err-az').innerText)"
            )
            # Il pannello si apre sulla scheda Log.
            self.page.click("[data-err='workspace']")
            self.assertEqual(
                self.page.get_attribute("#wsTabLog", "aria-selected"), "true"
            )
            # Stato vuoto.
            self.page.unroute("**/api/errors")
            self.page.route(
                "**/api/errors",
                lambda r: r.fulfill(
                    status=200,
                    content_type="application/json",
                    body=_json.dumps({"errors": [], "count": 0}),
                ),
            )
            self.page.evaluate("vai('plancia', 'oggi')")
            self.page.evaluate("vai('plancia', 'errori')")
            self.page.wait_for_selector(
                "text=Nessun errore: tutti i componenti sono sani", timeout=8000
            )
            # Errore di rete: stato con «riprova».
            self.page.unroute("**/api/errors")
            self.page.route("**/api/errors", lambda r: r.abort())
            self.page.evaluate("vai('plancia', 'oggi')")
            self.page.evaluate("vai('plancia', 'errori')")
            self.page.wait_for_selector("[data-err='riprova']", timeout=8000)
            self.page.unroute("**/api/errors")
            self.page.click("[data-err='riprova']")
            self.page.wait_for_selector(
                ".err-vuoto[data-stato='empty'], .err-voce", timeout=8000
            )
        finally:
            self.page.unroute_all()
            self.page.evaluate("localStorage.removeItem('hub.workspace')")

    def _plancia_dati(self, missioni, in_attesa, speso, tetto):
        """Imposta lo stato del client come lo darebbe il flusso SSE e ridisegna la Plancia."""
        self.page.evaluate(
            """(d) => {
              state.missions = d.missioni; state.interrupted = d.missioni.filter(m => !m.running && m.closed === false).map(m => m.id);
              state.waiting = d.attese; state.spentToday = d.speso; state.impostazioni = d.tetto ? {tetto_giorno: d.tetto} : {};
              renderPropriaSeServe();
            }""",
            {"missioni": missioni, "attese": in_attesa, "speso": speso, "tetto": tetto},
        )

    def test_B10e_plancia_mostra_i_dati_veri_e_lo_stato_vuoto(self):
        import json as _json

        salute = {
            "status": "degraded",
            "components": {},
            "details": {},
            "items": [
                {
                    "component": "governor",
                    "label": "Governor",
                    "status": "healthy",
                    "detail": "Governor in osservazione.",
                },
                {
                    "component": "tool",
                    "label": "Strumenti",
                    "status": "healthy",
                    "detail": "ok",
                },
                {
                    "component": "ollama",
                    "label": "Ollama",
                    "status": "degraded",
                    "detail": "Ollama non risponde.",
                },
            ],
        }
        missioni = [
            {
                "id": "aaaa1111bbbb",
                "objective": "Rifare la Plancia",
                "boss": "Direttore",
                "running": True,
                "closed": False,
                "messages": 7,
                "startedAt": 1790000000,
            },
            {
                "id": "cccc2222dddd",
                "objective": "Missione a meta",
                "boss": "Direttore",
                "running": False,
                "closed": False,
                "messages": 3,
                "startedAt": 1790000100,
            },
            {
                "id": "eeee3333ffff",
                "objective": "Missione chiusa bene",
                "boss": "Direttore",
                "running": False,
                "closed": True,
                "messages": 9,
                "startedAt": 1790000200,
            },
        ]
        attese = [
            {
                "id": "w1",
                "agentId": "a",
                "agentName": "Direttore",
                "label": "Eseguire un comando",
                "detail": "git merge WO-0007",
                "key": "terminal",
            }
        ]
        self._apri()
        self.page.route(
            "**/api/health",
            lambda r: r.fulfill(
                status=200, content_type="application/json", body=_json.dumps(salute)
            ),
        )
        chiamate = []
        self.page.route(
            "**/api/approvals/*",
            lambda r: (
                chiamate.append((r.request.url, r.request.post_data)),
                r.fulfill(status=200, content_type="application/json", body="{}"),
            ),
        )
        self.page.route(
            "**/api/missions/*/stop",
            lambda r: (
                chiamate.append((r.request.url, r.request.post_data)),
                r.fulfill(status=200, content_type="application/json", body="{}"),
            ),
        )
        try:
            # All'apertura la Plancia ha gia' letto la salute vera: la si rilegge con il finto.
            # _apri() atterra sempre su plancia/oggi, quindi la lettura vera puo' essere
            # ancora in volo (planciaCaricaSalute ignora una seconda chiamata finche'
            # `inVolo` e' vero e poi sovrascriverebbe il finto con il vero): si attende
            # che sia finita prima di sostituirla.
            self.page.wait_for_function(
                "plancia.stato !== 'loading' && !plancia.inVolo", timeout=8000
            )
            self.page.evaluate(
                "plancia.quando = 0; plancia.salute = null; plancia.stato = 'loading'"
            )
            self.page.evaluate("vai('plancia', 'oggi')")
            self.page.wait_for_selector(".pln-tile", timeout=8000)
            self._plancia_dati(missioni, attese, 1.5, 5)
            self.page.wait_for_selector(
                "text=Governor: Governor in osservazione.", timeout=8000
            )
            testo = self.page.inner_text("#paginaPropria")
            self.assertIn("Una missione sta lavorando per te.", testo)
            self.assertIn("1 decisione ti aspetta", testo)
            self.assertIn("$1.500", testo)
            self.assertIn("tetto $5", testo)
            self.assertIn("2 / 3", testo, "componenti sani su totale, da /api/health")
            self.assertIn("1 degradato", testo)
            self.assertIn("1 interrotta", testo)
            self.assertIn("Rifare la Plancia", testo)
            self.assertIn("In corso", testo)
            self.assertIn("Interrotta", testo)
            self.assertIn("Completata", testo)
            self.assertIn("Direttore chiede: Eseguire un comando", testo)
            self.assertNotIn(
                "VRAM", testo, "senza una fonte reale il riquadro VRAM non si disegna"
            )
            self.assertNotIn("Avvisi recenti", testo)
            # Nessun numero dimostrativo: le cifre della tavola non compaiono.
            for finto in ("13 / 15", "€ 1,84", "M-0142", "6,1 / 8,0"):
                self.assertNotIn(finto, testo)
            # Il riquadro Salute e' un vero collegamento al pannello errori.
            self.assertEqual(
                self.page.get_attribute(
                    "a.pln-tile[data-vai='plancia/errori']", "href"
                ),
                "#/plancia/errori",
            )
            # Le azioni rapide restano tutte.
            for etichetta in (
                "Affida una missione",
                "Confronto",
                "File del progetto",
                "Costi",
                "Chiavi",
            ):
                self.assertTrue(
                    self.page.is_visible(f".pln-rapide >> text={etichetta}"), etichetta
                )
            # Le azioni esistenti funzionano: permetti, nega, ferma (con
            # conferma), riprendi.
            self.page.click("[data-plc-yes='w1']")
            self.page.click("[data-plc-no='w1']")
            # La conferma di «Ferma»: si accetta al posto del gestore che la
            # scarta di norma.
            self.page.remove_listener("dialog", _dismiss_dialog)
            self.page.once("dialog", lambda dlg: dlg.accept())
            try:
                self.page.click("[data-plc-mstop='aaaa1111bbbb']")
            finally:
                self.page.on("dialog", _dismiss_dialog)
            self.assertTrue(self.page.is_visible("[data-plc-mresume='cccc2222dddd']"))
            self.page.wait_for_timeout(300)
            urls = [u for u, _ in chiamate]
            self.assertTrue(
                any(
                    u.endswith("/api/approvals/w1") and '"approved":true' in (b or "")
                    for u, b in chiamate
                ),
                chiamate,
            )
            self.assertTrue(
                any(
                    u.endswith("/api/approvals/w1") and '"approved":false' in (b or "")
                    for u, b in chiamate
                ),
                chiamate,
            )
            self.assertTrue(
                any(u.endswith("/api/missions/aaaa1111bbbb/stop") for u in urls), urls
            )
            # Il clic sul riquadro Salute porta al pannello errori.
            self.page.click("a.pln-tile[data-vai='plancia/errori']")
            self.page.wait_for_function(
                "location.hash === '#/plancia/errori'", timeout=3000
            )
            # Stato vuoto: nessuna missione, nessuna decisione, nessuna spesa.
            self.page.evaluate("vai('plancia', 'oggi')")
            self._plancia_dati([], [], 0, 0)
            testo = self.page.inner_text("#paginaPropria")
            self.assertIn("Tutto fermo: nessun lavoro in corso.", testo)
            self.assertIn("Nessuna decisione in attesa", testo)
            self.assertIn("Nessuna missione ancora", testo)
            self.assertIn("Nessun tetto giornaliero impostato", testo)
            # Errore di /api/health: il riquadro lo dice e resta un
            # collegamento.
            self.page.unroute("**/api/health")
            self.page.route("**/api/health", lambda r: r.abort())
            self.page.evaluate(
                "plancia.quando = 0; plancia.salute = null; plancia.stato = 'loading'"
            )
            self.page.evaluate("vai('plancia', 'errori'); vai('plancia', 'oggi')")
            self.page.wait_for_selector(
                "text=Non riesco a leggere lo stato dei componenti", timeout=8000
            )
            self.assertTrue(
                self.page.is_visible("a.pln-tile[data-vai='plancia/errori']")
            )
        finally:
            self.page.unroute_all()
            self.page.evaluate("localStorage.removeItem('hub.workspace')")

    def test_B11_resume_e_visibile_per_paused_e_per_emergency_stop(self):
        """RFC-008 SS4.3 (revisione del Director): Resume esce sia da `paused`
        che da `emergency_stop` - deve essere premibile in entrambi i casi e
        non c'e' altrimenti. (T-106a: i comandi stanno nella barra dei
        controlli; senza nulla da riprendere il bottone non si disegna.)"""
        self._apri()
        casi = [
            ({"state": "paused", "autonomy_mode": "supervised"}, True),
            ({"state": "online", "autonomy_mode": "emergency_stop"}, True),
            ({"state": "online", "autonomy_mode": "supervised"}, False),
        ]
        for stato, atteso_presente in casi:
            esito = self.page.evaluate(
                """(s) => {
                  assistantOverview = s;
                  assistantFase = 'ok';
                  assistantAzioneInCorso = '';
                  const el = document.createElement('div');
                  el.innerHTML = assistantBarraHtml();
                  const b = el.querySelector('[data-asst-azione="resume"]');
                  return b ? { presente: true, disabilitato: b.disabled } : { presente: false, disabilitato: null };
                }""",
                stato,
            )
            self.assertEqual(
                esito["presente"],
                atteso_presente,
                f"Resume con stato={stato}: atteso presente={atteso_presente}",
            )
            if atteso_presente:
                self.assertFalse(
                    esito["disabilitato"],
                    f"Resume con stato={stato} deve essere premibile",
                )

    _STATO_FINTO = {
        "state": "online",
        "autonomy_mode": "supervised",
        "primary_model": "qwen3.5:9b",
        "active_tools": 4,
        "active_tasks": 1,
        "ryzhuk_os_reachable": True,
        "endpoint": "127.0.0.1:8802",
        "commit": "56e5eab0123456789",
    }
    _GRAFO_FINTO = {
        "nodes": [
            {
                "id": "assistant_core",
                "type": "assistant_core",
                "label": "Ryzhuk Assistant",
                "status": "online",
                "mock": False,
            },
            {
                "id": "os:ryzhuk_os",
                "type": "ryzhuk_os",
                "label": "Ryzhuk OS",
                "status": "online",
                "mock": False,
            },
            {
                "id": "tool:shell.run",
                "type": "tool",
                "label": "shell.run",
                "status": "idle",
                "mock": False,
            },
        ],
        "edges": [
            {
                "id": "e1",
                "type": "observes",
                "source": "assistant_core",
                "target": "os:ryzhuk_os",
            },
            {
                "id": "e2",
                "type": "uses_tool",
                "source": "assistant_core",
                "target": "tool:shell.run",
            },
        ],
    }

    def _mocka_assistente(self, stato=None, config=None, verso_config=None):
        """Assistant finto a livello di rete del browser: `stato` cambia con i
        PATCH /config e con i POST di controllo, come farebbe il servizio.
        Restituisce l'elenco delle richieste mutanti ricevute."""
        stato = dict(self._STATO_FINTO if stato is None else stato)
        config = {"workspace_path": "C:\\lavoro\\ryzhuk"} if config is None else config
        richieste = []

        def risposta(route, corpo, status=200):
            route.fulfill(
                status=status, content_type="application/json", body=json.dumps(corpo)
            )

        def gestore(route):
            req = route.request
            percorso = req.url.split("/api/assistant/v1", 1)[1].split("?")[0]
            if percorso.startswith("/events") or percorso.startswith("/graph/events"):
                route.abort()
                return
            if req.method == "GET":
                if percorso == "/status":
                    risposta(route, stato)
                elif percorso == "/config":
                    risposta(route, config)
                elif percorso == "/graph":
                    risposta(route, self._GRAFO_FINTO)
                else:
                    risposta(route, {"error": "not_found"}, 404)
                return
            corpo = json.loads(req.post_data) if req.post_data else {}
            richieste.append((req.method, percorso, corpo))
            if percorso == "/config":
                stato.update(corpo)
                config.update({k: v for k, v in corpo.items() if k in config})
            elif percorso == "/pause":
                stato["state"] = "paused"
            elif percorso == "/resume":
                stato["state"] = "online"
                if stato.get("autonomy_mode") == "emergency_stop":
                    stato["autonomy_mode"] = "supervised"
            risposta(
                route, {"decision": {"decision": "allow", "reason": "ok"}, "result": {}}
            )

        self.page.route("**/api/assistant/v1/**", gestore)
        self.addCleanup(lambda: self.page.unroute("**/api/assistant/v1/**", gestore))
        return richieste

    def test_B11a_le_17_schede_sono_raggiungibili_dalla_colonna(self):
        """T-106a: la colonna raggruppa le 17 schede di RFC-008 D11 in
        quattro gruppi; ogni scheda e' raggiungibile con un clic, la scheda
        attiva porta aria-current e le non costruite l'etichetta «in arrivo»."""
        self._mocka_assistente()
        self._apri()
        self.page.evaluate("vai('assistente', 'pannello')")
        self.page.wait_for_selector(
            'nav[aria-label="Schede dell\'assistente"] [data-asst-scheda]', timeout=8000
        )
        colonna = 'nav[aria-label="Schede dell\'assistente"]'
        ids = self.page.eval_on_selector_all(
            f"{colonna} [data-asst-scheda]", "els => els.map(e => e.dataset.asstScheda)"
        )
        self.assertEqual(len(ids), 17)
        self.assertEqual(len(set(ids)), 17)
        gruppi = self.page.eval_on_selector_all(
            f"{colonna} .asst-gruppo-t", "els => els.map(e => e.textContent)"
        )
        self.assertEqual(gruppi, ["Stato", "Capacità", "Controllo", "Lavoro"])
        for scheda in ids:
            self.page.click(f"{colonna} [data-asst-scheda='{scheda}']")
            self.assertEqual(
                self.page.get_attribute(
                    f"{colonna} [data-asst-scheda='{scheda}']", "aria-current"
                ),
                "page",
                f"la scheda {scheda} deve risultare attiva",
            )
            self.assertEqual(
                self.page.locator(f"{colonna} [aria-current='page']").count(), 1
            )
            self.page.wait_for_function(
                "document.getElementById('asstContenuto').innerText.trim().length > 0",
                timeout=8000,
            )
        self.page.click(f"{colonna} [data-asst-scheda='observability']")
        self.assertIn("Disponibile con T-018", self.page.inner_text("#asstContenuto"))
        self.assertIn(
            "in arrivo",
            self.page.inner_text(f"{colonna} [data-asst-scheda='observability']"),
        )
        self.assertNotIn(
            "in arrivo",
            self.page.inner_text(f"{colonna} [data-asst-scheda='overview']"),
        )
        # la barra dei controlli resta su ogni scheda
        self.assertEqual(self.page.locator("#asstBarra").count(), 1)
        self.assertIn("connesso", self.page.inner_text("#asstStatoBarra"))

    def test_B11b_arresto_di_emergenza_chiede_conferma_e_chiama_la_rotta(self):
        """T-106a: l'arresto di emergenza sta nella barra, passa dal modale
        (mai window.confirm) e chiama PATCH /config {autonomy_mode:
        emergency_stop}; poi «Riprendi da arresto» chiama POST /resume. Nulla
        di tutto cio' resta nella Panoramica."""
        dialoghi = []
        richieste = self._mocka_assistente()
        self._apri()
        self.page.on("dialog", lambda d: dialoghi.append(d.message))
        self.page.evaluate("vai('assistente', 'pannello')")
        self.page.wait_for_selector(
            "#asstBarra [data-asst-azione='emergency_stop']", timeout=8000
        )
        self.page.wait_for_selector("#asstContenuto .riquadro", timeout=8000)
        self.assertEqual(
            self.page.locator("#asstContenuto [data-asst-azione]").count(), 0
        )
        # T-106b: endpoint e commit non fanno parte di AssistantStatusDto: la
        # barra non li mostra
        self.assertNotIn("127.0.0.1:8802", self.page.inner_text("#asstBarra"))
        self.assertNotIn("56e5eab", self.page.inner_text("#asstBarra"))
        # annulla: nessuna richiesta
        self.page.click("[data-asst-azione='emergency_stop']")
        self.page.wait_for_selector("#asstConfermaEmergenza", timeout=4000)
        self.assertEqual(richieste, [])
        self.page.click("#asstAnnullaEmergenza")
        self.assertEqual(richieste, [])
        # conferma: la rotta attesa, poi lo stato nella barra
        self.page.click("[data-asst-azione='emergency_stop']")
        self.page.click("#asstConfermaEmergenza")
        self.page.wait_for_function(
            "document.getElementById('asstStatoBarra').innerText.includes('arresto di emergenza')",
            timeout=8000,
        )
        self.assertEqual(
            richieste, [("PATCH", "/config", {"autonomy_mode": "emergency_stop"})]
        )
        self.assertEqual(dialoghi, [], "nessun confirm/alert del browser")
        self.page.wait_for_selector(
            "#asstBarra [data-asst-azione='resume']", timeout=4000
        )
        self.assertIn("Riprendi da arresto", self.page.inner_text("#asstBarra"))
        self.page.click("#asstBarra [data-asst-azione='resume']")
        self.page.wait_for_function(
            "document.getElementById('asstStatoBarra').innerText.includes('connesso')",
            timeout=8000,
        )
        self.assertEqual(richieste[-1], ("POST", "/resume", {}))

    def test_B11c_modalita_pausa_e_percorso_usano_le_rotte_esistenti(self):
        """T-106a: la modalita' e' un `.seg` che invia PATCH /config
        {autonomy_mode}; Pausa chiama POST /pause e diventa Riprendi; la
        presenza e percorso della sede non sono nel contratto (T-106b) e non si disegnano.
        """
        richieste = self._mocka_assistente()
        self._apri()
        self.page.evaluate("vai('assistente', 'pannello')")
        self.page.wait_for_selector("#asstBarra [data-asst-modo]", timeout=8000)
        modi = self.page.eval_on_selector_all(
            "#asstBarra [data-asst-modo]", "els => els.map(e => e.dataset.asstModo)"
        )
        self.assertEqual(
            modi, ["locked", "manual", "supervised", "mission", "sandbox", "safe_mode"]
        )
        self.assertEqual(
            self.page.get_attribute(
                "#asstBarra [data-asst-modo='supervised']", "aria-pressed"
            ),
            "true",
        )
        self.assertEqual(
            self.page.locator("#asstBarra [data-asst-presenza]").count(),
            0,
            "presenza non esposta: non si disegna",
        )
        self.page.click("#asstBarra [data-asst-modo='manual']")
        self.page.wait_for_function(
            "document.querySelector(\"#asstBarra [data-asst-modo='manual']\").getAttribute('aria-pressed') === 'true'",
            timeout=8000,
        )
        self.assertEqual(
            richieste[-1], ("PATCH", "/config", {"autonomy_mode": "manual"})
        )
        self.page.wait_for_selector("#asstEsito .chip", timeout=4000)
        self.page.click("#asstBarra [data-asst-azione='pause']")
        self.page.wait_for_selector(
            "#asstBarra [data-asst-azione='resume']", timeout=8000
        )
        self.assertEqual(richieste[-1], ("POST", "/pause", {}))
        self.assertIn("in pausa", self.page.inner_text("#asstStatoBarra"))
        # sede (T-106b): solo i campi di AssistantStatusDto; niente percorso,
        # repository, commit, endpoint
        self.page.wait_for_selector("#asstHSede", timeout=8000)
        sede = self.page.inner_text("#asstHSede >> xpath=ancestor::section")
        for atteso in (
            "Modello principale",
            "Tool attivi",
            "Task attivi",
            "Ryzhuk OS",
            "Replica audit",
        ):
            self.assertIn(atteso, sede)
        for assente in (
            "Repository",
            "Commit",
            "API",
            "Percorso",
            "Cartella principale",
        ):
            self.assertNotIn(assente, sede)
        self.assertEqual(self.page.locator("#asstSedePercorso").count(), 0)
        self.assertEqual(self.page.locator("[data-asst-salva-percorso]").count(), 0)
        # riquadro Neural Core con il grafo reale e niente auto-miglioramento
        # inventato
        self.assertEqual(
            self.page.locator("#asstContenuto .asst-nc svg circle").count() >= 3, True
        )
        self.assertIn(
            "3 nodi · 2 relazioni", self.page.inner_text("#asstContenuto .asst-nc")
        )
        self.assertNotIn("Auto-miglioramento", self.page.inner_text("#asstContenuto"))
        self.page.click("[data-asst-vai='neuralcore']")
        self.assertEqual(
            self.page.get_attribute("[data-asst-scheda='neuralcore']", "aria-current"),
            "page",
        )

    def test_B11d_la_barra_mostra_offline_e_non_configurato(self):
        """T-106a, RFC-008 D7: se l'Assistant non risponde la barra dice
        «offline» (o «non configurato») e non offre comandi; e' un degrado,
        non un errore bloccante, su ogni scheda."""

        def offline(route):
            route.fulfill(
                status=503,
                content_type="application/json",
                body=json.dumps({"state": "assistant_offline"}),
            )

        self.page.route("**/api/assistant/v1/**", offline)
        self.addCleanup(lambda: self.page.unroute("**/api/assistant/v1/**", offline))
        self._apri()
        self.page.evaluate("vai('assistente', 'pannello')")
        self.page.wait_for_function(
            "document.getElementById('asstStatoBarra') && document.getElementById('asstStatoBarra').innerText.includes('offline')",
            timeout=8000,
        )
        self.assertEqual(self.page.locator("#asstBarra button").count(), 0)
        self.assertIn("Assistant offline", self.page.inner_text("#asstContenuto"))
        self.page.click("[data-asst-scheda='tools']")
        self.assertIn("offline", self.page.inner_text("#asstStatoBarra"))
        self.assertEqual(self.page.locator("#asstBarra").count(), 1)

    # -- T-106b: Memoria (grafo, scheda, coda del Curator) e Neural Core -----
    # Rotte di Ryzhuk OS mockate a livello di rete del browser: dati di prova
    # dichiarati come tali, nessun ricordo vero viene toccato.

    _RICORDI_FINTI = [
        {
            "source": "hierarchical_memory",
            "id": "m-uno",
            "level": "project",
            "scopeId": "prova",
            "title": "Decisione di prova",
            "text": "Testo del primo ricordo di prova.",
            "status": "active",
            "score": 0.9,
            "revision": 3,
            "importance": 0.8,
            "confidence": 0.9,
            "sensitivity": "internal",
            "links": ["m-due"],
            "updatedAt": 1790000000.0,
        },
        {
            "source": "hierarchical_memory",
            "id": "m-due",
            "level": "project",
            "scopeId": "prova",
            "title": "Secondo di prova",
            "text": "Secondo ricordo.",
            "status": "active",
            "score": 0.5,
            "revision": 1,
            "importance": None,
            "confidence": None,
            "sensitivity": "private",
            "links": [],
            "updatedAt": 1790000100.0,
        },
        {
            "source": "hierarchical_memory",
            "id": "m-tre",
            "level": "agent",
            "scopeId": "ag1",
            "title": "Terzo di prova",
            "text": "Ricordo di livello agente.",
            "status": "locked",
            "score": 0.4,
            "revision": 2,
            "importance": 0.5,
            "confidence": 0.7,
            "sensitivity": "internal",
            "links": [],
            "updatedAt": 1790000200.0,
        },
        {
            "source": "hierarchical_memory",
            "id": "m-quattro",
            "level": "personal",
            "scopeId": "owner",
            "title": "Quarto di prova",
            "text": "Ricordo personale.",
            "status": "active",
            "score": 0.3,
            "revision": 5,
            "importance": 0.2,
            "confidence": 0.6,
            "sensitivity": "private",
            "links": [],
            "updatedAt": 1790000300.0,
        },
    ]
    _CODA_FINTA = [
        {
            "id": "q-uno",
            "status": "sensitive",
            "reason": "segreto rilevato nel testo",
            "level": "project",
            "scopeId": "prova",
            "kind": "new",
            "targetId": "",
            "candidate": {"title": "Da mascherare", "text": "testo [mascherato]"},
        },
        {
            "id": "q-due",
            "status": "conflict_detected",
            "reason": "conflitto di revisione",
            "level": "project",
            "scopeId": "prova",
            "kind": "update",
            "targetId": "m-uno",
            "candidate": {"title": "In conflitto", "text": "altro testo"},
        },
    ]

    def _mocka_memoria(self, ricordi=None, coda=None):
        """Restituisce l'elenco delle richieste mutanti: (metodo, percorso+query, corpo)."""
        ricordi = json.loads(
            json.dumps(self._RICORDI_FINTI if ricordi is None else ricordi)
        )
        coda = json.loads(json.dumps(self._CODA_FINTA if coda is None else coda))
        mutanti = []

        def gestore(route):
            req = route.request
            percorso = req.url.split("/api/memory", 1)[1]
            nome = percorso.split("?")[0]

            def ris(corpo, status=200):
                route.fulfill(
                    status=status,
                    content_type="application/json",
                    body=json.dumps(corpo),
                )

            if req.method == "GET" and nome == "/search":
                ris({"results": ricordi})
            elif req.method == "GET" and nome == "/review-queue":
                ris({"queue": coda})
            elif req.method == "DELETE":
                mutanti.append(("DELETE", percorso, None))
                ricordo = next(r for r in ricordi if r["id"] == nome.rsplit("/", 1)[1])
                ricordo["status"] = "archived"
                ricordo["revision"] += 1
                ris({"memory": ricordo})
            elif req.method == "POST" and nome.endswith("/decide"):
                corpo = json.loads(req.post_data)
                mutanti.append(("POST", percorso, corpo))
                voce = next(v for v in coda if v["id"] == nome.split("/")[2])
                voce["status"] = "approved"
                voce["decidedBy"] = "operatore"
                voce["decidedAction"] = corpo["action"]
                ris({"entry": voce, "auditRef": "ref1"})
            else:
                ris({"error": "non previsto nella prova"}, 404)

        self.page.route("**/api/memory/**", gestore)
        self.addCleanup(lambda: self.page.unroute("**/api/memory/**", gestore))
        return mutanti

    def _apri_scheda_assistant(self, scheda):
        self._apri()
        self.page.evaluate("vai('assistente', 'pannello')")
        self.page.click(f'[data-asst-scheda="{scheda}"]')

    def test_B11e_memoria_grafo_dai_risultati_e_filtro_per_livello(self):
        """T-106b: il grafo ha un nodo per ricordo dei risultati, colorato per
        livello e con il nodo centrale dell'Assistant; le linee vengono solo
        dal campo `links`; il filtro a pillola nasconde un livello; il clic su
        un nodo apre la scheda con i metadati che il dato contiene."""
        self._mocka_memoria()
        self._apri_scheda_assistant("memory")
        self.page.wait_for_selector("#memVista svg .mem-nodo", timeout=8000)
        self.assertEqual(self.page.locator("#memVista svg .mem-nodo").count(), 4)
        self.assertIn("Ryzhuk Assistant", self.page.text_content("#memVista svg"))
        self.assertEqual(
            self.page.locator("#memVista svg .mem-arco").count(),
            1,
            "solo il collegamento dichiarato in `links`",
        )
        pillola = self.page.inner_text("[data-mem-liv='project']")
        self.assertIn("Progetto", pillola)
        self.assertIn("2", pillola, "conteggio reale dei ricordi di livello project")
        self.assertIn("1 collegamento", self.page.inner_text("#memVista"))
        self.assertIn("Seleziona un ricordo", self.page.inner_text("#memScheda"))
        # filtro per livello
        self.page.click("[data-mem-liv='project']")
        self.page.wait_for_function(
            "document.querySelectorAll('#memVista svg .mem-nodo').length === 2",
            timeout=4000,
        )
        self.assertEqual(self.page.locator("#memVista svg .mem-arco").count(), 0)
        self.assertEqual(
            self.page.get_attribute("[data-mem-liv='project']", "aria-pressed"), "false"
        )
        self.page.click("[data-mem-liv='project']")
        self.page.wait_for_function(
            "document.querySelectorAll('#memVista svg .mem-nodo').length === 4",
            timeout=4000,
        )
        # clic sul nodo: scheda con i metadati veri (nessun campo inventato)
        self.page.click(
            "#memVista svg .mem-nodo[data-mem-nodo='m-uno'] circle:nth-of-type(2)"
        )
        self.page.wait_for_selector("#memHScheda", timeout=4000)
        scheda = self.page.inner_text("#memScheda")
        self.assertIn("Decisione di prova", scheda)
        self.assertIn("Testo del primo ricordo di prova.", scheda)
        self.assertIn("attivo", scheda)
        self.assertIn("Revisione", scheda)
        self.assertIn("internal", scheda)
        self.assertNotIn("Scade il", scheda, "il dato non ha una scadenza")
        self.assertNotIn("undefined", scheda)
        # il collegato e' cliccabile e apre l'altro ricordo
        self.page.click("[data-mem-collegato='m-due']")
        self.page.wait_for_function(
            "document.getElementById('memHScheda').innerText === 'Secondo di prova'",
            timeout=4000,
        )
        # strumenti presenti solo se la rotta esiste: niente «Sposta di
        # livello», niente «Versione precedente»
        strumenti = self.page.inner_text("#memScheda")
        self.assertNotIn("Sposta di livello", strumenti)
        self.assertNotIn("Versione precedente", strumenti)

    def test_B11f_memoria_archivia_chiede_conferma_e_chiama_delete_con_la_revisione(
        self,
    ):
        """T-106b: l'azione pericolosa passa dal modale dell'app (mai
        window.confirm); solo dopo la conferma parte la DELETE, con la
        revisione letta dalla scheda."""
        dialoghi = []
        mutanti = self._mocka_memoria()
        self._apri_scheda_assistant("memory")
        self.page.on("dialog", lambda d: dialoghi.append(d.message))
        self.page.wait_for_selector("#memVista svg .mem-nodo", timeout=8000)
        self.page.click(
            "#memVista svg .mem-nodo[data-mem-nodo='m-uno'] circle:nth-of-type(2)"
        )
        self.page.wait_for_selector("#memDArchivia", timeout=4000)
        self.assertIn("pericolosa", self.page.get_attribute("#memDArchivia", "class"))
        self.page.click("#memDArchivia")
        self.page.wait_for_selector("#memConfermaArchivia", timeout=4000)
        self.assertEqual(mutanti, [])
        self.page.click("#memAnnullaArchivia")
        self.assertEqual(mutanti, [])
        self.page.click("#memDArchivia")
        self.page.click("#memConfermaArchivia")
        self.page.wait_for_function(
            "document.getElementById('memScheda').innerText.includes('archiviato')",
            timeout=4000,
        )
        self.assertEqual(mutanti, [("DELETE", "/project/prova/m-uno?revision=3", None)])
        self.assertIn("Archiviato.", self.page.inner_text("#memScheda"))
        self.assertEqual(dialoghi, [], "nessun confirm/alert del browser")

    def test_B11g_memoria_coda_del_curator_conteggi_e_una_decisione(self):
        """T-106b: la coda mostra le voci vere con i conteggi per motivo e la
        decisione `approve` passa dal modale e chiama la rotta `decide`."""
        mutanti = self._mocka_memoria()
        self._apri_scheda_assistant("memory")
        self.page.wait_for_selector("#memCodaLista .mem-q", timeout=8000)
        self.assertEqual(self.page.locator("#memCodaLista .mem-q").count(), 2)
        testata = self.page.inner_text("#memHCoda >> xpath=..")
        self.assertIn("2 da decidere", testata)
        self.assertIn("sensibile 1", testata)
        self.assertIn("conflitto 1", testata)
        testo = self.page.inner_text("#memCodaLista")
        self.assertIn("segreto rilevato nel testo", testo)
        # «Archivia» esiste solo dove la voce ha un ricordo di riferimento
        self.assertEqual(
            self.page.locator(
                "[data-mem-decidi='q-uno'][data-mem-azione='archive']"
            ).count(),
            0,
        )
        self.assertEqual(
            self.page.locator(
                "[data-mem-decidi='q-due'][data-mem-azione='archive']"
            ).count(),
            1,
        )
        self.page.click("[data-mem-decidi='q-uno'][data-mem-azione='approve']")
        self.page.wait_for_selector("#memConfermaDecisione", timeout=4000)
        self.assertEqual(mutanti, [])
        self.page.click("#memConfermaDecisione")
        self.page.wait_for_selector(
            "[data-mem-decidi='q-uno'][data-mem-azione='approve']",
            state="detached",
            timeout=4000,
        )
        self.assertEqual(
            mutanti, [("POST", "/review-queue/q-uno/decide", {"action": "approve"})]
        )
        self.assertIn(
            "Deciso da operatore (approve)", self.page.inner_text("#memCodaLista")
        )
        self.assertIn("1 da decidere", self.page.inner_text("#memHCoda >> xpath=.."))

    def test_B11h_memoria_stati_vuoto_e_senza_permesso(self):
        """T-106b, D11: risultati vuoti -> stato «empty» con cosa fare; coda
        negata al non proprietario -> «Non autorizzato»."""

        def gestore(route):
            percorso = route.request.url.split("/api/memory", 1)[1].split("?")[0]
            if percorso == "/search":
                route.fulfill(
                    status=200, content_type="application/json", body='{"results": []}'
                )
            else:
                route.fulfill(
                    status=403,
                    content_type="application/json",
                    body='{"error": "solo il proprietario"}',
                )

        self.page.route("**/api/memory/**", gestore)
        self.addCleanup(lambda: self.page.unroute("**/api/memory/**", gestore))
        self._apri_scheda_assistant("memory")
        self.page.wait_for_function(
            "document.getElementById('memVista').innerText.includes('Nessun ricordo')",
            timeout=8000,
        )
        self.assertIn("Nuovo ricordo", self.page.inner_text("#memVista"))
        self.page.wait_for_function(
            "document.getElementById('memCodaLista').innerText.includes('Non autorizzato')",
            timeout=8000,
        )
        self.assertIn("solo il proprietario", self.page.inner_text("#memCodaLista"))

    def test_B11i_neural_core_nodi_di_prova_tratteggiati_e_permesso_con_conferma(self):
        """T-106b: i nodi `mock:true` sono tratteggiati e dichiarati «dati di
        prova»; le azioni sul nodo ci sono solo se il tipo le espone e quella
        su un permesso passa dal modale."""
        grafo = {
            "nodes": [
                {
                    "id": "assistant_core",
                    "type": "assistant_core",
                    "label": "Ryzhuk Assistant",
                    "owner": "assistant",
                    "status": "online",
                    "mock": False,
                },
                {
                    "id": "permission:write_files",
                    "type": "permission",
                    "label": "write_files",
                    "owner": "assistant",
                    "status": "idle",
                    "mock": False,
                },
                {
                    "id": "voice:demo",
                    "type": "voice",
                    "label": "Voce demo",
                    "owner": "assistant",
                    "status": "idle",
                    "mock": True,
                },
            ],
            "edges": [
                {
                    "id": "e1",
                    "type": "uses",
                    "source": "assistant_core",
                    "target": "permission:write_files",
                    "mock": False,
                }
            ],
        }
        azioni = []

        def gestore(route):
            req = route.request
            percorso = req.url.split("/api/assistant/v1", 1)[1].split("?")[0]
            if percorso.startswith("/events") or percorso.startswith("/graph/events"):
                route.abort()
            elif req.method == "GET" and percorso == "/graph":
                route.fulfill(
                    status=200, content_type="application/json", body=json.dumps(grafo)
                )
            elif req.method == "GET" and percorso.startswith("/nodes/"):
                nodo = next(
                    n for n in grafo["nodes"] if n["id"] == percorso[len("/nodes/") :]
                )
                nodo = dict(
                    nodo,
                    risk_level="high",
                    config_ref="cfg/permissions",
                    metrics={"richieste": 4},
                )
                route.fulfill(
                    status=200, content_type="application/json", body=json.dumps(nodo)
                )
            elif req.method == "POST":
                azioni.append((req.method, percorso))
                route.fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps(
                        {
                            "decision": {"decision": "allow", "reason": "ok"},
                            "result": {},
                        }
                    ),
                )
            else:
                route.fulfill(status=200, content_type="application/json", body="{}")

        self.page.route("**/api/assistant/v1/**", gestore)
        self.addCleanup(lambda: self.page.unroute("**/api/assistant/v1/**", gestore))
        self._apri_scheda_assistant("neuralcore")
        self.page.wait_for_selector("#neuralGrafoBox canvas", timeout=8000)
        self.assertEqual(self.page.evaluate("neuralCy.nodes('.nc-mock').length"), 1)
        self.assertEqual(
            self.page.evaluate(
                "neuralCy.nodes('.nc-mock').first().style('border-style')"
            ),
            "dashed",
        )
        self.assertIn(
            "dati di prova",
            self.page.evaluate("neuralCy.nodes('.nc-mock').first().data('label')"),
        )
        self.assertIn("tratteggiato = dati di prova", self.page.inner_text(".nc"))
        self.page.click("#ncVista")
        self.page.wait_for_selector("#neuralListaBox button", timeout=4000)
        self.assertIn(
            "dati di prova",
            self.page.inner_text("#neuralListaBox button[data-nc-nodo='voice:demo']"),
        )
        self.page.click("#neuralListaBox button[data-nc-nodo='voice:demo']")
        self.page.wait_for_function(
            "document.getElementById('neuralDettaglio').innerText.includes('dati di prova')",
            timeout=4000,
        )
        self.assertIn("non espone azioni", self.page.inner_text("#neuralDettaglio"))
        self.page.click("#neuralListaBox button[data-nc-nodo='permission:write_files']")
        self.page.wait_for_selector(
            "#neuralDettaglio [data-nc-azione='enable']", timeout=4000
        )
        self.assertIn("richieste", self.page.inner_text("#neuralDettaglio"))
        self.assertIn("cfg/permissions", self.page.inner_text("#neuralDettaglio"))
        self.assertEqual(
            self.page.locator("#neuralDettaglio [data-nc-azione='test']").count(), 0
        )
        self.page.click("#neuralDettaglio [data-nc-azione='enable']")
        self.page.wait_for_selector("#ncConfermaAzione", timeout=4000)
        self.assertEqual(azioni, [])
        self.page.click("#ncConfermaAzione")
        for _ in range(20):
            if azioni:
                break
            self.page.wait_for_timeout(100)
        self.assertEqual(
            azioni, [("POST", "/nodes/permission:write_files/actions/enable")]
        )

    # -- T-106c: Approvazioni, Permessi, Snapshot, Strumenti/MCP, Registro modelli ----

    def _mocka_schede(self, gestore_rotte):
        """Assistant finto per le schede T-106c. `gestore_rotte(metodo, percorso,
        corpo)` restituisce (status, corpo) oppure None (-> 404). Restituisce
        l'elenco delle richieste mutanti (metodo, percorso, corpo)."""
        mutanti = []

        def gestore(route):
            req = route.request
            percorso = urllib.parse.unquote(
                req.url.split("/api/assistant/v1", 1)[1].split("?")[0]
            )
            if percorso.startswith("/events") or percorso.startswith("/graph/events"):
                route.abort()
                return
            corpo = json.loads(req.post_data) if req.post_data else None
            if req.method != "GET":
                mutanti.append((req.method, percorso, corpo))
            if req.method == "GET" and percorso == "/status":
                esito = (200, dict(self._STATO_FINTO))
            elif req.method == "GET" and percorso == "/config":
                esito = (200, {"workspace_path": "C:\\lavoro\\ryzhuk"})
            else:
                esito = gestore_rotte(req.method, percorso, corpo) or (
                    404,
                    {"error": "not_found", "message": "non trovato"},
                )
            route.fulfill(
                status=esito[0],
                content_type="application/json",
                body=json.dumps(esito[1]),
            )

        self.page.route("**/api/assistant/v1/**", gestore)
        self.addCleanup(lambda: self.page.unroute("**/api/assistant/v1/**", gestore))
        return mutanti

    def _cattura_scheda(self, nome):
        # Catture solo su richiesta (RZ_CATTURE_DIR): un test non scrive mai in un
        # percorso fisso della macchina (sul PC Windows /home/claude non
        # esiste).
        cartella = os.environ.get("RZ_CATTURE_DIR")
        if not cartella:
            return
        Path(cartella).mkdir(parents=True, exist_ok=True)
        self.page.set_viewport_size({"width": 1366, "height": 1000})
        self.page.evaluate(
            "() => { document.querySelectorAll('*').forEach((e) => { if (e.scrollTop) e.scrollTop = 0; }); window.scrollTo(0, 0); }"
        )
        self.page.screenshot(path=str(Path(cartella) / f"t106c-{nome}-1366.png"))

    _ALLOW = {
        "decision": "allow",
        "reason": "ok",
        "origin": "owner_command",
        "snapshot_required": False,
    }

    def test_B11j_approvazioni_elenco_approva_con_conferma_e_nega(self):
        """T-106c: le voci vengono da GET /approvals (campi di ApprovalItemDto);
        Approva passa dal modale e invia l'hash della risorsa mostrata; Nega
        chiama la rotta; dopo l'azione l'elenco si rilegge e il conteggio scende."""
        voci = [
            {
                "id": "ap-1",
                "kind": "approval",
                "resource_ref": "model:qwen",
                "resource_hash": "h-uno",
                "state": "pending",
                "requested_by": "self_initiative",
                "reason": "Passare il modello a stable",
                "created_at": "2026-09-29T08:00:00Z",
                "expires_at": "2099-01-01T00:00:00Z",
                "action_kind": "model.patch",
            },
            {
                "id": "ap-2",
                "kind": "cost",
                "resource_ref": "tool:shell.run",
                "resource_hash": "",
                "state": "pending",
                "requested_by": "mission:m1",
                "reason": "Costo stimato oltre soglia",
                "created_at": "2026-09-29T08:05:00Z",
                "expires_at": "2000-01-01T00:00:00Z",
                "action_kind": "tool_call.execute",
            },
        ]

        def rotte(metodo, percorso, corpo):
            if metodo == "GET" and percorso == "/approvals":
                return 200, [v for v in voci if v["state"] == "pending"]
            if metodo == "POST" and percorso == "/approvals/ap-1/approve":
                voci[0]["state"] = "approved"
                return 200, {"item": voci[0], "result": {}}
            if metodo == "POST" and percorso == "/approvals/ap-2/deny":
                voci[1]["state"] = "denied"
                return 200, {"item": voci[1]}
            return None

        mutanti = self._mocka_schede(rotte)
        self._apri_scheda_assistant("approvals")
        self.page.wait_for_selector("[data-appr='ap-1']", timeout=8000)
        self.assertEqual(self.page.locator("[data-appr]").count(), 2)
        testo = self.page.inner_text("[data-appr='ap-1']")
        for atteso in (
            "Passare il modello a stable",
            "self_initiative",
            "model:qwen",
            "model.patch",
        ):
            self.assertIn(atteso, testo)
        self.assertIn("scaduta", self.page.inner_text("[data-appr='ap-2']"))
        self.assertTrue(
            self.page.is_disabled("[data-appr='ap-2'] [data-as-az='approve']")
        )
        self.assertNotIn(
            "in arrivo", self.page.inner_text("[data-asst-scheda='approvals']")
        )
        self.assertEqual(
            self.page.inner_text("[data-asst-scheda='approvals'] .asst-conta"), "2"
        )
        self._cattura_scheda("approvazioni")
        self.page.click("[data-appr='ap-1'] [data-as-az='approve']")
        self.page.wait_for_selector("#asConfSi", timeout=4000)
        self.assertEqual(mutanti, [], "nulla parte prima della conferma")
        self.assertIn("Passare il modello a stable", self.page.inner_text("#sheet"))
        self.page.click("#asConfSi")
        self.page.wait_for_selector(
            "[data-appr='ap-1']", state="detached", timeout=4000
        )
        self.assertEqual(
            mutanti, [("POST", "/approvals/ap-1/approve", {"current_hash": "h-uno"})]
        )
        self.assertIn("Approvata", self.page.inner_text("#asEsito"))
        self.assertEqual(
            self.page.inner_text("[data-asst-scheda='approvals'] .asst-conta"), "1"
        )
        self.page.click("[data-appr='ap-2'] [data-as-az='deny']")
        self.page.wait_for_function(
            "document.getElementById('asstContenuto').innerText.includes('Nessuna approvazione in attesa')",
            timeout=4000,
        )
        self.assertEqual(mutanti[-1], ("POST", "/approvals/ap-2/deny", None))
        self.assertIn("Richiesta negata", self.page.inner_text("#asEsito"))
        self.assertEqual(
            self.page.locator("[data-asst-scheda='approvals'] .asst-conta").count(), 0
        )

    def test_B11k_permessi_modifica_con_riepilogo_e_decisione(self):
        """T-106c: ogni modifica ai permessi mostra la differenza nel modale e
        parte solo alla conferma con PATCH /permissions; l'esito legge
        `decision` (202 require_approval, 200 allow con snapshot_required)."""
        permessi = {
            "write_files": {"state": "off", "scope": [], "owner_command_only": False},
            "governor_manage": {
                "state": "on",
                "scope": ["*"],
                "owner_command_only": True,
            },
        }
        risposte = []

        def rotte(metodo, percorso, corpo):
            if metodo == "GET" and percorso == "/permissions":
                return 200, permessi
            if metodo == "PATCH" and percorso == "/permissions":
                return risposte.pop(0)
            return None

        mutanti = self._mocka_schede(rotte)
        self._apri_scheda_assistant("permissions")
        self.page.wait_for_selector("[data-perm='write_files']", timeout=8000)
        self.assertIn(
            "solo comando del proprietario",
            self.page.inner_text("[data-perm='governor_manage']"),
        )
        self._cattura_scheda("permessi")
        risposte.append(
            (
                202,
                {
                    "decision": {
                        **self._ALLOW,
                        "decision": "require_approval",
                        "reason": "Serve il tuo consenso",
                        "required_approval": "owner",
                    },
                    "approval_id": "ap-9",
                },
            )
        )
        self.page.click("[data-perm='write_files'] [data-as-az='perm-toggle']")
        self.page.wait_for_selector("#asDiff", timeout=4000)
        self.assertIn("spento", self.page.inner_text("#asDiff"))
        self.assertIn("attivo", self.page.inner_text("#asDiff"))
        self.assertEqual(mutanti, [])
        self.page.click("#asConfSi")
        self.page.wait_for_function(
            "document.getElementById('asEsito').innerText.includes('in attesa di approvazione')",
            timeout=4000,
        )
        self.assertEqual(
            mutanti[0],
            (
                "PATCH",
                "/permissions",
                {
                    "write_files": {
                        "state": "on",
                        "scope": [],
                        "owner_command_only": False,
                    }
                },
            ),
        )
        self.assertIn("decisione: require_approval", self.page.inner_text("#asEsito"))
        self.assertIn("ap-9", self.page.inner_text("#asEsito"))
        # modifica dello scope: form, poi riepilogo, poi conferma
        risposte.append(
            (
                200,
                {
                    "decision": {**self._ALLOW, "snapshot_required": True},
                    "result": permessi,
                },
            )
        )
        self.page.click("[data-perm='write_files'] [data-as-az='perm-modifica']")
        self.page.fill("#asPermScope", "C:\\lavoro\\ryzhuk\n  D:\\dati ")
        self.page.click("#asModSi")
        self.page.wait_for_selector("#asDiff", timeout=4000)
        self.assertIn("C:\\lavoro\\ryzhuk, D:\\dati", self.page.inner_text("#asDiff"))
        self.page.click("#asConfSi")
        self.page.wait_for_function(
            "document.getElementById('asEsito').innerText.includes('aggiornato')",
            timeout=4000,
        )
        self.assertEqual(
            mutanti[1],
            (
                "PATCH",
                "/permissions",
                {
                    "write_files": {
                        "state": "off",
                        "scope": ["C:\\lavoro\\ryzhuk", "D:\\dati"],
                        "owner_command_only": False,
                    }
                },
            ),
        )
        self.assertIn("Rollback disponibile", self.page.inner_text("#asEsito"))
        self.assertIn("decisione: allow", self.page.inner_text("#asEsito"))
        # nessuna differenza: il riepilogo non parte
        self.page.click("[data-perm='governor_manage'] [data-as-az='perm-modifica']")
        self.page.click("#asModSi")
        self.assertIn("Nessuna differenza", self.page.inner_text("#asModErr"))
        self.assertEqual(len(mutanti), 2)

    def test_B11l_snapshot_crea_e_ripristina_con_conferma(self):
        """T-106c: elenco da GET /snapshots, «Crea snapshot» = POST /snapshots,
        «Ripristina» chiede conferma dicendo cosa verra' ripristinato e chiama
        POST /rollback/{id}."""
        snap = [
            {
                "id": "snap-1",
                "created_at": "2026-09-28T10:00:00Z",
                "sha256": "a" * 64,
                "scope": "full",
                "automatic": False,
            },
            {
                "id": "snap-2",
                "created_at": "2026-09-29T07:00:00Z",
                "sha256": "b" * 64,
                "scope": "full",
                "automatic": True,
            },
        ]

        def rotte(metodo, percorso, corpo):
            if metodo == "GET" and percorso == "/snapshots":
                return 200, snap
            if metodo == "POST" and percorso == "/snapshots":
                snap.append(
                    {
                        "id": "snap-3",
                        "created_at": "2026-09-29T09:00:00Z",
                        "sha256": "c" * 64,
                        "scope": "full",
                        "automatic": False,
                    }
                )
                return 201, {"decision": self._ALLOW, "result": snap[-1]}
            if metodo == "POST" and percorso == "/rollback/snap-1":
                return 200, {
                    "decision": {
                        **self._ALLOW,
                        "snapshot_required": True,
                        "risk_class": "g3",
                    },
                    "result": {"restored": True, "id": "snap-1"},
                }
            return None

        mutanti = self._mocka_schede(rotte)
        self._apri_scheda_assistant("snapshots")
        self.page.wait_for_selector("[data-snap='snap-1']", timeout=8000)
        self.assertEqual(self.page.locator("[data-snap]").count(), 2)
        self.assertIn("automatico", self.page.inner_text("[data-snap='snap-2']"))
        self.assertNotIn(
            "in arrivo", self.page.inner_text("[data-asst-scheda='snapshots']")
        )
        self._cattura_scheda("snapshot")
        self.page.click("#asSnapCrea")
        self.page.wait_for_selector("[data-snap='snap-3']", timeout=4000)
        self.assertEqual(mutanti, [("POST", "/snapshots", None)])
        self.assertIn("Snapshot creato", self.page.inner_text("#asEsito"))
        self.page.click("[data-snap='snap-1'] [data-as-az='ripristina']")
        self.page.wait_for_selector("#asConfSi", timeout=4000)
        conferma = self.page.inner_text("#sheet")
        self.assertIn("modelli, strumenti e server MCP", conferma)
        self.assertEqual(len(mutanti), 1)
        self.assertTrue(
            self.page.evaluate(
                "document.getElementById('asConfSi').classList.contains('pericolosa')"
            )
        )
        self.page.click("#asConfSi")
        self.page.wait_for_function(
            "document.getElementById('asEsito').innerText.includes('ripristinato')",
            timeout=4000,
        )
        self.assertEqual(mutanti[-1], ("POST", "/rollback/snap-1", None))
        self.assertIn("rischio g3", self.page.inner_text("#asEsito"))
        self.assertIn("Rollback disponibile", self.page.inner_text("#asEsito"))

    def test_B11m_strumenti_abilita_esporta_importa_e_server_mcp(self):
        """T-106c: abilitare uno strumento critico chiede conferma, uno a basso
        rischio si disabilita subito; esporta scarica il JSON del server;
        importa legge il file scelto e chiede conferma; il server MCP si
        aggiunge (campo percorso per il comando), si aggiorna e si rimuove."""
        strumenti = [
            {
                "id": "shell.run",
                "name": "Shell",
                "provider": "local",
                "capability": "execute_commands",
                "risk": "critical",
                "state": "off",
                "confirmation_required": True,
                "created_at": "2026-09-01T00:00:00Z",
            },
            {
                "id": "fs.read",
                "name": "Lettura file",
                "provider": "local",
                "capability": "read_files",
                "risk": "low",
                "state": "on",
                "confirmation_required": False,
                "created_at": "2026-09-01T00:00:00Z",
            },
        ]
        server = [
            {
                "id": "fsmcp",
                "name": "File MCP",
                "transport": "stdio",
                "command": "C:\\bin\\mcp.exe",
                "arguments": ["--radice", "C:\\lavoro"],
                "enabled": True,
                "tool_count": 3,
                "last_refresh_at": "2026-09-29T06:00:00Z",
                "last_error": "timeout",
                "created_at": "2026-09-02T00:00:00Z",
            }
        ]

        def rotte(metodo, percorso, corpo):
            if metodo == "GET" and percorso == "/tools":
                return 200, strumenti
            if metodo == "GET" and percorso == "/tools/export":
                return 200, strumenti
            if metodo == "GET" and percorso == "/mcp/servers":
                return 200, server
            if metodo == "PATCH" and percorso.startswith("/tools/"):
                t = next(x for x in strumenti if x["id"] == percorso[len("/tools/") :])
                t["state"] = corpo["state"]
                return 200, {"decision": self._ALLOW, "result": t}
            if metodo == "POST" and percorso == "/tools/import":
                return 200, {"decision": self._ALLOW, "result": corpo}
            if metodo == "POST" and percorso == "/mcp/servers":
                server.append(
                    {
                        "id": corpo["id"],
                        "name": corpo["name"],
                        "transport": corpo["transport"],
                        "command": corpo.get("command"),
                        "arguments": corpo.get("arguments"),
                        "enabled": True,
                        "tool_count": 0,
                        "created_at": "2026-09-29T09:00:00Z",
                    }
                )
                return 200, {"decision": self._ALLOW, "result": server[-1]}
            if metodo == "POST" and percorso == "/mcp/servers/fsmcp/refresh":
                return 200, {"decision": self._ALLOW, "result": server[0]}
            if metodo == "DELETE" and percorso == "/mcp/servers/nuovo":
                server.pop()
                return 200, {"decision": self._ALLOW, "result": {"deleted": True}}
            return None

        mutanti = self._mocka_schede(rotte)
        self._apri_scheda_assistant("tools")
        self.page.wait_for_selector("[data-tool='shell.run']", timeout=8000)
        self.page.wait_for_selector("[data-mcp='fsmcp']", timeout=8000)
        self.assertNotIn(
            "in arrivo", self.page.inner_text("[data-asst-scheda='tools']")
        )
        self.assertIn(
            "rischio critico", self.page.inner_text("[data-tool='shell.run']")
        )
        self.assertIn("non consentito", self.page.inner_text("[data-tool='shell.run']"))
        self.assertIn("timeout", self.page.inner_text("[data-mcp='fsmcp']"))
        self._cattura_scheda("strumenti")
        self.page.click("[data-tool='shell.run'] [data-as-az='tool-toggle']")
        self.page.wait_for_selector("#asConfSi", timeout=4000)
        self.assertEqual(mutanti, [])
        self.page.click("#asConfSi")
        self.page.wait_for_function(
            "document.querySelector(\"[data-tool='shell.run']\").innerText.includes('● consentito')",
            timeout=4000,
        )
        self.assertEqual(mutanti[0], ("PATCH", "/tools/shell.run", {"state": "on"}))
        self.page.click("[data-tool='fs.read'] [data-as-az='tool-toggle']")
        self.page.wait_for_function(
            "document.querySelector(\"[data-tool='fs.read']\").innerText.includes('○ non consentito')",
            timeout=4000,
        )
        self.assertEqual(
            mutanti[1],
            ("PATCH", "/tools/fs.read", {"state": "off"}),
            "basso rischio: nessun modale",
        )
        # esporta
        with self.page.expect_download() as scarico:
            self.page.click("#asToolEsporta")
        percorso_file = scarico.value.path()
        self.assertEqual(scarico.value.suggested_filename, "ryzhuk-strumenti.json")
        self.assertEqual(
            json.loads(Path(percorso_file).read_text(encoding="utf-8")), strumenti
        )
        # importa
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "strumenti.json"
            f.write_text(json.dumps(strumenti), encoding="utf-8")
            self.page.set_input_files("#asToolFile", str(f))
            self.page.wait_for_selector("#asConfSi", timeout=4000)
            self.assertIn("sostituito", self.page.inner_text("#sheet"))
            self.page.click("#asConfSi")
            self.page.wait_for_function(
                "document.getElementById('asEsito').innerText.includes('Importati 2')",
                timeout=4000,
            )
            self.assertEqual(mutanti[-1], ("POST", "/tools/import", strumenti))
            f.write_text('{"non": "un elenco"}', encoding="utf-8")
            self.page.set_input_files("#asToolFile", str(f))
            self.page.wait_for_function(
                "document.getElementById('asEsito').innerText.includes('File non valido')",
                timeout=4000,
            )
        # server MCP
        self.page.click("[data-mcp='fsmcp'] [data-as-az='mcp-refresh']")
        self.page.wait_for_function(
            "document.getElementById('asEsito').innerText.includes('aggiornati')",
            timeout=4000,
        )
        self.assertEqual(mutanti[-1], ("POST", "/mcp/servers/fsmcp/refresh", None))
        self.page.click("#asMcpNuovo")
        self.page.wait_for_selector("#asMcpId", timeout=4000)
        self.assertEqual(
            self.page.locator(
                "#sheet .campo-percorso[data-kind='file'] [data-sfoglia]"
            ).count(),
            1,
        )
        self.page.click("#asModSi")
        self.assertIn("identificativo", self.page.inner_text("#asModErr"))
        self.page.fill("#asMcpId", "nuovo")
        self.page.fill("#asMcpNome", "Nuovo server")
        self.page.fill("#asMcpCmd", "C:\\bin\\nuovo.exe")
        self.page.fill("#asMcpArgs", "--a\n--b")
        self.page.click("#asModSi")
        self.page.wait_for_selector("[data-mcp='nuovo']", timeout=4000)
        self.assertEqual(
            mutanti[-1],
            (
                "POST",
                "/mcp/servers",
                {
                    "id": "nuovo",
                    "name": "Nuovo server",
                    "transport": "stdio",
                    "command": "C:\\bin\\nuovo.exe",
                    "arguments": ["--a", "--b"],
                },
            ),
        )
        self.page.click("[data-mcp='nuovo'] [data-as-az='mcp-rimuovi']")
        self.page.wait_for_selector("#asConfSi", timeout=4000)
        self.assertTrue(
            self.page.evaluate(
                "document.getElementById('asConfSi').classList.contains('pericolosa')"
            )
        )
        self.page.click("#asConfSi")
        self.page.wait_for_selector(
            "[data-mcp='nuovo']", state="detached", timeout=4000
        )
        self.assertEqual(mutanti[-1], ("DELETE", "/mcp/servers/nuovo", None))

    def test_B11n_registro_modelli_affianca_l_instradamento(self):
        """T-106c: la scheda Modelli resta con l'instradamento e affianca il
        Registro: elenco, prova, modifica (PATCH dei soli campi cambiati, con
        promozione a stable in attesa di approvazione), scopri e rimuovi."""
        modelli = [
            {
                "id": "qwen3.5:9b",
                "provider": "ollama",
                "role": "planner",
                "status": "candidate",
                "is_primary_for_role": True,
                "is_fallback_for_role": False,
                "base_url": "http://127.0.0.1:11434",
                "temperature": 0.7,
                "max_tokens": 4096,
                "context_window": 32768,
                "has_key": False,
                "created_at": "2026-09-01T00:00:00Z",
                "updated_at": "2026-09-20T00:00:00Z",
            }
        ]

        def rotte(metodo, percorso, corpo):
            if metodo == "GET" and percorso == "/models":
                return 200, modelli
            if metodo == "POST" and percorso == "/models/qwen3.5:9b/test":
                modelli[0]["last_test"] = {
                    "success": True,
                    "latency_ms": 321,
                    "response_excerpt": "ciao",
                    "tested_at": "2026-09-29T09:00:00Z",
                }
                return 200, {"decision": self._ALLOW, "result": modelli[0]["last_test"]}
            if metodo == "PATCH" and percorso == "/models/qwen3.5:9b":
                if corpo.get("status") == "stable":
                    return 202, {
                        "decision": {
                            **self._ALLOW,
                            "decision": "require_approval",
                            "reason": "Promozione a stable: serve il proprietario",
                        },
                        "approval_id": "ap-p",
                    }
                modelli[0].update({k: v for k, v in corpo.items() if k != "api_key"})
                return 200, {"decision": self._ALLOW, "result": modelli[0]}
            if metodo == "POST" and percorso == "/models/discover":
                return 200, {
                    "decision": self._ALLOW,
                    "result": {
                        "success": True,
                        "models": [{"id": "llama3:8b", "description": "8B"}],
                    },
                }
            if metodo == "POST" and percorso == "/models":
                modelli.append(
                    {
                        "id": corpo["id"],
                        "provider": corpo["provider"],
                        "role": corpo["role"],
                        "status": "experimental",
                        "base_url": "http://127.0.0.1:11434",
                        "has_key": False,
                        "created_at": "2026-09-29T09:00:00Z",
                        "updated_at": "2026-09-29T09:00:00Z",
                    }
                )
                return 200, {"decision": self._ALLOW, "result": modelli[-1]}
            if metodo == "DELETE" and percorso == "/models/llama3:8b":
                modelli.pop()
                return 200, {"decision": self._ALLOW, "result": {"deleted": True}}
            return None

        mutanti = self._mocka_schede(rotte)
        self._apri_scheda_assistant("models")
        self.page.wait_for_selector("#rtrBtn", timeout=8000)
        self.assertNotIn(
            "in arrivo", self.page.inner_text("[data-asst-scheda='models']")
        )
        self.page.click("#asModVistaReg")
        self.page.wait_for_selector("[data-model='qwen3.5:9b']", timeout=4000)
        self.assertIn("primario", self.page.inner_text("[data-model='qwen3.5:9b']"))
        self.assertIn("Mai provato", self.page.inner_text("[data-model='qwen3.5:9b']"))
        self._cattura_scheda("modelli")
        self.page.click("[data-model='qwen3.5:9b'] [data-as-az='mod-prova']")
        self.page.wait_for_function(
            "document.querySelector(\"[data-model='qwen3.5:9b']\").innerText.includes('321 ms')",
            timeout=4000,
        )
        self.assertEqual(mutanti[0], ("POST", "/models/qwen3.5:9b/test", None))
        self.assertIn("riuscita", self.page.inner_text("#asEsito"))
        # modifica: solo i campi cambiati
        self.page.click("[data-model='qwen3.5:9b'] [data-as-az='mod-modifica']")
        self.page.click("#asModSi")
        self.assertIn("Nessuna modifica", self.page.inner_text("#asModErr"))
        self.page.fill("#asModTemp", "0,2")
        self.page.click("#asModSi")
        self.page.wait_for_function(
            "document.querySelector(\"[data-model='qwen3.5:9b']\").innerText.includes('0.2')",
            timeout=4000,
        )
        self.assertEqual(
            mutanti[1], ("PATCH", "/models/qwen3.5:9b", {"temperature": 0.2})
        )
        self.page.click("[data-model='qwen3.5:9b'] [data-as-az='mod-modifica']")
        self.page.select_option("#asModStato", "stable")
        self.page.click("#asModSi")
        self.page.wait_for_function(
            "document.getElementById('asEsito').innerText.includes('in attesa di approvazione')",
            timeout=4000,
        )
        self.assertEqual(
            mutanti[2], ("PATCH", "/models/qwen3.5:9b", {"status": "stable"})
        )
        # scopri e registra
        self.page.click("#asModScopri")
        self.page.click("#asModSi")
        self.page.wait_for_selector("#asScoperti", timeout=4000)
        self.assertEqual(
            mutanti[3], ("POST", "/models/discover", {"provider": "ollama"})
        )
        self.page.click("#asScoperti [data-as-az='mod-registra']")
        self.page.select_option("#asRgRuolo", "coder")
        self.page.click("#asModSi")
        self.page.wait_for_selector("[data-model='llama3:8b']", timeout=4000)
        self.assertEqual(
            mutanti[4],
            (
                "POST",
                "/models",
                {"id": "llama3:8b", "provider": "ollama", "role": "coder"},
            ),
        )
        self.page.click("[data-model='llama3:8b'] [data-as-az='mod-rimuovi']")
        self.page.wait_for_selector("#asConfSi", timeout=4000)
        self.assertTrue(
            self.page.evaluate(
                "document.getElementById('asConfSi').classList.contains('pericolosa')"
            )
        )
        self.page.click("#asConfSi")
        self.page.wait_for_selector(
            "[data-model='llama3:8b']", state="detached", timeout=4000
        )
        self.assertEqual(mutanti[5], ("DELETE", "/models/llama3:8b", None))
        # torna all'instradamento: la sezione T-018a resta
        self.page.click("#asModVistaRoute")
        self.page.wait_for_selector("#rtrBtn", timeout=4000)

    def test_B11o_schede_t106c_stati_vuoto_offline_senza_permesso_ed_errore(self):
        """T-106c, D11: elenco vuoto, Assistant offline (503), non autorizzato
        (403) ed errore del servizio (500) hanno ciascuno il proprio stato,
        con una frase su cosa fare."""

        def rotte(metodo, percorso, corpo):
            if percorso == "/approvals":
                return 503, {"state": "assistant_offline"}
            if percorso == "/permissions":
                return 403, {"error": "forbidden", "message": "Solo il proprietario"}
            if percorso == "/snapshots":
                return 500, {"error": "boom", "message": "database bloccato"}
            if percorso == "/tools" or percorso == "/mcp/servers":
                return 200, []
            if percorso == "/models":
                return 503, {"state": "assistant_not_configured"}
            return None

        self._mocka_schede(rotte)
        self._apri_scheda_assistant("approvals")
        self.page.wait_for_function(
            "document.getElementById('asstContenuto').innerText.includes('Assistant offline')",
            timeout=8000,
        )
        self.assertIn("Avvialo", self.page.inner_text("#asstContenuto"))
        self.page.click("[data-asst-scheda='permissions']")
        self.page.wait_for_function(
            "document.getElementById('asstContenuto').innerText.includes('Non autorizzato')",
            timeout=4000,
        )
        self.assertIn("Solo il proprietario", self.page.inner_text("#asstContenuto"))
        self.page.click("[data-asst-scheda='snapshots']")
        self.page.wait_for_function(
            "document.getElementById('asstContenuto').innerText.includes('database bloccato')",
            timeout=4000,
        )
        self.assertEqual(self.page.locator("#asSnapCrea").count(), 1)
        self.assertTrue(
            self.page.is_disabled("#asSnapCrea"), "senza elenco non si crea nulla"
        )
        self.page.click("[data-asst-scheda='tools']")
        self.page.wait_for_function(
            "document.getElementById('asstContenuto').innerText.includes('Nessuno strumento registrato')",
            timeout=4000,
        )
        self.assertIn("Nessun server MCP", self.page.inner_text("#asstContenuto"))
        self.page.click("[data-asst-scheda='models']")
        self.page.click("#asModVistaReg")
        self.page.wait_for_function(
            "document.getElementById('asstContenuto').innerText.includes('non è configurato')",
            timeout=4000,
        )

    def test_B12_lo_stato_paused_si_vede_nella_overview(self):
        self._apri()
        testo = self.page.evaluate("""() => {
              assistantOverview = { state: 'paused', autonomy_mode: 'supervised' };
              const el = document.createElement('div');
              assistantRenderOverview(el);
              return el.innerText;
            }""")
        self.assertIn("paused", testo)
        self.assertIn("In pausa", testo)

    def test_B13_il_pannello_legge_decision_decision_dalla_risposta(self):
        """Revisione del Director: il pannello non deve leggere solo lo status
        HTTP, deve interpretare `decision.decision` di ogni risposta reale
        dell'Assistant (RFC-008: rz.data.control_plane_decision)."""
        self._apri()
        casi = [
            (
                200,
                {"decision": {"decision": "allow", "reason": "ok"}, "result": {}},
                "saved",
            ),
            (
                202,
                {
                    "decision": {
                        "decision": "require_approval",
                        "reason": "richiede conferma",
                    }
                },
                "pending",
            ),
            (
                200,
                {"decision": {"decision": "deny", "reason": "vietato ora"}},
                "errore",
            ),
            (400, {"error": "invalid_path"}, "errore"),
            (401, {"error": "unauthorized", "message": "token non valido"}, "errore"),
            (409, {"error": "conflict", "message": "stato incompatibile"}, "errore"),
            (503, {"state": "assistant_offline"}, "errore"),
            (503, {"state": "assistant_not_configured"}, "errore"),
        ]
        for status, corpo, atteso in casi:
            esito = self.page.evaluate(
                "([s, d]) => assistantInterpretaEsito(s, d)", [status, corpo]
            )
            self.assertEqual(
                esito["tipo"],
                atteso,
                f"status={status} corpo={corpo}: atteso tipo={atteso}, ottenuto {esito}",
            )
            self.assertTrue(esito["testo"], "ogni esito deve avere un testo leggibile")
        # Il motivo di un rifiuto o di un'attesa deve arrivare fino al testo
        # mostrato, non solo la categoria.
        deny = self.page.evaluate(
            "assistantInterpretaEsito(200, {decision: {decision: 'deny', reason: 'vietato ora'}})"
        )
        self.assertIn("vietato ora", deny["testo"])
        pending = self.page.evaluate(
            "assistantInterpretaEsito(202, {decision: {decision: 'require_approval', reason: 'richiede conferma'}})"
        )
        self.assertIn("richiede conferma", pending["testo"])

    # -- Neural Core (T-015/AS-3) ---------------------------------------

    _ASSISTANT_ENV_KEYS = (
        "RYZHUK_ASSISTANT_DATA",
        "RYZHUK_ASSISTANT_PORT",
        "LOCALAPPDATA",
    )

    def _configura_assistente_finto(self):
        """Avvia `_FakeAssistantService` (gia' scritto per T-014/AS-2, stesso
        grafo di prova di `test_assistant_proxy_routes.py`) e punta il proxy
        di Ryzhuk OS su di lui solo per la durata del test in corso."""
        backup = {k: os.environ.get(k) for k in self._ASSISTANT_ENV_KEYS}

        def ripristina():
            for k, v in backup.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

        self.addCleanup(ripristina)
        os.environ.pop("LOCALAPPDATA", None)
        data_dir = Path(tempfile.mkdtemp())
        # DPAPI su Windows, testo in chiaro altrove: lo stesso formato che
        # `owner_token()` si aspetta davvero (assistant_proxy.py prova sempre
        # CryptUnprotectData su win32, quindi un fixture in chiaro fallirebbe
        # con AssistantNotConfigured e il pannello resterebbe su "non
        # configurato" invece di mostrare i nodi finti).
        token_path = data_dir / "owner.token"
        if sys.platform == "win32":
            token_path.write_bytes(assistant_proxy._encrypt_dpapi("segreto-di-prova"))
        else:
            token_path.write_text("segreto-di-prova", encoding="utf-8")
        os.environ["RYZHUK_ASSISTANT_DATA"] = str(data_dir)

        _FakeAssistantService.received = []
        _FakeAssistantService.missions = {}
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), _FakeAssistantService)
        httpd.daemon_threads = True
        port = httpd.server_address[1]
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        # addCleanup e' LIFO: server_close() va registrato PRIMA cosi'
        # shutdown() (registrato dopo) gira per primo, altrimenti select()
        # nel thread serve_forever() puo' operare su un socket gia' chiuso
        # (OSError WinError 10038 su Windows).
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        os.environ["RYZHUK_ASSISTANT_PORT"] = str(port)

    def test_B14_neural_core_monta_e_mostra_offline_di_default(self):
        """Come B10 per Overview: senza `RYZHUK_ASSISTANT_DATA` in questo
        processo, il tab Neural Core deve degradare (D7), mai restare a
        caricare all'infinito o mostrare un errore bloccante."""
        self._apri()
        self.page.evaluate("vai('assistente', 'pannello')")
        self.page.click('[data-asst-scheda="neuralcore"]')
        self.page.wait_for_selector("text=non e' ancora configurato", timeout=8000)
        testo = self.page.inner_text("#asstContenuto")
        self.assertIn("non e' ancora configurato", testo)
        self.assertNotIn("undefined", testo)

    def test_B15_neural_core_mostra_i_nodi_con_un_assistente_finto(self):
        """Con l'Assistant (finto) raggiungibile, il grafo unificato deve
        mostrare sia i nodi del lato Assistant sia quelli `os:`-prefissati
        del lato Ryzhuk OS (D9/D10), e i filtri devono restringere la vista."""
        self._configura_assistente_finto()
        self._apri()
        self.page.evaluate("vai('assistente', 'pannello')")
        self.page.click('[data-asst-scheda="neuralcore"]')
        self.page.wait_for_selector("#ncVista", timeout=8000)
        self.page.click("#ncVista")
        self.page.wait_for_selector("#neuralListaBox button", timeout=8000)
        testo_lista = self.page.inner_text("#neuralListaBox")
        self.assertIn("Ryzhuk Assistant", testo_lista)
        self.assertIn("Ryzhuk OS", testo_lista)
        # Filtro per owner: solo il nodo lato Ryzhuk OS deve restare.
        self.page.select_option("#ncFiltroOwner", "ryzhuk_os")
        self.page.wait_for_function(
            "document.querySelectorAll('#neuralListaBox button').length === 1",
            timeout=4000,
        )
        self.assertIn("Ryzhuk OS", self.page.inner_text("#neuralListaBox"))
        self.assertNotIn("Ryzhuk Assistant", self.page.inner_text("#neuralListaBox"))
        # Dettaglio: il click apre il pannello laterale con tipo/owner/stato.
        self.page.click("#neuralListaBox button[data-nc-nodo='os:ryzhuk_os']")
        self.page.wait_for_function(
            "document.getElementById('neuralDettaglio').innerText.includes('Ryzhuk OS')",
            timeout=4000,
        )
        dettaglio = self.page.inner_text("#neuralDettaglio")
        self.assertIn("ryzhuk_os", dettaglio)

    # -- Models -> Router e Developer -> Anteprima contesto (T-018a3) ----

    def _imposta_risposta_finta(self, attributo: str, status: int, payload: dict):
        """Sovrascrive `_FakeAssistantService.<attributo>` per la durata del
        test in corso e la ripristina al valore di default dopo (attributi di
        classe: senza ripristino un test contaminerebbe i successivi)."""
        originale = getattr(_FakeAssistantService, attributo)
        setattr(_FakeAssistantService, attributo, (status, payload))
        self.addCleanup(lambda: setattr(_FakeAssistantService, attributo, originale))

    def test_B16_router_mostra_decisione_e_fonte(self):
        """Models -> Router: la richiesta con ruolo/rischio/classificazione
        scelti mostra modello, fallback, fonte (Ryzhuk OS qui) e motivo -
        mai un risultato inventato lato client (RFC-009 SS3.4)."""
        self._configura_assistente_finto()
        self._apri()
        self.page.evaluate("vai('assistente', 'pannello')")
        self.page.click('[data-asst-scheda="models"]')
        self.page.wait_for_selector("#rtrBtn", timeout=8000)
        # Selezione e clic in un solo evaluate: un pannello 'propria' si
        # ri-monta per intero a ogni broadcast SSE rilevante (aggiornaGuscio),
        # quindi due comandi Playwright separati (select_option poi click) su
        # un elemento gia' preso possono incrociare un ri-montaggio in mezzo e
        # fallire per "detached from DOM" - qui non si tiene nessun handle tra
        # i due passi.
        self.page.evaluate(
            "document.getElementById('rtrRuolo').value = 'coder';"
            " document.getElementById('rtrBtn').click();"
        )
        self.page.wait_for_selector("text=local-coder-7b", timeout=8000)
        testo = self.page.inner_text("#asstContenuto")
        self.assertIn("local-coder-7b", testo)
        self.assertIn("local-coder-3b", testo)
        self.assertIn("Ryzhuk OS", testo)
        self.assertIn("primario del ruolo coder", testo)
        self.assertNotIn("undefined", testo)
        # L'overview (tab di default al montaggio) fa la sua GET /status in
        # parallelo: non si puo' assumere che l'ultima richiesta registrata sia
        # la nostra, va cercata per percorso.
        richieste = [
            r
            for r in _FakeAssistantService.received
            if r["path"] == "/v1/assistant/models/route"
        ]
        self.assertTrue(richieste, "nessuna richiesta registrata su /models/route")
        self.assertEqual(json.loads(richieste[-1]["body"])["role"], "coder")

    def test_B17_router_409_mostra_il_motivo_non_un_risultato_finto(self):
        """Nessun modello idoneo (ne' da Ryzhuk OS ne' nel registro locale):
        409, e il pannello deve mostrare il motivo del server, mai una scelta
        inventata (stessa regola permanente delle altre schede)."""
        self._configura_assistente_finto()
        self._imposta_risposta_finta(
            "route_response",
            409,
            {
                "error": "no_eligible_model",
                "message": "nessun modello idoneo per governor_advisor",
            },
        )
        self._apri()
        self.page.evaluate("vai('assistente', 'pannello')")
        self.page.click('[data-asst-scheda="models"]')
        self.page.wait_for_selector("#rtrBtn", timeout=8000)
        self.page.evaluate(
            "document.getElementById('rtrRuolo').value = 'governor_advisor';"
            " document.getElementById('rtrBtn').click();"
        )
        self.page.wait_for_selector(
            "text=nessun modello idoneo per governor_advisor", timeout=8000
        )
        testo = self.page.inner_text("#asstContenuto")
        self.assertNotIn("undefined", testo)
        self.assertNotIn("local-coder-7b", testo)

    def test_B18_anteprima_contesto_mostra_i_campi_e_gli_esclusi(self):
        """Developer -> Anteprima contesto: relevant_files/relevant_memories/
        tool_set/constraints/excluded_context (con motivo) e la barra
        used_estimate/max, tutti letti dal `run` reale (context_builder.py),
        mai inventati."""
        self._configura_assistente_finto()
        self._apri()
        self.page.evaluate("vai('assistente', 'pannello')")
        self.page.click('[data-asst-scheda="developer"]')
        self.page.wait_for_selector("#ctxBtn", timeout=8000)
        self.page.evaluate(
            "document.getElementById('ctxDomanda').value = 'come funziona il router?';"
            " document.getElementById('ctxBtn').click();"
        )
        self.page.wait_for_selector("text=ryzhuk_os/server.py", timeout=8000)
        testo = self.page.inner_text("#asstContenuto")
        self.assertIn("ryzhuk_os/server.py:12", testo)
        self.assertIn("fs.read", testo)
        self.assertIn("niente segreti nel contesto", testo)
        self.assertIn("tool: extra", testo)
        self.assertIn("budget token esaurito", testo)
        self.assertIn("1234", testo)
        self.assertIn("4000", testo)
        self.assertNotIn("undefined", testo)
        richieste = [
            r
            for r in _FakeAssistantService.received
            if r["path"] == "/v1/assistant/context/build"
        ]
        self.assertTrue(richieste, "nessuna richiesta registrata su /context/build")
        self.assertEqual(
            json.loads(richieste[-1]["body"])["query"], "come funziona il router?"
        )

    def test_B19_anteprima_contesto_503_mostra_lo_stato_dedicato(self):
        """Ryzhuk OS irraggiungibile lato Adapter (423/offline): 503 esplicito
        - il pannello deve mostrare lo stato dedicato, non un contesto vuoto
        scambiato per un risultato vero."""
        self._configura_assistente_finto()
        self._imposta_risposta_finta(
            "context_response",
            503,
            {
                "error": "ryzhuk_os_unreachable",
                "message": "Ryzhuk OS non risponde: nessun contesto costruito",
            },
        )
        self._apri()
        self.page.evaluate("vai('assistente', 'pannello')")
        self.page.click('[data-asst-scheda="developer"]')
        self.page.wait_for_selector("#ctxBtn", timeout=8000)
        self.page.evaluate(
            "document.getElementById('ctxDomanda').value = 'prova';"
            " document.getElementById('ctxBtn').click();"
        )
        self.page.wait_for_selector("text=nessun contesto costruito", timeout=8000)
        testo = self.page.inner_text("#asstContenuto")
        self.assertNotIn("undefined", testo)

    # -- Memory (T-018b3b, RFC-009 SS3.1-3.2, ADR-095 punto 2) --------------
    # Rotte DIRETTE di Ryzhuk OS (mai l'Adapter): i dati di prova sono creati
    # con quelle stesse rotte reali (self.call), niente mock del server.

    def _crea_ricordo(self, testo, **campi):
        corpo = {"text": testo}
        corpo.update(campi)
        status, data = self.call("POST", "/api/memory/project/t018b3b", corpo)
        self.assertEqual(status, 200, data)
        return data["memory"]

    def _apri_memory(self):
        self._apri()
        self.page.evaluate("vai('assistente', 'pannello')")
        self.page.click('[data-asst-scheda="memory"]')
        self.page.wait_for_selector("#memQuery", timeout=8000)
        # T-106b: la vista predefinita e' il grafo; queste prove leggono testi
        # e campi, quindi passano all'Elenco (il grafo ha le sue prove).
        self.page.wait_for_function(
            "assistantMemRicercaStato !== 'loading'", timeout=8000
        )
        self.page.click("#memVistaElenco")

    def test_B20_memory_ricerca_mostra_i_risultati(self):
        parola = f"paroladiprova{uuid_module.uuid4().hex[:8]}"
        self._crea_ricordo(f"ricordo di prova con {parola} dentro", title="Prova B20")
        self._apri_memory()
        self.page.fill("#memQuery", parola)
        self.page.click("#memCercaBtn")
        self.page.wait_for_selector(f"text={parola}", timeout=8000)
        testo = self.page.inner_text("#asstContenuto")
        self.assertIn("Prova B20", testo)
        self.assertIn("hierarchical_memory", testo)
        self.assertNotIn("undefined", testo)

    def test_B21_memory_revisione_superata_non_sovrascrive(self):
        """Concorrenza ottimistica: il ricordo cambia sul server dopo che il
        pannello lo ha aperto; il salvataggio dal pannello viene rifiutato
        (409), il messaggio lo dice e il valore sul server resta quello nuovo."""
        parola = f"conflitto{uuid_module.uuid4().hex[:8]}"
        ricordo = self._crea_ricordo(f"testo di prova {parola}", title="Prova B21")
        self._apri_memory()
        self.page.fill("#memQuery", parola)
        self.page.click("#memCercaBtn")
        self.page.wait_for_selector("[data-mem-apri]", timeout=8000)
        self.page.click("[data-mem-apri]")
        self.page.click("#memDModificaBtn")
        self.page.wait_for_selector("#memDSalva:not([disabled])", timeout=8000)
        status, _ = self.call(
            "PATCH",
            f"/api/memory/project/t018b3b/{ricordo['id']}",
            {"revision": ricordo["revision"], "title": "Cambiato altrove"},
        )
        self.assertEqual(status, 200)
        self.page.fill("#memDTitolo", "Cambiato dal pannello")
        self.page.click("#memDSalva")
        self.page.wait_for_selector("#memConfermaSalva", timeout=8000)
        self.page.click("#memConfermaSalva")
        self.page.wait_for_selector("text=Modificato nel frattempo", timeout=8000)
        self.assertEqual(self.page.input_value("#memDTitolo"), "Cambiato dal pannello")
        status, data = self.call("GET", f"/api/memory/search?q={parola}")
        self.assertEqual(status, 200)
        titoli = [r["title"] for r in data["results"] if r["id"] == ricordo["id"]]
        self.assertEqual(titoli, ["Cambiato altrove"])

    def test_B22_memory_locked_non_si_modifica(self):
        parola = f"bloccato{uuid_module.uuid4().hex[:8]}"
        ricordo = self._crea_ricordo(f"testo da bloccare {parola}", title="Prova B22")
        status, _ = self.call(
            "PATCH",
            f"/api/memory/project/t018b3b/{ricordo['id']}",
            {"revision": ricordo["revision"], "status": "locked"},
        )
        self.assertEqual(status, 200)
        self._apri_memory()
        self.page.fill("#memQuery", parola)
        # Il filtro di stato di default (active) non troverebbe un ricordo
        # locked: qui serve esplicitamente quello stato.
        self.page.select_option("#memStato", "locked")
        self.page.click("#memCercaBtn")
        self.page.wait_for_selector("[data-mem-apri]", timeout=8000)
        self.page.click("[data-mem-apri]")
        self.page.click("#memDModificaBtn")
        self.page.wait_for_selector("#memDSalva", timeout=8000)
        self.assertTrue(self.page.is_disabled("#memDSalva"))
        self.assertTrue(self.page.is_disabled("#memDTesto"))
        self.assertTrue(self.page.is_disabled("#memDBloccoBtn"))
        testo = self.page.inner_text("#asstContenuto")
        self.assertIn("locked", testo)
        self.assertNotIn("undefined", testo)

    def test_B23_memory_coda_voce_sensitive_mascherata_e_approvazione_reale(self):
        marker = f"marcatoreB23{uuid_module.uuid4().hex[:8]}"
        parola = f"segreto{uuid_module.uuid4().hex[:8]}"
        status, data = self.call(
            "POST",
            "/api/memory/curate",
            {
                "candidates": [
                    {
                        "level": "project",
                        "scopeId": "t018b3b",
                        "text": f"la password del servizio {parola} e' segretissima",
                        "title": f"Prova {marker}",
                    }
                ]
            },
        )
        self.assertEqual(status, 200, data)
        self.assertEqual(len(data["queued"]), 1)
        voce = data["queued"][0]
        self.assertEqual(voce["status"], "sensitive")
        # mascherato dal server
        self.assertNotIn(parola, voce["candidate"]["text"])
        self._apri_memory()
        # T-106b: la coda del Curator sta in fondo alla stessa scheda (non piu'
        # in una sotto-scheda)
        self.page.wait_for_selector("#memCodaStato", timeout=8000)
        self.page.select_option("#memCodaStato", "sensitive")
        self.page.wait_for_function(
            f"document.getElementById('memCodaLista').innerText.includes({
                marker!r})", timeout=8000
        )
        testo_coda = self.page.inner_text("#memCodaLista")
        self.assertIn("sensitive", testo_coda)
        # il testo in chiaro non deve mai comparire
        self.assertNotIn(parola, testo_coda)
        self.assertIn("segreto rilevato", testo_coda)
        self.page.click(f'[data-mem-decidi="{voce["id"]}"][data-mem-azione="approve"]')
        self.page.wait_for_selector("#memConfermaDecisione", timeout=8000)
        self.page.click("#memConfermaDecisione")
        # La voce resta in vista (la coda non si ricarica da sola dopo una
        # decisione) ma passa ad "approved" e non e' piu' decidibile.
        self.page.wait_for_selector(
            f'[data-mem-decidi="{voce["id"]}"][data-mem-azione="approve"]',
            state="detached",
            timeout=8000,
        )
        # L'id esatto dell'attore proprietario dipende da come questo processo
        # ha inizializzato lo Store (puo' differire quando i test girano
        # insieme ad altri moduli che importano ryzhuk_os.server per primi):
        # qui conta solo che la decisione sia stata registrata, non chi sia.
        self.assertRegex(
            self.page.inner_text("#memCodaLista"), r"Deciso da \S+ \(approve\)"
        )
        # Effetto reale: l'approvazione ha scritto un ricordo vero e cercabile,
        # con il testo in chiaro (mai piu' mascherato fuori dalla coda).
        cerca_status, cerca_data = self.call(
            "GET", f"/api/memory/search?q={parola}&levels=project&status=active"
        )
        self.assertEqual(cerca_status, 200)
        self.assertTrue(
            any(parola in (r.get("text") or "") for r in cerca_data["results"]),
            "il ricordo approvato non e' stato trovato in chiaro nella ricerca",
        )

    # -- Bundle di divisione (T-BUNDLE-UI-OS, RFC-010 SS4.2) -----------------
    # Rotte /preview e /export reali (mai un mock): il file golden va scritto
    # dentro il repository vero (ROOT non e' scambiato in questa classe), ma
    # sotto data/ (ignorato da git) e ripulito da ciascuna prova con
    # addCleanup - come l'export che ne risulta.

    def _apri_bundle(self):
        self._apri()
        self.page.evaluate("vai('controllo', 'bundle')")
        self.page.wait_for_selector("#bnDivision", timeout=8000)

    def _golden_file_reale(self, nome: str) -> str:
        path = self.server_module.division_bundle.ROOT / "data" / nome
        path.parent.mkdir(parents=True, exist_ok=True)
        row = {
            "id": "g1",
            "role": "pm",
            "input": "Vorrei un sito e-commerce",
            "checks": [["e-commerce", "negozio online"]],
        }
        path.write_text(json.dumps(row), encoding="utf-8")
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        return str(path)

    def _compila_form_bundle(
        self, division: str, golden_path: str, *, mean_score: float = 0.9
    ):
        self.page.fill("#bnDivision", division)
        self.page.select_option("#bnOrigin", "web")
        self.page.fill("#bnVersion", "1.0.0")
        self.page.fill("#bnGolden", golden_path)
        self.page.fill("#bnIntake", "Chiedi tipo di sito e scadenza.")
        self.page.fill(
            "#bnModels",
            json.dumps(
                {
                    "pm": {"simple": "a/b", "medium": "a/b", "complex": "a/b"},
                    "generator": {"simple": "a/b", "medium": "a/b", "complex": "a/b"},
                    "critic": {"simple": "a/b", "medium": "a/b", "complex": "a/b"},
                }
            ),
        )
        self.page.fill(
            "#bnEvaluation",
            json.dumps(
                {
                    "mean_score": mean_score,
                    "case_count": 1,
                    "model": "a/b",
                    "evaluated_at": "2026-01-01T00:00:00Z",
                }
            ),
        )
        self.page.fill(
            "#bnCosts",
            json.dumps(
                [
                    {
                        "driver": "development",
                        "median": 1.0,
                        "p90": 2.0,
                        "period": "2026-09",
                        "samples": 10,
                    }
                ]
            ),
        )

    def _out_path_bundle(self, division: str):
        return (
            self.server_module.division_bundle.ROOT
            / "data"
            / "division_bundle_exports"
            / f"{division}@1.0.0.json"
        )

    def test_B24_bundle_anteprima_mostra_hash_e_i_controlli_del_gate(self):
        division = f"browser-bundle-{uuid_module.uuid4().hex[:8]}"
        golden = self._golden_file_reale(f"tmp_golden_{division}.jsonl")
        self.addCleanup(lambda: self._out_path_bundle(division).unlink(missing_ok=True))
        self._apri_bundle()
        self._compila_form_bundle(division, golden)
        self.page.click("#bnPreview")
        self.page.wait_for_selector("text=hash:", timeout=8000)
        testo = self.page.inner_text("#bnOut")
        self.assertIn("hash:", testo)
        self.assertIn("schema", testo)
        self.assertIn("golden", testo)
        self.assertIn("costs", testo)
        self.assertIn("secrets", testo)
        self.assertIn("in attesa", testo)  # approvazione, non ancora concessa
        self.assertFalse(self.page.is_disabled("#bnApprove"))
        self.assertNotIn("undefined", testo)
        # Nessun file scritto ne' registrato dalla sola anteprima.
        self.assertFalse(self._out_path_bundle(division).exists())

    def test_B25_bundle_approva_ed_esporta_produce_il_file(self):
        division = f"browser-bundle-{uuid_module.uuid4().hex[:8]}"
        golden = self._golden_file_reale(f"tmp_golden_{division}.jsonl")
        out_path = self._out_path_bundle(division)
        self.addCleanup(lambda: out_path.unlink(missing_ok=True))
        self._apri_bundle()
        self._compila_form_bundle(division, golden)
        self.page.click("#bnPreview")
        self.page.wait_for_selector("text=hash:", timeout=8000)
        self.page.click("#bnApprove")
        self.page.wait_for_selector("text=esportato e firmato", timeout=8000)
        testo = self.page.inner_text("#bnOut")
        self.assertIn(str(out_path), testo)
        self.assertTrue(out_path.exists(), "l'export non ha scritto il file atteso")
        scritto = json.loads(out_path.read_text(encoding="utf-8"))
        self.assertEqual(scritto["division"], division)
        self.assertEqual(scritto["approved_by"], "admin")
        self.assertIn("content_hash", scritto)
        self.assertIn("signature", scritto)

    def test_B26_bundle_anteprima_scaduta_chiede_di_rifarla(self):
        division = f"browser-bundle-{uuid_module.uuid4().hex[:8]}"
        golden = self._golden_file_reale(f"tmp_golden_{division}.jsonl")
        out_path = self._out_path_bundle(division)
        self.addCleanup(lambda: out_path.unlink(missing_ok=True))
        self._apri_bundle()
        self._compila_form_bundle(division, golden)
        self.page.click("#bnPreview")
        self.page.wait_for_selector("text=hash:", timeout=8000)
        # Finge che siano passati 5 minuti (oltre i 4 concessi) senza
        # aspettarli davvero: sposta avanti solo l'orologio di QUESTA pagina.
        self.page.evaluate(
            "() => { const reale = Date.now; Date.now = () => reale() + 5 * 60 * 1000; }"
        )
        self.page.click("#bnApprove")
        self.page.wait_for_selector("text=Anteprima scaduta", timeout=8000)
        self.assertFalse(
            out_path.exists(), "l'export non deve partire con un'anteprima scaduta"
        )

    # -- Modelli locali (T-041a, RFC-011 SS3.1-SS3.4) ------------------------

    def _apri_local_models(self):
        self._apri()
        self.page.evaluate("vai('org', 'modellilocali')")
        self.page.wait_for_selector("#lmElenco", timeout=8000)

    def _crea_profilo_lm(self, profile_id: str, *, temperature: float = 0.3) -> dict:
        status, body = self.call(
            "PUT",
            f"/api/local-model-profiles/{profile_id}",
            {
                "ollama_tag": "qwen3.5:9b",
                "roles": {"assigned": ["general"]},
                "generation": {"temperature": temperature, "num_ctx": 8192},
                "revision": None,
            },
        )
        self.assertEqual(status, 200, body)
        return body["profile"]

    def test_B27_modifica_con_differenza_e_salvataggio(self):
        profile_id = f"browser-lm-{uuid_module.uuid4().hex[:8]}"
        self._crea_profilo_lm(profile_id)
        self._apri_local_models()
        self.page.click(f'[data-lm-apri="{profile_id}"]')
        self.page.wait_for_selector("#lmF_temperature", timeout=8000)
        self.page.fill("#lmF_temperature", "0.77")
        self.page.click("#lmDiffBtn")
        self.page.wait_for_selector("text=generation.temperature", timeout=8000)
        testo_diff = self.page.inner_text("#lmDiffOut")
        self.assertIn("0.3", testo_diff)
        self.assertIn("0.77", testo_diff)
        self.page.click("#lmSaveBtn")
        self.page.wait_for_selector("text=Salvato (revisione 2)", timeout=8000)
        self.assertEqual(self.page.input_value("#lmF_temperature"), "0.77")
        status, body = self.call("GET", f"/api/local-model-profiles/{profile_id}")
        self.assertEqual(status, 200)
        self.assertEqual(body["profile"]["generation"]["temperature"], 0.77)

    def test_B28_conflitto_409_mostrato(self):
        profile_id = f"browser-lm-{uuid_module.uuid4().hex[:8]}"
        self._crea_profilo_lm(profile_id)
        self._apri_local_models()
        self.page.click(f'[data-lm-apri="{profile_id}"]')
        self.page.wait_for_selector("#lmF_temperature", timeout=8000)
        # "un altro pannello" salva nel frattempo: la revisione 1 diventa 2.
        status, _body = self.call(
            "PUT",
            f"/api/local-model-profiles/{profile_id}",
            {
                "ollama_tag": "qwen3.5:9b",
                "roles": {"assigned": ["general"]},
                "generation": {"temperature": 0.55, "num_ctx": 8192},
                "revision": 1,
            },
        )
        self.assertEqual(status, 200)
        self.page.fill("#lmF_temperature", "0.11")
        self.page.click("#lmSaveBtn")
        self.page.wait_for_selector("text=Modificato nel frattempo", timeout=8000)
        # ricaricata la versione piu' recente (quella salvata altrove, non la
        # nostra)
        self.assertEqual(self.page.input_value("#lmF_temperature"), "0.55")
        status, body = self.call("GET", f"/api/local-model-profiles/{profile_id}")
        self.assertEqual(body["profile"]["generation"]["temperature"], 0.55)

    def test_B29_ritorno_a_una_versione(self):
        profile_id = f"browser-lm-{uuid_module.uuid4().hex[:8]}"
        self._crea_profilo_lm(profile_id, temperature=0.2)
        status, _body = self.call(
            "PUT",
            f"/api/local-model-profiles/{profile_id}",
            {
                "ollama_tag": "qwen3.5:9b",
                "roles": {"assigned": ["general"]},
                "generation": {"temperature": 0.9, "num_ctx": 8192},
                "revision": 1,
            },
        )
        self.assertEqual(status, 200)
        self._apri_local_models()
        self.page.click(f'[data-lm-apri="{profile_id}"]')
        self.page.wait_for_selector("#lmF_temperature", timeout=8000)
        self.assertEqual(self.page.input_value("#lmF_temperature"), "0.9")
        self.page.click('[data-lm-rollback="1"]')
        self.page.wait_for_selector("text=Salvato (revisione 1)", timeout=8000)
        self.assertEqual(self.page.input_value("#lmF_temperature"), "0.2")
        status, body = self.call("GET", f"/api/local-model-profiles/{profile_id}")
        self.assertEqual(body["profile"]["generation"]["temperature"], 0.2)
        self.assertEqual(body["profile"]["revision"], 1)

    # -- Missions (T-019c) ---------------------------------------------------

    def _apri_missions(self):
        """Assistant finto gia' raggiungibile (stesso ordine di B15: la
        configurazione dell'ambiente prima di `_apri()`), scheda Missions
        aperta."""
        self._configura_assistente_finto()
        self._apri()
        self.page.evaluate("vai('assistente', 'pannello')")
        self.page.click('[data-asst-scheda="missions"]')
        self.page.wait_for_selector("#missNuova", timeout=8000)

    def _crea_missione_da_form(self, goal: str):
        self.page.click("#missNuova")
        self.page.wait_for_selector("#missGoal", timeout=8000)
        self.page.fill("#missGoal", goal)
        self.page.fill("#missContract", "Contratto di prova: fai la cosa giusta.")
        self.page.fill("#missWorkdir", "ryzhukai.net")
        self.page.fill("#missBranch", "rz/prova-t019c")
        self.page.fill("#missBudget", "5.00")
        self.page.fill("#missCriteri", "il codice compila\ni test passano")
        self.page.click("#missCrea")
        self.page.wait_for_selector("#missDettaglioBox .riquadro", timeout=8000)

    def test_B30_missions_validazione_form_mostra_messaggi_chiari(self):
        self._apri_missions()
        self.page.click("#missNuova")
        self.page.wait_for_selector("#missGoal", timeout=8000)
        self.page.click("#missCrea")
        self.page.wait_for_selector("text=obbligatorio", timeout=8000)
        # Nessuna richiesta e' partita verso l'Assistant: la validazione e'
        # tutta lato client, come richiesto dal contratto (requisito 2).
        self.assertEqual(len(_FakeAssistantService.missions), 0)

    def test_B31_missions_creazione_e_avanzamento_con_polling_fino_a_waiting_approval(
        self,
    ):
        self._apri_missions()
        self._crea_missione_da_form("Missione B31")
        self.page.wait_for_selector("text=waiting_approval", timeout=20000)
        testo = self.page.inner_text("#missDettaglioBox")
        self.assertIn("waiting_approval", testo)
        self.assertIn("def hello", testo)  # diff finta arrivata dal poll
        self.assertIn("pytest", testo)  # esito dei test arrivato dal poll
        self.assertFalse(self.page.is_disabled("#missApprova"))
        self.assertFalse(self.page.is_disabled("#missRifiuta"))
        self.assertNotIn("undefined", testo)

    def test_B32_missions_approvazione_porta_a_done(self):
        self._apri_missions()
        self._crea_missione_da_form("Missione B32")
        self.page.wait_for_selector("text=waiting_approval", timeout=20000)
        self.page.click("#missApprova")
        self.page.wait_for_selector("#missConfermaModal", timeout=4000)
        self.page.click("#missConfermaModal")
        self.page.wait_for_selector("text=done", timeout=8000)

    def test_B33_missions_rifiuto_richiede_una_nota(self):
        self._apri_missions()
        self._crea_missione_da_form("Missione B33")
        self.page.wait_for_selector("text=waiting_approval", timeout=20000)
        self.page.click("#missRifiuta")
        self.page.wait_for_selector("#missRifiutaNota", timeout=4000)
        self.page.click("#missConfermaRifiuta")
        self.page.wait_for_selector("text=obbligatoria", timeout=4000)
        self.page.fill("#missRifiutaNota", "Diff non convincente")
        self.page.click("#missConfermaRifiuta")
        self.page.wait_for_selector("text=failed", timeout=8000)
        self.assertIn("Diff non convincente", self.page.inner_text("#missDettaglioBox"))

    def test_B34_missions_pausa_e_ripresa(self):
        self._apri_missions()
        self._crea_missione_da_form("Missione B34")
        self.page.wait_for_selector("#missPausa:not([disabled])", timeout=8000)
        self.page.click("#missPausa")
        self.page.wait_for_selector("text=In pausa:", timeout=8000)
        self.assertFalse(self.page.is_disabled("#missRiprendi"))
        self.page.click("#missRiprendi")
        self.page.wait_for_function(
            "!document.querySelector('#missDettaglioBox').innerText.includes('In pausa:')",
            timeout=8000,
        )

    def test_B35_missions_annullamento(self):
        self._apri_missions()
        self._crea_missione_da_form("Missione B35")
        self.page.wait_for_selector("#missAnnulla:not([disabled])", timeout=8000)
        self.page.click("#missAnnulla")
        self.page.wait_for_selector("#missConfermaModal", timeout=4000)
        self.page.click("#missConfermaModal")
        self.page.wait_for_selector("text=cancelled", timeout=8000)

    def test_B36_missions_assistente_spento_mostra_il_degrado(self):
        """Come B10: nessun `RYZHUK_ASSISTANT_DATA` in questo processo di
        test, quindi il proxy risponde sempre 503 - la scheda Missions deve
        mostrarlo come degrado (D7), mai come errore bloccante ne' resta a
        caricare all'infinito."""
        self._apri()
        self.page.evaluate("vai('assistente', 'pannello')")
        self.page.click('[data-asst-scheda="missions"]')
        self.page.wait_for_selector("text=Assistant offline", timeout=8000)
        testo = self.page.inner_text("#asstContenuto")
        self.assertIn("Assistant offline", testo)
        self.assertNotIn("undefined", testo)

    def test_T018c1_filtri_valutazione_e_osservabilita_funzionano(self):
        """RFC-009 SS3.5/SS3.6 (T-018c1): i filtri eval_type/kind/risk_level
        nelle schede Quality («valutazione») e Observability («tracce»)
        esistenti, con `esc()` sui dati mostrati (niente HTML iniettato)."""
        self._apri()
        self.page.evaluate("vai('qualita', 'valutazione')")
        self.page.wait_for_selector("#evFilterType", timeout=8000)
        opzioni = self.page.eval_on_selector_all(
            "#evFilterType option", "els => els.map(e => e.value)"
        )
        self.assertIn("coding", opzioni)
        self.assertIn("general", opzioni)
        self.page.select_option("#evFilterType", "coding")
        self.page.wait_for_function(
            "typeof panelEvalType !== 'undefined' && panelEvalType === 'coding'",
            timeout=5000,
        )

        self.page.evaluate("vai('qualita', 'tracce')")
        self.page.wait_for_selector("#evtKind", timeout=8000)
        kind_opzioni = self.page.eval_on_selector_all(
            "#evtKind option", "els => els.map(e => e.value)"
        )
        for atteso in (
            "model_call",
            "tool_call",
            "memory_retrieval",
            "policy_decision",
            "other",
        ):
            self.assertIn(atteso, kind_opzioni)
        self.page.select_option("#evtKind", "model_call")
        self.page.wait_for_function(
            "typeof panelEventKind !== 'undefined' && panelEventKind === 'model_call'",
            timeout=5000,
        )
        self.page.wait_for_selector("#evtRisk", timeout=8000)
        self.page.select_option("#evtRisk", "medium")
        self.page.wait_for_function(
            "typeof panelRiskLevel !== 'undefined' && panelRiskLevel === 'medium'",
            timeout=5000,
        )

    def test_Z_nessun_pageerror_nell_intera_sessione(self):
        self.assertEqual(
            self.page_errors,
            [],
            "pageerror nel browser: " + " | ".join(self.page_errors),
        )

    # ---------------------------------------------------------------- T-103
    # Campo percorso con «Sfoglia…» e selettore di cartelle/file.

    def _albero_percorso(self):
        """Una cartella di prova DENTRO il perimetro autorizzato (la cartella dei dati)."""
        base = Path(self.token_dir) / f"t103-{uuid_module.uuid4().hex[:8]}"
        for sotto in ("alfa", "beta/interna"):
            (base / sotto).mkdir(parents=True)
        (base / "nota.txt").write_text("x", encoding="utf-8")
        (base / "modello.gguf").write_text("x", encoding="utf-8")
        (base / "altro.json").write_text("{}", encoding="utf-8")
        return base.resolve()

    def _crea_campo_percorso(self, kind="dir", ext="", valore=""):
        self._apri()
        self.page.evaluate(
            """([kind, ext, valore]) => {
              const c = document.createElement('div');
              c.id = 'tProva';
              c.style.cssText = 'position:fixed;top:8px;left:8px;width:560px;z-index:150;background:#03060B;padding:8px';
              c.innerHTML = '<div class="campo-percorso" data-kind="' + kind + '" data-ext="' + ext + '">' +
                '<label for="tCampo">Cartella di prova</label><div class="cp-riga">' +
                '<input id="tCampo" type="text" autocomplete="off"><button type="button" class="ghost" data-sfoglia>Sfoglia…</button></div>' +
                '<div class="cp-stato" aria-live="polite"></div></div>';
              document.body.appendChild(c);
              document.getElementById('tCampo').value = valore;
              window.__pcEsito = 'in attesa';
            }""",
            [kind, ext, valore],
        )

    def _apri_selettore(self):
        self.page.click("#tProva [data-sfoglia]")
        self.page.wait_for_selector("#pcVelo [role=dialog]", timeout=5000)
        self.page.wait_for_selector("#pcRighe[aria-busy=false]", timeout=5000)

    def _attendi_cartella(self, nome):
        """La lista ha finito di caricare la cartella `nome` (briciola corrente)."""
        self.page.wait_for_function(
            """(n) => { const c = document.querySelector('#pcBriciole [aria-current=location]');
              return c && c.textContent === n && document.getElementById('pcRighe').getAttribute('aria-busy') === 'false'; }""",
            arg=nome,
            timeout=5000,
        )

    def _attendi_percorso(self, atteso):
        self.page.wait_for_function(
            "(p) => document.getElementById('pcPercorso').value === p",
            arg=str(atteso),
            timeout=5000,
        )

    def test_T103_scegliPercorso_esiste_e_apre_un_dialog_accessibile(self):
        base = self._albero_percorso()
        self._crea_campo_percorso(valore=str(base))
        self.assertEqual(self.page.evaluate("typeof scegliPercorso"), "function")
        self._apri_selettore()
        attrs = self.page.evaluate(
            """() => { const d = document.querySelector('#pcVelo [role=dialog]');
              return [d.getAttribute('aria-modal'), d.getAttribute('aria-labelledby'),
                      document.getElementById(d.getAttribute('aria-labelledby')).textContent,
                      d.contains(document.activeElement)]; }"""
        )
        self.assertEqual(attrs, ["true", "pcTitolo", "Scegli una cartella", True])
        # il Tab non esce mai dal dialog
        for _ in range(30):
            self.page.keyboard.press("Tab")
            self.assertTrue(
                self.page.evaluate(
                    "document.querySelector('#pcVelo [role=dialog]').contains(document.activeElement)"
                )
            )
        for _ in range(30):
            self.page.keyboard.press("Shift+Tab")
            self.assertTrue(
                self.page.evaluate(
                    "document.querySelector('#pcVelo [role=dialog]').contains(document.activeElement)"
                )
            )
        # colonna posizioni, briciole cliccabili, cartella superiore
        self.assertGreater(self.page.locator("#pcPosizioni .pc-src").count(), 0)
        self.assertGreater(self.page.locator("#pcBriciole button").count(), 1)
        self.assertEqual(
            self.page.get_attribute("#pcBriciole button:last-of-type", "aria-current"),
            "location",
        )
        self.page.keyboard.press("Escape")

    def test_T103_doppio_clic_in_sottocartella_e_usa_riempie_il_campo(self):
        base = self._albero_percorso()
        self._crea_campo_percorso(valore=str(base))
        self._apri_selettore()
        nomi = self.page.eval_on_selector_all(
            "#pcRighe .pc-riga",
            "els => els.map(e => e.querySelector('.pc-nome span').textContent)",
        )
        self.assertEqual(nomi, ["alfa", "beta"], "in modalita' cartella nessun file")
        self.page.dblclick("#pcRighe .pc-riga:has-text('beta')")
        self._attendi_cartella("beta")
        self._attendi_percorso(base / "beta")
        self.assertEqual(
            self.page.eval_on_selector_all(
                "#pcRighe .pc-riga",
                "els => els.map(e => e.querySelector('.pc-nome span').textContent)",
            ),
            ["interna"],
        )
        self.page.wait_for_function(
            "!document.getElementById('pcUsa').disabled", timeout=5000
        )
        self.page.click("#pcUsa")
        self.page.wait_for_selector("#pcVelo", state="detached", timeout=5000)
        self.assertEqual(self.page.input_value("#tCampo"), str(base / "beta"))
        self.page.wait_for_function(
            "document.querySelector('#tProva .cp-stato').textContent.startsWith('\u2713')",
            timeout=5000,
        )
        stato = self.page.inner_text("#tProva .cp-stato")
        self.assertIn("esiste", stato)
        self.assertEqual(
            self.page.get_attribute("#tProva .cp-stato", "data-stato"), "ok"
        )
        self.assertIsNone(self.page.get_attribute("#tCampo", "aria-invalid"))

    def test_T103_clic_e_invio_entra_nella_cartella_e_invio_nel_campo_conferma(self):
        base = self._albero_percorso()
        self._crea_campo_percorso(valore=str(base))
        self._apri_selettore()
        self.page.click("#pcRighe .pc-riga:has-text('alfa')")
        # il clic seleziona: il campo segue
        self._attendi_percorso(base / "alfa")
        self.page.keyboard.press("Enter")  # Invio sulla riga: entra
        self._attendi_cartella("alfa")
        self.page.wait_for_selector(
            "#pcRighe .pc-stato", timeout=5000
        )  # vuota: nessuna sottocartella
        self.page.wait_for_function(
            "!document.getElementById('pcUsa').disabled", timeout=5000
        )
        self.page.focus("#pcPercorso")
        self.page.keyboard.press("Enter")  # Invio nel campo: conferma
        self.page.wait_for_selector("#pcVelo", state="detached", timeout=5000)
        self.assertEqual(self.page.input_value("#tCampo"), str(base / "alfa"))

    def test_T103_escape_chiude_senza_cambiare_il_campo(self):
        base = self._albero_percorso()
        self._crea_campo_percorso(valore=str(base))
        self._apri_selettore()
        self.page.dblclick("#pcRighe .pc-riga:has-text('beta')")
        self._attendi_percorso(base / "beta")
        self.page.keyboard.press("Escape")
        self.page.wait_for_selector("#pcVelo", state="detached", timeout=5000)
        self.assertEqual(self.page.input_value("#tCampo"), str(base))
        # Annulla e il tasto Chiudi si comportano allo stesso modo
        self._apri_selettore()
        self.page.click("#pcVelo [data-pc=annulla]")
        self.page.wait_for_selector("#pcVelo", state="detached", timeout=5000)
        self.assertEqual(self.page.input_value("#tCampo"), str(base))

    def test_T103_nuova_cartella_si_crea_su_disco_dal_modale(self):
        base = self._albero_percorso()
        self._crea_campo_percorso(valore=str(base))
        self._apri_selettore()
        self.page.click("#pcVelo [data-pc=nuova]")
        self.page.wait_for_selector("#pcNuova:not([hidden])", timeout=5000)
        self.page.fill("#pcNuovaNome", "gamma")
        self.page.keyboard.press("Enter")
        self.page.wait_for_selector("#pcRighe .pc-riga:has-text('gamma')", timeout=5000)
        self.assertTrue(
            (base / "gamma").is_dir(), "la cartella deve esistere davvero su disco"
        )
        self._attendi_percorso(base / "gamma")
        # una seconda volta: il server risponde 409 e il modale lo dice, senza
        # finestre native
        self.page.click("#pcVelo [data-pc=nuova]")
        self.page.fill("#pcNuovaNome", "gamma")
        self.page.click("#pcVelo [data-pc=crea]")
        self.page.wait_for_function(
            "document.getElementById('pcNuovaErr').textContent.includes('Esiste')",
            timeout=5000,
        )
        # nomi con separatori: rifiutati prima di toccare il disco
        self.page.fill("#pcNuovaNome", "../fuori")
        self.page.click("#pcVelo [data-pc=crea]")
        self.assertIn("non può contenere", self.page.inner_text("#pcNuovaErr"))
        self.assertFalse((base.parent / "fuori").exists())
        # Esc chiude prima il modulo della nuova cartella, poi il dialog
        self.page.keyboard.press("Escape")
        self.assertTrue(self.page.locator("#pcVelo").count() == 1)
        self.assertTrue(self.page.locator("#pcNuova").is_hidden())
        self.page.keyboard.press("Escape")
        self.page.wait_for_selector("#pcVelo", state="detached", timeout=5000)

    def test_T103_modalita_file_filtra_per_estensione_e_mostra_nascoste(self):
        base = self._albero_percorso()
        (base / ".segreta").mkdir()
        self._crea_campo_percorso(kind="file", ext=".gguf", valore=str(base))
        self._apri_selettore()
        self.assertEqual(self.page.inner_text("#pcTitolo"), "Scegli un file")
        nomi = self.page.eval_on_selector_all(
            "#pcRighe .pc-riga",
            "els => els.map(e => e.querySelector('.pc-nome span').textContent)",
        )
        self.assertEqual(nomi, ["alfa", "beta", "modello.gguf"])
        self.page.click("#pcVelo [data-pc=nascoste]")
        self.page.wait_for_selector(
            "#pcRighe .pc-riga:has-text('.segreta')", timeout=5000
        )
        self.assertEqual(
            self.page.get_attribute("#pcVelo [data-pc=nascoste]", "aria-pressed"),
            "true",
        )
        self.page.click("#pcRighe .pc-riga:has-text('modello.gguf')")
        self._attendi_percorso(base / "modello.gguf")
        self.page.wait_for_function(
            "!document.getElementById('pcUsa').disabled", timeout=5000
        )
        self.page.click("#pcUsa")
        self.page.wait_for_selector("#pcVelo", state="detached", timeout=5000)
        self.assertEqual(self.page.input_value("#tCampo"), str(base / "modello.gguf"))

    def test_T103_errore_del_server_e_percorso_inesistente_si_leggono_nel_selettore(
        self,
    ):
        base = self._albero_percorso()
        # start su una cartella che non c'e': il selettore risale alla prima
        # esistente
        self._crea_campo_percorso(valore=str(base / "beta" / "non-esiste-ancora"))
        self._apri_selettore()
        self._attendi_cartella("beta")
        # il campo del dialog resta quello scritto: "non esiste ancora" ma si
        # puo' usare
        self.assertEqual(
            self.page.input_value("#pcPercorso"),
            str(base / "beta" / "non-esiste-ancora"),
        )
        self.page.wait_for_function(
            "document.getElementById('pcBadge').textContent.includes('non esiste ancora')",
            timeout=5000,
        )
        self.assertFalse(self.page.is_disabled("#pcUsa"))
        # un percorso relativo e' un errore del server (400) mostrato in chiaro
        self.page.fill("#pcPercorso", "cartella/relativa")
        self.page.wait_for_function(
            "document.getElementById('pcBadge').textContent.includes('assoluto')",
            timeout=5000,
        )
        self.assertTrue(self.page.is_disabled("#pcUsa"))
        self.page.keyboard.press("Escape")

    def test_T103_il_campo_verifica_da_solo_mentre_si_scrive(self):
        base = self._albero_percorso()
        self._crea_campo_percorso()
        for testo, stato, simbolo in (
            (str(base), "ok", "\u2713"),
            (str(base / "nuova"), "info", "\u25cb"),
            ("relativa/non-va", "err", "\u2715"),
            (str(Path(tempfile.gettempdir()).resolve()), "warn", "\u26a0"),
        ):
            with self.subTest(testo=testo):
                self.page.fill("#tCampo", testo)
                self.page.wait_for_function(
                    "(s) => document.querySelector('#tProva .cp-stato').dataset.stato === s",
                    arg=stato,
                    timeout=5000,
                )
                self.assertTrue(
                    self.page.inner_text("#tProva .cp-stato").startswith(simbolo)
                )
        self.assertEqual(
            self.page.get_attribute("#tProva .campo-percorso", "data-stato"), "warn"
        )
        self.page.fill("#tCampo", "relativa/non-va")
        self.page.wait_for_function(
            "document.getElementById('tCampo').getAttribute('aria-invalid') === 'true'",
            timeout=5000,
        )
        self.page.fill("#tCampo", "")
        self.page.wait_for_function(
            "document.querySelector('#tProva .cp-stato').textContent === ''",
            timeout=5000,
        )

    def test_T103_impostazioni_generale_ha_cartelle_e_percorsi_con_sfoglia(self):
        self._apri()
        self.page.evaluate("vai('impost', 'generale')")
        self.page.wait_for_selector("#set_cartella_progetto", timeout=8000)
        self.assertEqual(self.page.inner_text("#cpTitolo"), "Cartelle e percorsi")
        for chiave, kind in (
            ("cartella_progetto", "dir"),
            ("code_memory_root", "dir"),
            ("failure_catalog_path", "file"),
        ):
            campo = self.page.locator(f".campo-percorso:has(#set_{chiave})")
            self.assertEqual(campo.get_attribute("data-kind"), kind)
            self.assertEqual(campo.locator("[data-sfoglia]").count(), 1)
            self.assertEqual(
                self.page.get_attribute(f"#set_{chiave}", "data-txt"), chiave
            )
        # le chiavi sono quelle vere delle impostazioni
        _stato, permessi = self.call("GET", "/api/panel")
        chiavi = {r["key"] for r in permessi["settings"]}
        self.assertLessEqual(
            {"cartella_progetto", "code_memory_root", "failure_catalog_path"}, chiavi
        )

    def test_T103_inserisci_percorso_nel_comando_del_server_mcp(self):
        base = self._albero_percorso()
        (base / "con spazio").mkdir()
        self._apri()
        self.page.evaluate("vai('squadra', 'connettori')")
        self.page.wait_for_selector("#svCmd", timeout=8000)
        self.page.fill("#svCmd", "npx server  --fine")
        self.page.evaluate(
            "() => { const i = document.getElementById('svCmd'); i.setSelectionRange(11, 11); }"
        )
        self.page.click("[data-inserisci-percorso=svCmd]")
        self.page.wait_for_selector("#pcVelo [role=dialog]", timeout=5000)
        self.page.wait_for_selector("#pcRighe[aria-busy=false]", timeout=5000)
        self.page.fill("#pcPercorso", str(base / "con spazio"))
        self.page.wait_for_function(
            "!document.getElementById('pcUsa').disabled", timeout=5000
        )
        self.page.click("#pcUsa")
        self.page.wait_for_selector("#pcVelo", state="detached", timeout=5000)
        self.assertEqual(self.page.input_value("#svCmd"), f'npx server "{
                base / "con spazio"}" --fine')

    def test_T101b_la_sessione_del_terminale_sopravvive_al_ricaricamento(self):
        """T-101b: «+» crea una sessione nel server, ricaricare la pagina la
        riaggancia (stessa linguetta, trascritto con l'output di prima)."""
        self._apri()
        self.page.evaluate("localStorage.removeItem('hub.workspace')")
        try:
            self.page.click("#wsNuova")
            self.page.wait_for_selector("[data-ws-sh='s1']", timeout=8000)
            self.page.wait_for_selector(
                ".ws-termbox .xterm-helper-textarea", state="attached"
            )
            self.page.focus(".ws-termbox .xterm-helper-textarea")
            self.page.keyboard.type("echo ciao")
            self.page.keyboard.press("Enter")
            # riga digitata + riga stampata dal comando: «ciao» compare due
            # volte
            self.page.wait_for_function(
                "document.querySelector('.ws-termbox .xterm-rows').innerText.split('ciao').length > 2",
                timeout=10000,
            )
            _stato, prima = self.call("GET", "/api/terminal-sessions")
            self.assertEqual(len(prima["sessions"]), 1, prima)
            sid = prima["sessions"][0]["id"]
            self._apri()  # navigazione completa: la pagina riparte da zero
            self.page.wait_for_selector("[data-ws-sh='s1']", timeout=8000)
            self.page.wait_for_function(
                "(document.querySelector('.ws-termbox .xterm-rows') || {innerText: ''})"
                ".innerText.includes('ciao')",
                timeout=10000,
            )
            _stato, dopo = self.call("GET", "/api/terminal-sessions")
            self.assertEqual([r["id"] for r in dopo["sessions"]], [sid])
            self.assertTrue(dopo["sessions"][0]["alive"])
            self.assertEqual(self.page.locator("[data-ws-sh]").count(), 1)
            sessione = self.server_module.TERMINAL_SESSIONS.get(sid)
            self.assertIn("ciao", sessione.transcript)
            # Il pannello si chiude, la sessione del server no.
            self.page.click("[data-ws-chiudi='s1']")
            self.page.click("[data-ws-chiudi-si='s1']")
            self.page.wait_for_selector("[data-ws-sh='s1']", state="detached")
            _stato, fine = self.call("GET", "/api/terminal-sessions")
            self.assertEqual(fine["sessions"], [])
        finally:
            self.page.evaluate("localStorage.removeItem('hub.workspace')")
            _stato, resto = self.call("GET", "/api/terminal-sessions")
            for voce in resto.get("sessions", []):
                self.call("DELETE", f"/api/terminal-sessions/{voce['id']}")

    def test_T101b_sessione_finita_si_riapre_e_il_menu_dei_profili_c_e(self):
        """T-101b: un processo uscito e' «terminata» con «Riapri»; il menu «▾»
        elenca i profili dichiarati dal server."""
        self._apri()
        self.page.evaluate("localStorage.removeItem('hub.workspace')")
        try:
            self.page.click("#wsNuova")
            self.page.wait_for_selector(
                ".ws-termbox .xterm-helper-textarea", state="attached"
            )
            self.page.focus(".ws-termbox .xterm-helper-textarea")
            self.page.keyboard.type("exit")
            self.page.keyboard.press("Enter")
            self.page.wait_for_selector("[data-ws-riapri]", timeout=10000)
            self.assertIn("terminata", self.page.inner_text("[data-ws-sh]"))
            _stato, prima = self.call("GET", "/api/terminal-sessions")
            vecchia = prima["sessions"][0]["id"]
            self.page.click("[data-ws-riapri]")
            self.page.wait_for_selector(
                "[data-ws-riapri]", state="detached", timeout=10000
            )
            self.page.wait_for_function(
                "document.querySelectorAll('[data-ws-sh]').length === 1", timeout=10000
            )
            _stato, dopo = self.call("GET", "/api/terminal-sessions")
            self.assertEqual(len(dopo["sessions"]), 1)
            self.assertNotEqual(dopo["sessions"][0]["id"], vecchia)
            self.assertTrue(dopo["sessions"][0]["alive"])
            self.assertNotIn("terminata", self.page.inner_text("[data-ws-sh]"))
            # Menu dei profili: compare quando il server ne dichiara piu' di
            # uno.
            if len(dopo["profiles"]) > 1:
                self.page.click("#wsProfili")
                self.page.wait_for_selector("[data-ws-profilo='default']")
                self.page.click("[data-ws-profilo='default']")
                self.page.wait_for_selector("[data-ws-sh='s3']", timeout=10000)
        finally:
            self.page.evaluate("localStorage.removeItem('hub.workspace')")
            _stato, resto = self.call("GET", "/api/terminal-sessions")
            for voce in resto.get("sessions", []):
                self.call("DELETE", f"/api/terminal-sessions/{voce['id']}")

    def test_T105_file_md_si_apre_senza_errori_js(self):
        """Progetto > File: un .md apre l'editor CodeMirror senza «lang is not iterable»."""
        folder = tempfile.mkdtemp()
        (Path(folder) / "nota.md").write_text(
            "# Titolo\n\ntesto **grassetto**\n", encoding="utf-8"
        )
        self.call(
            "POST", "/api/settings", {"key": "cartella_progetto", "value": folder}
        )
        self._apri()
        prima = len(self.page_errors)
        self.page.evaluate("vai('progetto', 'file')")
        self.page.wait_for_selector("[data-file]", timeout=8000)
        self.page.click("[data-file]")
        self.page.wait_for_selector(".cm-editor", timeout=8000)
        self.page.wait_for_function(
            "(document.querySelector('.cm-content') || {innerText: ''}).innerText.includes('Titolo')",
            timeout=8000,
        )
        self.assertEqual(self.page_errors[prima:], [])

    def test_T105_errori_voce_selezionata_ha_il_bordo_della_sua_gravita(self):
        import json as _json

        voci = [
            {
                "id": f"e{i}",
                "severity": sev,
                "source": "salute",
                "title": f"Voce {sev}",
                "cause": "",
                "impact": "",
                "suggestion": "",
                "log": [],
                "at": None,
            }
            for i, sev in enumerate(("grave", "degradato", "flusso"))
        ]
        self._apri()
        self.page.route(
            "**/api/errors",
            lambda r: r.fulfill(
                status=200,
                content_type="application/json",
                body=_json.dumps({"errors": voci, "count": 3}),
            ),
        )
        try:
            self.page.evaluate("vai('plancia', 'errori')")
            self.page.wait_for_selector(".err-voce", timeout=8000)
            attesi = {
                "grave": "rgb(255, 140, 140)",
                "degradato": "rgb(255, 200, 92)",
                "flusso": "rgb(255, 146, 38)",
            }
            for i, sev in enumerate(("grave", "degradato", "flusso")):
                self.page.click(f"[data-err-sel='e{i}']")
                colore = self.page.evaluate(
                    f"getComputedStyle(document.querySelector(\"[data-err-sel='e{i}']\")).borderTopColor"
                )
                self.assertEqual(colore, attesi[sev], sev)
        finally:
            self.page.unroute("**/api/errors")

    def test_T105_missione_tre_colonne_stessa_chiamata_e_conferma_dei_comandi(self):
        import json as _json

        self._apri()
        self.page.evaluate(
            "state.agents = [{id:'ag1', name:'Capo', model:'deepseek-v4-pro', provider:'deepseek',"
            " enabled:true, ready:true, kind:'api'}]"
        )
        inviati = []

        def rotta(route):
            if route.request.method == "POST":
                inviati.append(_json.loads(route.request.post_data))
                route.fulfill(
                    status=200,
                    content_type="application/json",
                    body=_json.dumps({"missionId": "abc123", "agentIds": []}),
                )
            else:
                route.continue_()

        self.page.route("**/api/missions", rotta)
        try:
            self.page.evaluate("vai('auto', 'missioni')")
            self.page.wait_for_selector("[data-nuova-missione]", timeout=8000)
            self.page.click("[data-nuova-missione]")
            self.page.wait_for_selector(".pg-miss", timeout=8000)
            self.assertEqual(
                self.page.locator(".pg-miss > section, .pg-miss > aside").count(), 3
            )
            self.assertEqual(self.page.locator("button.primary:visible").count(), 1)
            self.page.fill("#mGoal", "Sistema la home")
            self.page.fill("#mAgents", "3")
            self.page.fill("#mRounds", "5")
            self.page.check("#mBrowser")
            self.assertIn("Sistema la home", self.page.inner_text("#mRiepilogo"))
            self.page.click("#startMission")
            self.page.wait_for_function("true")
            for _ in range(50):
                if inviati:
                    break
                self.page.wait_for_timeout(100)
            self.assertEqual(
                inviati,
                [
                    {
                        "boss": "ag1",
                        "objective": "Sistema la home",
                        "maxAgents": 3,
                        "maxRounds": 5,
                        "allowTerminal": False,
                        "allowBrowser": True,
                    }
                ],
            )
            # comandi sul computer: prima la conferma nell'app, poi la chiamata
            # (pagina nuova: select() dopo la prima missione naviga ancora in background)
            self._apri()
            self.page.evaluate(
                "state.agents = [{id:'ag1', name:'Capo', model:'m', enabled:true, ready:true}]"
            )
            self.page.evaluate("vai('auto', 'missioni')")
            self.page.wait_for_selector("[data-nuova-missione]", timeout=8000)
            self.page.click("[data-nuova-missione]")
            self.page.wait_for_selector("#mGoal", timeout=8000)
            self.page.fill("#mGoal", "Lavora sul PC")
            self.page.check("#mTerminal")
            self.page.click("#startMission")
            self.page.wait_for_selector("#mConfermaSi", timeout=5000)
            self.assertEqual(len(inviati), 1, "prima della conferma non parte nulla")
            self.page.click("#mConfermaSi")
            for _ in range(50):
                if len(inviati) > 1:
                    break
                self.page.wait_for_timeout(100)
            self.assertTrue(inviati[1]["allowTerminal"])
        finally:
            self.page.unroute("**/api/missions")

    def test_T105_flussi_editor_apre_collega_e_salva_un_nodo(self):
        import json as _json

        def stato(route):
            risposta = route.fetch()
            dati = risposta.json()
            dati["agents"] = [
                {"id": "agT105", "name": "Analista", "enabled": True, "ready": True}
            ]
            route.fulfill(response=risposta, body=_json.dumps(dati))

        self._apri()
        self.page.route("**/api/state", stato)
        nome = f"Prova T105 {uuid_module.uuid4().hex[:6]}"
        try:
            self.page.evaluate("vai('auto', 'flussi')")
            self.page.wait_for_selector("#wfNew", timeout=8000)
            self.page.click("#wfNew")
            self.page.wait_for_selector("#wfCanvas svg", timeout=8000)
            for parte in (
                "Nodi disponibili",
                "Tela del flusso",
                "Proprietà del nodo",
                "Esecuzione",
            ):
                self.assertTrue(
                    self.page.locator(f"[aria-label='{parte}']").count() >= 1, parte
                )
            self.assertIn("da sistemare", self.page.inner_text("#wfValido"))
            self.page.fill("#wfName", nome)
            self.page.click("[data-wfadd='agent']")
            self.page.click("[data-wfadd='end']")
            self.assertEqual(self.page.locator(".fl-nodo").count(), 2)
            primo = self.page.evaluate("wf.nodes[0].id")
            self.page.click(f"[data-wfid='{primo}']")
            self.page.wait_for_selector("#wfF_text", timeout=5000)
            self.page.fill("#wfF_text", "riassumi il progetto")
            self.page.press("#wfF_text", "Tab")
            self.page.click(f"[data-port='{primo}']")
            self.page.click(f"[data-wfid='{self.page.evaluate('wf.nodes[1].id')}']")
            self.assertEqual(self.page.evaluate("wf.edges.length"), 1)
            self.assertIn("Grafo valido", self.page.inner_text("#wfValido"))
            self.page.click("#wfSave")
            self.page.wait_for_selector("text=Salvato.", timeout=8000)
            self.assertIn("salvato", self.page.inner_text("#wfSalvato"))
            _s, lista = self.call("GET", "/api/workflows")
            salvato = [f for f in lista["workflows"] if f["name"] == nome]
            self.assertEqual(len(salvato), 1)
            grafo = salvato[0]["graph"]
            self.assertEqual(len(grafo["nodes"]), 2)
            self.assertEqual(grafo["nodes"][0]["text"], "riassumi il progetto")
            self.assertEqual(len(grafo["edges"]), 1)
            # registro per nodo dell'esecuzione (evento dal server)
            self.page.evaluate(f"wfLiveNode({
                    runId:'r1', nodeId:{
                        _json.dumps(primo)}, status:'fatto', text:'esito del passo'} )")
            self.assertIn("esito del passo", self.page.inner_text("#wfRighe"))
            # eliminare un flusso salvato chiede conferma nell'app
            self.page.click("#wfIndietro")
            self.page.wait_for_selector("[data-wfdel]", timeout=8000)
            self.page.locator(
                f"[data-wfcard='{salvato[0]['id']}'] [data-wfdel]"
            ).click()
            self.page.wait_for_selector("[data-wfdelsi]", timeout=5000)
            self.page.click("[data-wfdelsi]")
            for _ in range(50):
                _s, lista = self.call("GET", "/api/workflows")
                if not [f for f in lista["workflows"] if f["name"] == nome]:
                    break
                self.page.wait_for_timeout(100)
            self.assertFalse([f for f in lista["workflows"] if f["name"] == nome])
        finally:
            self.page.unroute("**/api/state")

    def test_T105_modelli_locali_diff_e_rollback_con_route_mockate(self):
        import json as _json
        import re as _re

        pieno = {
            "id": "p1",
            "ollama_tag": "qwen3.5:9b",
            "enabled": True,
            "origin": "library",
            "license": "Apache 2.0",
            "roles": {
                "assigned": ["general", "code"],
                "capabilities": [],
                "priority": {},
            },
            "generation": {"temperature": 0.2, "num_ctx": 8192},
            "instructions": {},
            "limits": {"vram_max_gb": 6.1},
            "rules": {},
            "quality": {"status": "stable"},
            "revision": 3,
        }
        parziale = {
            "id": "p2",
            "ollama_tag": "tiny:1b",
            "enabled": False,
            "origin": "library",
            "generation": {"temperature": 0.5},
            "revision": 1,
        }
        storia = [
            {"revision": 3, "current": True, "updatedAt": "t3"},
            {"revision": 2, "updatedAt": "t2"},
            {"revision": 1, "updatedAt": "t1"},
        ]
        settings = {
            "vram_total_gb": 8,
            "vram_margin_gb": 0.5,
            "max_loaded_models": 2,
            "flash_attention": True,
            "kv_cache_type": "q8_0",
            "default_keep_alive": "5m",
            "parallel_requests": 1,
            "revision": 1,
        }
        chiamate = {"diff": None, "rollback": None}
        stato = {"settings_ok": True, "rev": 3}

        def json_ok(route, corpo, status=200):
            route.fulfill(
                status=status, content_type="application/json", body=_json.dumps(corpo)
            )

        def profili(route):
            req, url = route.request, route.request.url
            path = url.split("/api/", 1)[1].split("?")[0]
            if path == "local-model-profiles" and req.method == "GET":
                return json_ok(
                    route,
                    {
                        "profiles": [pieno, parziale],
                        "unprofiled": [{"ollamaTag": "gemma4:12b", "sizeBytes": 7.6e9}],
                    },
                )
            if path == "local-model-profiles/p1" and req.method == "GET":
                return json_ok(
                    route,
                    {"profile": {**pieno, "revision": stato["rev"]}, "history": storia},
                )
            if path == "local-model-profiles/p2" and req.method == "GET":
                return json_ok(route, {"profile": parziale, "history": []})
            if path == "local-model-profiles/p1/diff":
                chiamate["diff"] = _json.loads(req.post_data)
                return json_ok(
                    route,
                    {
                        "diff": [
                            {
                                "path": "generation.num_ctx",
                                "before": 8192,
                                "after": 32768,
                            }
                        ]
                    },
                )
            if path == "local-model-profiles/p1/rollback":
                chiamate["rollback"] = _json.loads(req.post_data)
                stato["rev"] = 4
                return json_ok(route, {"profile": {**pieno, "revision": 4}})
            return route.continue_()

        def server(route):
            if stato["settings_ok"]:
                json_ok(route, {"settings": settings})
            else:
                json_ok(route, {"error": "non disponibile"}, 500)

        self._apri()
        self.page.route(_re.compile(r"/api/local-model-profiles"), profili)
        self.page.route(_re.compile(r"/api/ollama-server-settings$"), server)
        try:
            self.page.evaluate("vai('org', 'modellilocali')")
            self.page.wait_for_selector("#lmElenco", timeout=8000)
            self.assertIn("6.1 / 7.5 GB", self.page.inner_text(".lm-striscia"))
            self.assertIn("cache KV: q8_0", self.page.inner_text(".lm-striscia"))
            elenco = self.page.text_content("#lmElenco")
            for atteso in (
                "Generale",
                "Senza ruolo",
                "qwen3.5:9b",
                "tiny:1b",
                "gemma4:12b",
                "senza profilo",
            ):
                self.assertIn(atteso, elenco)
            # solo le schede dei gruppi che il profilo ha davvero
            self.page.click("[data-lm-apri='p2']")
            self.page.wait_for_selector("#lmF_temperature", timeout=8000)
            self.assertEqual(
                self.page.locator("[data-lm-scheda]").all_inner_texts(),
                ["Identità", "Parametri"],
            )
            self.page.click("[data-lm-apri='p1']")
            self.page.wait_for_selector("#lmF_temperature", timeout=8000)
            self.assertEqual(
                self.page.locator("[data-lm-scheda]").all_inner_texts(),
                [
                    "Identità",
                    "Ruoli",
                    "Parametri",
                    "Istruzioni",
                    "Limiti",
                    "Regole",
                    "Qualità",
                ],
            )
            self.page.fill("#lmF_num_ctx", "32768")
            self.page.click("#lmDiffBtn")
            self.page.wait_for_selector("text=generation.num_ctx", timeout=8000)
            testo = self.page.inner_text("#lmDiffOut")
            self.assertIn("8192", testo)
            self.assertIn("32768", testo)
            self.assertEqual(chiamate["diff"]["generation"]["num_ctx"], 32768)
            self.assertEqual(chiamate["diff"]["limits"]["vram_max_gb"], 6.1)
            self.page.click("[data-lm-rollback='1']")
            self.page.wait_for_selector("text=Salvato (revisione 4)", timeout=8000)
            self.assertEqual(chiamate["rollback"], {"toRevision": 1})
            # senza impostazioni del server la striscia VRAM non si disegna
            stato["settings_ok"] = False
            self.page.evaluate("lmRenderLista()")
            self.page.wait_for_selector("#lmElenco", timeout=8000)
            self.assertEqual(self.page.locator(".lm-striscia").count(), 0)
        finally:
            self.page.unroute(_re.compile(r"/api/local-model-profiles"))
            self.page.unroute(_re.compile(r"/api/ollama-server-settings$"))

    def test_T105b_flussi_preset_retry_timeout_e_budget_si_salvano_nel_grafo(self):
        import json as _json

        def stato(route):
            risposta = route.fetch()
            dati = risposta.json()
            dati["agents"] = [
                {"id": "agT105b", "name": "Analista", "enabled": True, "ready": True}
            ]
            route.fulfill(response=risposta, body=_json.dumps(dati))

        # Il test precedente lascia in localStorage la sua pagina («squadra/modelli»): al caricamento
        # l'app la riapre e il suo pannello, che carica in ritardo, coprirebbe l'editor. Si riparte
        # da una pagina che non carica nulla.
        self.page.evaluate(
            "try { localStorage.setItem('hub.nav', 'plancia/oggi'); } catch (e) {}"
        )
        self._apri()
        self.page.route("**/api/state", stato)
        nome = f"Preset T105b {uuid_module.uuid4().hex[:6]}"
        salvato_id = ""
        try:
            self.page.evaluate("vai('auto', 'flussi')")
            self.page.wait_for_selector("#wfNew", timeout=8000)
            self.page.click("#wfNew")
            self.page.wait_for_selector("[data-wfusa='programmazione']", timeout=8000)
            self.assertGreaterEqual(self.page.locator("[data-wfusa]").count(), 4)
            # flusso vuoto: «Usa» parte senza chiedere conferma
            self.page.click("[data-wfusa='programmazione']")
            self.assertEqual(
                self.page.locator("#wfPresetConf [data-wfusasi]").count(), 0
            )
            self.assertEqual(
                self.page.evaluate("wf.nodes.map(n => n.id).join()"),
                "capisci,implementa,verifica",
            )
            self.assertEqual(self.page.input_value("#wfName"), "Programmazione")
            self.assertEqual(self.page.evaluate("wf.nodes[0].agentId"), "agT105b")
            self.assertEqual(
                self.page.evaluate("wf.nodes[2].retry"), 1
            )  # il preset porta il suo retry
            self.assertIn("Grafo valido", self.page.inner_text("#wfValido"))
            # retry e timeout nell'ispettore del nodo
            self.page.click("[data-wfid='implementa']")
            self.page.wait_for_selector("#wfF_retry", timeout=5000)
            self.page.fill("#wfF_retry", "2")
            self.page.press("#wfF_retry", "Tab")
            self.page.fill("#wfF_timeout", "30")
            self.page.press("#wfF_timeout", "Tab")
            self.assertEqual(self.page.evaluate("wf.nodes[1].retry"), 2)
            self.assertEqual(self.page.evaluate("wf.nodes[1].timeout"), 30)
            # come il server: un retry negativo non entra nel grafo e blocca il
            # salvataggio
            self.page.fill("#wfF_retry", "-1")
            self.page.press("#wfF_retry", "Tab")
            self.assertEqual(
                self.page.get_attribute("#wfF_retry", "aria-invalid"), "true"
            )
            self.assertEqual(self.page.evaluate("wf.nodes[1].retry"), 2)
            self.assertIn("da sistemare", self.page.inner_text("#wfValido"))
            self.page.fill("#wfName", nome)
            self.page.click("#wfSave")
            self.page.wait_for_selector("#wfEsito .b-err", timeout=5000)
            _s, lista = self.call("GET", "/api/workflows")
            self.assertFalse([f for f in lista["workflows"] if f["name"] == nome])
            self.page.fill("#wfF_retry", "2")
            self.page.press("#wfF_retry", "Tab")
            self.assertEqual(
                self.page.get_attribute("#wfF_retry", "aria-invalid"), "false"
            )
            # budget del flusso, con la stessa validazione
            self.page.fill("#wfBudget", "-3")
            self.page.press("#wfBudget", "Tab")
            self.assertEqual(
                self.page.get_attribute("#wfBudget", "aria-invalid"), "true"
            )
            self.page.fill("#wfBudget", "1.5")
            self.page.press("#wfBudget", "Tab")
            self.assertEqual(self.page.evaluate("wf.budget"), 1.5)
            # con modifiche non salvate un altro preset chiede conferma
            # nell'app, senza finestre native
            self.page.click("[data-wfusa='ricerca']")
            self.page.wait_for_selector("[data-wfusasi]", timeout=5000)
            self.page.click("[data-wfusano]")
            self.assertEqual(self.page.evaluate("wf.nodes.length"), 3)
            self.assertEqual(self.page.input_value("#wfName"), nome)
            self.assertEqual(self.page.evaluate("wf.nodes[1].id"), "implementa")
            # salva: il grafo del server porta retry, timeout e budget
            self.page.click("#wfSave")
            self.page.wait_for_selector("text=Salvato.", timeout=8000)
            _s, lista = self.call("GET", "/api/workflows")
            salvato = [f for f in lista["workflows"] if f["name"] == nome]
            self.assertEqual(len(salvato), 1)
            salvato_id = salvato[0]["id"]
            grafo = salvato[0]["graph"]
            per_id = {n["id"]: n for n in grafo["nodes"]}
            self.assertEqual(
                (per_id["implementa"]["retry"], per_id["implementa"]["timeout"]),
                (2, 30),
            )
            self.assertEqual(per_id["verifica"]["retry"], 1)
            self.assertEqual(grafo["budget"], 1.5)
            # il registro di esecuzione mostra tentativo, durata e costo del
            # nodo
            self.page.evaluate(
                "wfLiveNode({runId:'r1', nodeId:'implementa', status:'fatto', text:'ok', attempt:2, ms:1500, costUsd:0.0123})"
            )
            riga = self.page.inner_text("#wfRighe")
            self.assertIn("tentativo 2", riga)
            self.assertIn("1.5 s", riga)
            self.assertIn("$0.012", riga)
            # riaprendo il flusso salvato, i campi tornano
            self.page.click("#wfIndietro")
            self.page.wait_for_selector(f"[data-wfedit='{salvato_id}']", timeout=8000)
            self.page.click(f"[data-wfedit='{salvato_id}']")
            self.page.wait_for_selector("#wfBudget", timeout=8000)
            self.assertEqual(self.page.input_value("#wfBudget"), "1.5")
        finally:
            self.page.unroute("**/api/state")
            if salvato_id:
                self.call("DELETE", f"/api/workflows/{salvato_id}")

    # -- Raggiungibilita' di ogni pagina (T-107a, RFC-023 §3.1, T-073) --------

    def test_T107_ogni_pagina_e_raggiungibile_a_due_risoluzioni_con_spazio_aperto_e_ridotto(
        self,
    ):
        """Per OGNI superficie di `/api/surfaces` (ruolo proprietario), a
        1366x768 e 1920x1080, con lo spazio di lavoro aperto e ridotto: nessun
        errore JS, testata col titolo giusto, nessun controllo tagliato fuori
        dal viewport o di area zero, nessun controllo coperto da un altro nel
        suo centro (limitato alla parte visibile dell'area pagina). Una sola
        pagina del browser; i difetti si raccolgono tutti e si riportano
        insieme, cosi' un solo giro li mostra tutti."""
        status, corpo = self.call("GET", "/api/surfaces")
        self.assertEqual(status, 200, corpo)
        superfici = [
            (sup["id"], sup["title"])
            for sez in corpo["sections"]
            for sup in sez["surfaces"]
        ]
        self.assertGreaterEqual(
            len(superfici), 52, "il proprietario deve vedere tutte le pagine"
        )
        difetti: list[str] = []
        try:
            for larghezza, altezza in ((1366, 768), (1920, 1080)):
                self.page.set_viewport_size({"width": larghezza, "height": altezza})
                for spazio in ("aperto", "ridotto"):
                    self._apri()
                    self.page.evaluate("localStorage.removeItem('hub.workspace')")
                    self.page.wait_for_selector("#workspace", timeout=8000)
                    if spazio == "ridotto":
                        if self.page.is_visible("#wsRiduci"):
                            self.page.click("#wsRiduci")
                        self.page.wait_for_selector("#workspace.ridotto", timeout=8000)
                    else:
                        if self.page.is_visible("#wsEspandi"):
                            self.page.click("#wsEspandi")
                        self.page.wait_for_selector(
                            "#workspace:not(.ridotto)", timeout=8000
                        )
                    for pid, titolo in superfici:
                        sez, pag = pid.split("/")
                        dove = f"{larghezza}x{altezza} spazio {spazio} {pid}"
                        errori_prima = len(self.page_errors)
                        self.page.evaluate(f"vai({sez!r}, {pag!r})")
                        contenitore, _tipo = self._contenitore(pid)
                        self.page.wait_for_function(
                            "(sel) => { const el = document.querySelector(sel);"
                            " if (!el) return false; const r = el.getBoundingClientRect();"
                            " return r.height > 40 && (el.innerText || '').trim().length > 0; }",
                            arg=contenitore,
                            timeout=8000,
                        )
                        self.page.evaluate(_JS_QUIETE)
                        for nuovo in self.page_errors[errori_prima:]:
                            difetti.append(f"{dove}: errore JS: {nuovo}")
                        for problema in self.page.evaluate(
                            _JS_RAGGIUNGIBILITA, {"id": pid, "titolo": titolo}
                        ):
                            difetti.append(f"{dove}: {problema}")
        finally:
            self.page.set_viewport_size({"width": 1440, "height": 900})
            self.page.evaluate("localStorage.removeItem('hub.workspace')")
        self.assertEqual(difetti, [], "\n" + "\n".join(difetti))

    # -- Stati UI delle pagine non ridisegnate (Step 466, T-073 residuo) ------

    def _s466_titoli(self) -> dict[str, str]:
        status, corpo = self.call("GET", "/api/surfaces")
        self.assertEqual(status, 200, corpo)
        return {
            s["id"]: s["title"] for sez in corpo["sections"] for s in sez["surfaces"]
        }

    @staticmethod
    def _s466_svuota(valore):
        """Stessa forma della risposta vera, ma senza dati: liste vuote e contatori a zero."""
        if isinstance(valore, dict):
            return {k: TestGuscioNelBrowser._s466_svuota(v) for k, v in valore.items()}
        if isinstance(valore, list):
            return []
        if isinstance(valore, bool):
            return valore
        if isinstance(valore, (int, float)):
            return 0
        return valore

    def _s466_controlla_pagina(self, pid, dove, errori_prima):
        """Pagina leggibile, senza errori JS e senza controlli tagliati o coperti."""
        contenitore, _tipo = self._contenitore(pid)
        testo = self.page.inner_text(contenitore)
        difetti = [f"errore JS: {e}" for e in self.page_errors[errori_prima:]]
        difetti += self.page.evaluate(
            _JS_RAGGIUNGIBILITA, {"id": pid, "titolo": self._s466_titoli()[pid]}
        )
        self.assertEqual(difetti, [], f"{dove}: " + "; ".join(difetti))
        return testo

    # Messaggi con cui Playwright segnala una rotta/pagina ormai non piu' utilizzabile:
    # sono l'unico caso in cui un gestore puo' ignorare l'errore (corsa con la
    # navigazione o con il cleanup); qualsiasi altro errore viene registrato e fa
    # fallire la prova in `_s466_verifica`, mai trasportato in una chiamata
    # successiva.
    _S466_ROTTA_CHIUSA = re.compile(
        r"already handled|has been closed|Target closed|Target page, context or browser"
        r"|Request context disposed|Navigation .* interrupted|Frame was detached",
        re.IGNORECASE,
    )

    def _s466_tollera(self, gestore):
        """Avvolge un gestore di rotta: ignora solo «gia' gestita / pagina chiusa»."""

        def avvolto(route):
            try:
                gestore(route)
            except PlaywrightError as errore:
                if not self._S466_ROTTA_CHIUSA.search(str(errore)):
                    self._s466_errori_rotte.append(repr(errore))

        return avvolto

    def _s466_rotta(self, endpoint, gestore):
        self.page.route("**" + endpoint + "*", self._s466_tollera(gestore))

    def _s466_rilascia(self, tenute):
        """Rilascia (una sola volta) le richieste trattenute, tollerando le gia' chiuse."""
        while tenute:
            try:
                tenute.pop().continue_()
            except PlaywrightError as errore:
                if not self._S466_ROTTA_CHIUSA.search(str(errore)):
                    self._s466_errori_rotte.append(repr(errore))

    def _s466_quieta(self, tenute):
        """Pagina quieta e nessuna rotta viva: navigazione a about:blank (chiude le
        richieste in volo e ferma il polling), poi unroute_all in modalita' `wait` che
        attende i gestori ancora in esecuzione (errori gia' assorbiti dal wrapper)."""
        prima = len(self.page_errors)
        try:
            self.page.goto("about:blank", wait_until="domcontentloaded", timeout=10000)
        except PlaywrightError as errore:
            if not self._S466_ROTTA_CHIUSA.search(str(errore)):
                self._s466_errori_rotte.append(repr(errore))
        # L'init script del contesto (sessionStorage) non puo' girare su about:blank
        # (origine opaca): quel solo errore, generato dal nostro stesso spostamento,
        # non e' un difetto dell'app e non deve sporcare il controllo di
        # sessione.
        self.page_errors[prima:] = [
            e
            for e in self.page_errors[prima:]
            if "Access is denied for this document" not in e
        ]
        self._s466_rilascia(tenute)
        self.page.unroute_all(behavior="wait")

    def _s466_verifica(self, pid, stato, voce, eps):
        sezione, pagina = pid.split("/")
        dove = f"{pid} [{stato}]"
        messaggi: list[str] = []

        def dialogo(d):
            messaggi.append(d.message)
            _dismiss_dialog(d)

        tenute: list = []
        self._s466_errori_rotte = []
        # ogni prova parte da rotte pulite
        self.page.unroute_all(behavior="wait")
        self.page.on("dialog", dialogo)
        try:
            self._apri()
            contenitore, _tipo = self._contenitore(pid)
            errori_prima = len(self.page_errors)
            if stato == "carica":
                for ep in eps:
                    self._s466_rotta(ep, lambda r: tenute.append(r))
            elif stato == "vuoto" and voce[0] == "svuota":

                def svuotata(route):
                    try:
                        risposta = route.fetch(timeout=10000)
                    except PlaywrightError as errore:
                        if self._S466_ROTTA_CHIUSA.search(str(errore)):
                            return
                        self._s466_errori_rotte.append(repr(errore))
                        route.abort()
                        return
                    try:
                        corpo = json.dumps(self._s466_svuota(risposta.json()))
                    except ValueError:
                        corpo = risposta.text()
                    route.fulfill(response=risposta, body=corpo)

                for ep in eps:
                    self._s466_rotta(ep, svuotata)
            elif stato in ("errore", "permesso"):
                codice = 500 if stato == "errore" else 403
                corpo_err = json.dumps({"error": voce[1]})
                for ep in eps:
                    self._s466_rotta(
                        ep,
                        lambda r: r.fulfill(
                            status=codice,
                            content_type="application/json",
                            body=corpo_err,
                        ),
                    )
            elif stato == "offline":
                for ep in eps:
                    self._s466_rotta(ep, lambda r: r.abort())
            elif stato == "vuoto" and voce[0] == "stato":
                self.page.evaluate("state.agents = []; state.rooms = []; renderSide()")
            self.page.evaluate(f"vai({sezione!r}, {pagina!r})")
            if stato == "carica":
                self.page.wait_for_timeout(500)
                testo = self.page.inner_text(contenitore)
                self.assertRegex(testo, "(?i)" + voce, f"{dove}: {testo!r}")
                self.assertEqual(
                    len(tenute) > 0, True, f"{dove}: nessuna richiesta trattenuta"
                )
                self.assertEqual(self.page_errors[errori_prima:], [])
                self._s466_rilascia(tenute)
                self.page.evaluate(_JS_QUIETE)
                testo = self._s466_controlla_pagina(pid, dove, errori_prima)
                self.assertGreater(
                    len(testo.strip()), 20, f"{dove}: dopo il caricamento e' vuota"
                )
                return
            self.page.evaluate(_JS_QUIETE)
            testo = self._s466_controlla_pagina(pid, dove, errori_prima)
            self.assertGreater(
                len(testo.strip()), 20, f"{dove}: pagina vuota {testo!r}"
            )
            if stato == "vuoto":
                if voce[1]:
                    self.assertRegex(testo, voce[1], f"{dove}: manca lo stato vuoto")
                self.assertNotIn("undefined", testo, dove)
                return
            # errore / offline / permesso: il motivo si legge nella pagina o
            # nell'avviso.
            atteso = voce[1]
            if stato == "offline":
                # Step 466-fix: l'errore di rete non apre MAI un dialog nativo; il
                # motivo sta nella pagina o nella regione di avviso #avvisi.
                self.assertEqual(messaggi, [], f"{dove}: dialog nativo aperto {
                        messaggi!r}")
                testo = testo + "\n" + self.page.inner_text("#avvisi")
                self.assertRegex(testo, atteso, f"{dove}: il motivo non e' mostrato ({
                        atteso!r})")
            else:
                self.assertTrue(
                    re.search(atteso, testo)
                    or any(re.search(atteso, m) for m in messaggi),
                    f"{dove}: il motivo non e' mostrato ({
                        atteso!r}); avvisi {
                        messaggi!r}",
                )
            self.assertNotIn("undefined", testo, dove)
        finally:
            self.page.remove_listener("dialog", dialogo)
            self._s466_quieta(tenute)
            if sys.exc_info()[0] is None:  # non mascherare un'asserzione gia' fallita
                self.assertEqual(
                    self._s466_errori_rotte, [], f"{dove}: errori nei gestori di rotta"
                )

    def _s466_bundle_senza_permesso(self):
        """controllo/bundle dichiara lo stato «nessun permesso» (rotta di esportazione 403)."""
        division = f"browser-bundle-{uuid_module.uuid4().hex[:8]}"
        golden = self._golden_file_reale(f"tmp_golden_{division}.jsonl")
        self._apri_bundle()
        errori_prima = len(self.page_errors)
        self._compila_form_bundle(division, golden)
        self.page.click("#bnPreview")
        self.page.wait_for_selector("text=hash:", timeout=8000)
        self.page.route(
            "**/api/division-bundles/*/export",
            lambda r: r.fulfill(
                status=403,
                content_type="application/json",
                body=json.dumps(
                    {"error": "solo il proprietario puo' esportare un bundle"}
                ),
            ),
        )
        try:
            self.page.click("#bnApprove")
            self.page.wait_for_selector("text=Nessun permesso", timeout=8000)
            testo = self._s466_controlla_pagina(
                "controllo/bundle",
                "controllo/bundle [permesso: esportazione]",
                errori_prima,
            )
            self.assertIn("solo il proprietario", testo)
            self.assertTrue(self.page.is_disabled("#bnApprove"))
        finally:
            self.page.unroute_all()

    def test_S466_le_45_pagine_non_ridisegnate_hanno_ogni_stato_provato_o_motivato(
        self,
    ):
        attese = {s["id"] for s in surfaces.surfaces()} - _S466_RIDISEGNATE
        self.assertEqual(set(STATI_466), attese)
        self.assertEqual(len(attese), 45)
        for pid, spec in STATI_466.items():
            for stato in _S466_STATI:
                voce = spec[stato]
                if isinstance(voce, Nota):
                    self.assertGreater(
                        len(voce.strip()), 15, f"{pid} [{stato}]: motivo troppo corto"
                    )
                else:
                    self.assertTrue(voce, f"{pid} [{stato}]")
            # senza richieste al server non c'e' nulla da far fallire: e' un errore
            # dichiararlo provato.
            if not spec["eps"]:
                for stato in ("carica", "errore", "offline", "permesso"):
                    self.assertIsInstance(spec[stato], Nota, f"{pid} [{stato}]")


def _s466_crea_prova(pid):
    def prova(self):
        spec = STATI_466[pid]
        for stato in _S466_STATI:
            voce = spec[stato]
            if isinstance(voce, Nota):
                continue  # verificata da test_S466_le_45_pagine_...
            with self.subTest(pagina=pid, stato=stato):
                self._s466_verifica(pid, stato, voce, spec["eps"])
        if pid == "controllo/bundle":
            with self.subTest(pagina=pid, stato="permesso (esportazione)"):
                self._s466_bundle_senza_permesso()

    prova.__name__ = "test_S466_" + pid.replace("/", "_")
    prova.__doc__ = f"Step 466: stati UI di {pid} (vedi STATI_466)."
    return prova


for _pid in STATI_466:
    _prova = _s466_crea_prova(_pid)
    setattr(TestGuscioNelBrowser, _prova.__name__, _prova)


if __name__ == "__main__":
    unittest.main(verbosity=2)
