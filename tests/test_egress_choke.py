"""Test AST del punto unico d'uscita (spec progetti 7.4, criterio 28; tappa PG0b-1).

Usa la stessa scansione dell'inventario (`tests/scansione_uscite.py`, costante
`PRIMITIVE`, alias degli import risolti) e fa tre controlli:
1. ogni riga (file, funzione, primitiva) della scansione sta in
   `tests/uscite_approvate.json`, e ogni voce del file ha ancora la sua riga;
2. ogni invio «coperto con contenuto» (voci A1-A7, B1, B2, B5-B7) sta in una
   funzione che chiama `egress.outbound`, oppure nella mappa invio -> funzione che
   filtra, oppure fra le funzioni esenti col motivo; `DA_CUCIRE` elenca le funzioni
   non ancora cucite (le cuce PG0b-2) e puo' solo calare. Le chiamate da un altro
   modulo a un wrapper che affida il filtro ai chiamanti (in MAPPA rimanda a un
   altro file, oggi `safe_http.post`) contano come invii del chiamante;
3. ogni import, anche dentro una funzione, e' della libreria standard, del progetto
   o di `pyproject.toml` (salvo `FUORI_PYPROJECT`, che puo' solo calare).
Controllo di se stesso: `tests/fakes/egress_bypass.py` (mai eseguito) ha una riga
per ogni forma di aggiramento, e il test deve segnalarle tutte.

Limiti dichiarati: `filtra` guarda solo che la funzione (o una annidata o una che
la contiene) chiami `egress.outbound` da qualche parte, non che il valore filtrato
sia proprio quello che parte; il test di contratto (`tests/contracts/
test_egress_contract.py`) usa un trasporto finto e la voce e' solo un'etichetta.
La prova sulle uscite vere (criterio 28) resta a PG0b-2b.
"""

import json
import re
import sys
from pathlib import Path

from tests import scansione_uscite as su

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10: tomli sta fra le dipendenze di sviluppo
    import tomli as tomllib

QUI = Path(__file__).resolve().parent
RADICE = QUI.parent
PACCHETTO = RADICE / "ryzhuk_os"
APPROVATE = QUI / "uscite_approvate.json"
BYPASS = QUI / "fakes" / "egress_bypass.py"
OUTBOUND = "ryzhuk_os.egress.outbound"

COLONNE = ("coperta", "nuova", "solo locale")
# Righe che mandano o eseguono; gli import e gli usi indiretti si controllano dove nasce l'invio
TIPI_INVIO = ("chiamata", "riferimento", "metodo su processo")
CON_CONTENUTO = {"A1", "A2", "A3", "A4", "A5", "A6", "A7", "B1", "B2", "B5", "B6", "B7"}
ESENTI_VOCE = {
    "A8": "prompt fissi di valutazione verso Ollama locale",
    "A9": "prompt fissi del banco «golden» verso Ollama locale",
    "B3": "risposta a una chiamata in ingresso (server MCP)",
    "B4": "solo 127.0.0.1, processo dell'assistente",
    "B8": "solo nomi e tempi degli span",
    "B9": "messaggio A2A avviato solo dalla CLI del capo",
    "B10": "comandi di shell degli agenti: gate e recinto, limite dichiarato",
    "B11": "terminale degli agenti: PTY con gate, limite dichiarato",
    "B12": "SendInput del desktop: permessi mouse e tastiera, limite dichiarato",
    "B13": "OAuth verso il token_endpoint dell'issuer, avviato dal capo",
    "C": "sole letture, nessun contenuto nostro esce",
    "D": "modulo senza chiamanti in produzione",
    "E": "processo locale senza rete propria",
    "esente": "esente per la tabella di confronto",
}
# Invio -> funzioni dello stesso file che filtrano il corpo prima di passarlo all'invio
MAPPA = {
    ("providers.py", "_open"): ("run", "ollama_quick_test"),
    ("providers.py", "_terminal"): ("run",),
    ("providers.py", "_browser"): ("run",),
    ("providers.py", "_litellm"): ("run",),
    ("connectors.py", "Connector.start"): ("Connector._send",),
    ("safe_http.py", "post"): ("events.py:_send",),
}
ESENTI_FUNZIONE = {
    ("desktop.py", "_capture_win"): "legge lo schermo: l'immagine esce da A1, gia' filtrata",
    ("desktop.py", "_capture_powershell"): "legge lo schermo: l'immagine esce da A1",
    ("connectors.py", "Connector.__init__"): "annotazione di tipo `subprocess.Popen`, nessun invio",
}
# Funzioni che mandano contenuto senza ancora `egress.outbound`: le cuce PG0b-2.
# L'elenco puo' solo calare: una funzione cucita va tolta da qui.
DA_CUCIRE = {
    ("providers.py", "run"),
    ("providers.py", "ollama_quick_test"),
    ("completion.py", "fim_suggestions"),
    ("embeddings.py", "openai_embedder.embed"),
    ("embeddings.py", "ollama_embedder.embed"),
    ("connectors.py", "Connector._send"),
    ("connectors.py", "HttpConnector._request"),
    ("channels.py", "Telegram._call"),
    ("alerts.py", "_webhook.send"),
    ("alerts.py", "_ntfy.send"),
    ("alerts.py", "_pushover.send"),
    ("alerts.py", "_email.send"),
    ("events.py", "_send"),
}
# Nome dell'import -> distribuzione di pyproject, quando differiscono
DISTRIBUZIONE = {"winpty": "pywinpty"}
# Librerie importate oggi e fuori da pyproject, col motivo. Puo' solo calare.
FUORI_PYPROJECT = {
    "PIL": "lettura di immagini (`parsers.py`), facoltativa, gia' presente",
    "docx": "lettura di documenti (`parsers.py`), facoltativa, gia' presente",
    "pypdf": "lettura di PDF (`parsers.py`), facoltativa, gia' presente",
    "pytesseract": "testo dalle immagini (`parsers.py`), facoltativa, gia' presente",
    "paramiko": "`remote_adapters.py`, senza chiamanti in produzione (D)",
    "psycopg": "`cloud_bridge.py`, senza chiamanti in produzione (D)",
    "redis": "`cloud_bridge.py`, senza chiamanti in produzione (D)",
    "peft": "addestramento locale (`model_lab`, `real_training`), facoltativo",
    "torch": "addestramento locale (`model_lab`, `real_training`), facoltativo",
    "transformers": "addestramento locale (`model_lab`), facoltativo",
    "win32com": "SAPI locale di `tts.py`/`stt.py` (limite 11)",
    "pythoncom": "SAPI locale di `tts.py`/`stt.py` (limite 11)",
}


def _file(rel):
    return rel.replace("ryzhuk_os/", "", 1)


def _norm(nome):
    return re.sub(r"[-_.]+", "_", nome).lower()


def _scansione():
    rows, errors, interne, imports = su.analizza(str(PACCHETTO))
    assert not errors, errors
    return rows, interne, imports


def _approvate():
    voci = json.loads(APPROVATE.read_text(encoding="utf-8"))
    out = {}
    for v in voci:
        chiave = (v["file"], v["funzione"], v["primitiva"])
        assert chiave not in out, "voce doppia: %s" % (chiave,)
        out[chiave] = v
    return out


def _cucite(interne):
    """(file, funzione) che chiamano `egress.outbound`."""
    return {(_file(rel), fn) for rel, _, _, nome, fn in interne if nome == OUTBOUND}


def filtra(cucite, file, fn):
    """La funzione, una funzione annidata in essa o una che la contiene chiama `outbound`."""
    for f, where in cucite:
        if f != file:
            continue
        if where == fn or where.startswith(fn + ".") or fn.startswith(where + "."):
            return True
    return False


def righe_non_approvate(rows, approvate):
    return [
        "%s:%d %s in %s: manca in uscite_approvate.json" % (r[0], r[1], r[2], r[3])
        for r in rows
        if (_file(r[0]), r[3], r[2]) not in approvate
    ]


def _wrapper_file(w):
    """`ryzhuk_os.safe_http.post` -> (`safe_http.py`, `post`)."""
    mod, nome = w.rsplit(".", 1)
    return _file(mod.replace(".", "/") + ".py"), nome


def affida_ai_chiamanti(w):
    """Il wrapper non filtra da se': in MAPPA il suo invio rimanda a un altro file."""
    file, nome = _wrapper_file(w)
    return any(
        f == file and (k == nome or k.startswith(nome + ".")) and any(":" in b for b in bers)
        for (f, k), bers in MAPPA.items()
    )


def invii_da_controllare(rows, voce_di):
    """Righe d'invio di una voce con contenuto: (file, funzione, riga).

    Una riga «indiretta» (chiamata da un altro modulo a un wrapper pubblico) conta
    come invio del chiamante quando il wrapper affida il filtro ai chiamanti
    (`affida_ai_chiamanti`): un chiamante nuovo non in MAPPA deve filtrare da se'.
    """
    out = []
    for r in rows:
        if r[4] == "indiretta":
            if not affida_ai_chiamanti(r[2]):
                continue
        elif r[4] not in TIPI_INVIO:
            continue
        if voce_di(r) in CON_CONTENUTO:
            out.append((_file(r[0]), r[3], r[1]))
    return out


def _bersaglio(file, nome):
    return tuple(nome.split(":", 1)) if ":" in nome else (file, nome)


def invii_non_cuciti(invii, cucite, da_cucire):
    """Problemi del controllo (2) e funzioni di `DA_CUCIRE` ancora richieste."""
    problemi, richieste = [], set()
    for file, fn, riga in invii:
        if (file, fn) in ESENTI_FUNZIONE:
            continue
        bersagli = [_bersaglio(file, b) for b in MAPPA.get((file, fn), ())] or [(file, fn)]
        for b in bersagli:
            if filtra(cucite, *b):
                continue
            if b in da_cucire:
                richieste.add(b)
                continue
            problemi.append(
                "%s:%d in %s: invio con contenuto senza egress.outbound in %s:%s"
                % (file, riga, fn, b[0], b[1])
            )
    return problemi, richieste


def _distribuzioni():
    progetto = tomllib.loads((RADICE / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    voci = list(progetto.get("dependencies") or [])
    for gruppo in (progetto.get("optional-dependencies") or {}).values():
        voci.extend(gruppo)
    return {_norm(re.split(r"[\s\[<>=!~;]", v.strip(), maxsplit=1)[0]) for v in voci if v.strip()}


def import_estranei(imports, distribuzioni, fuori):
    out = []
    for rel, riga, modulo, fn in imports:
        top = modulo.split(".")[0]
        if not top or top in sys.stdlib_module_names or top in ("ryzhuk_os", "tests"):
            continue
        if _norm(DISTRIBUZIONE.get(top, top)) in distribuzioni or top in fuori:
            continue
        out.append("%s:%d %s in %s: libreria fuori da pyproject.toml" % (rel, riga, top, fn))
    return out


def test_ogni_riga_della_scansione_e_approvata():
    rows, _, _ = _scansione()
    approvate = _approvate()
    problemi = righe_non_approvate(rows, approvate)
    presenti = {(_file(r[0]), r[3], r[2]) for r in rows}
    problemi += [
        "voce senza riga nella scansione: %s" % (k,) for k in approvate if k not in presenti
    ]
    for k, v in approvate.items():
        if v["colonna"] not in COLONNE or not v["motivo"]:
            problemi.append("voce senza colonna o motivo: %s" % (k,))
        elif v["colonna"] != "solo locale" and v["voce"] not in CON_CONTENUTO | set(ESENTI_VOCE):
            problemi.append("voce sconosciuta %r: %s" % (v["voce"], k))
    assert not problemi, "\n".join(problemi)


def test_invii_con_contenuto_passano_da_egress():
    rows, interne, _ = _scansione()
    approvate = _approvate()

    def voce_di(r):
        return approvate[(_file(r[0]), r[3], r[2])]["voce"]

    invii = invii_da_controllare(rows, voce_di)
    cucite = _cucite(interne)
    problemi, richieste = invii_non_cuciti(invii, cucite, DA_CUCIRE)
    problemi += [
        "%s:%s e' gia' cucita: toglila da DA_CUCIRE" % k for k in DA_CUCIRE if filtra(cucite, *k)
    ]
    problemi += [
        "%s:%s non e' piu' richiesta: toglila da DA_CUCIRE" % k
        for k in DA_CUCIRE - richieste
        if not filtra(cucite, *k)
    ]
    con_invio = {(f, fn) for f, fn, _ in invii}
    problemi += ["chiave vecchia in MAPPA: %s:%s" % k for k in MAPPA if k not in con_invio]
    problemi += [
        "chiave vecchia in ESENTI_FUNZIONE: %s:%s" % k
        for k in ESENTI_FUNZIONE
        if k not in con_invio
    ]
    assert not problemi, "\n".join(problemi)


def test_nessuna_libreria_fuori_elenco():
    _, _, imports = _scansione()
    problemi = import_estranei(imports, _distribuzioni(), FUORI_PYPROJECT)
    usate = {m.split(".")[0] for _, _, m, _ in imports}
    problemi += [
        "%s non e' piu' importata: toglila da FUORI_PYPROJECT" % k
        for k in FUORI_PYPROJECT
        if k not in usate
    ]
    assert not problemi, "\n".join(problemi)


def _bypass():
    s = su.scan_file(str(BYPASS), "tests/fakes/egress_bypass.py", "tests.fakes.egress_bypass")
    righe = BYPASS.read_text(encoding="utf-8").splitlines()
    marcate = {i for i, t in enumerate(righe, 1) if t.rstrip().endswith("# aggiramento")}
    importi = {i for i, t in enumerate(righe, 1) if t.rstrip().endswith("# import estraneo")}
    pulite = {i for i, t in enumerate(righe, 1) if t.rstrip().endswith("# cucita")}
    interne = [(s.path, s.modname) + i for i in s.interne]
    imports = [(s.path,) + i for i in s.imports]
    # le chiamate del file finto ai wrapper veri del pacchetto sono righe «indiretta»
    vere, interne_vere, _ = _scansione()
    rows = s.rows + su.righe_indirette(interne, su.wrapper_pubblici(vere, interne_vere))
    return rows, interne, imports, marcate, importi, pulite


def _righe_citate(problemi):
    return {int(m) for p in problemi for m in re.findall(r"egress_bypass\.py:(\d+)", p)}


def test_ogni_aggiramento_e_segnalato():
    rows, interne, imports, marcate, importi, pulite = _bypass()
    assert len(marcate) >= 9 and importi and pulite
    assert marcate <= _righe_citate(righe_non_approvate(rows, {}))

    invii = invii_da_controllare(rows, lambda r: "A1")
    problemi, _ = invii_non_cuciti(invii, _cucite(interne), set())
    citate = {riga for f, fn, riga in invii for p in problemi if ":%d in %s:" % (riga, fn) in p}
    assert marcate <= citate, sorted(marcate - citate)
    assert not citate & pulite, "un invio filtrato e' stato segnalato"

    estranei = import_estranei(imports, _distribuzioni(), FUORI_PYPROJECT)
    assert importi <= _righe_citate(estranei), estranei
