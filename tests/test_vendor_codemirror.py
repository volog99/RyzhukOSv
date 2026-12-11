"""S15a: il bundle CodeMirror vendorizzato ha la vista di fusione e una ricetta scritta."""

from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
VENDOR = ROOT / "ryzhuk_os" / "web" / "vendor" / "codemirror"
BUNDLE = VENDOR / "cm6.bundle.js"

# Nomi che index.html usa gia' attraverso window.CM6.
IN_USO = {"EditorState", "EditorView", "basicSetup", "keymap", "languageFor", "oneDark"}
# Vista di fusione (affiancata e in linea) e comandi sui blocchi per S15b.
FUSIONE = {
    "MergeView",
    "unifiedMergeView",
    "getChunks",
    "getOriginalDoc",
    "acceptChunk",
    "rejectChunk",
    "goToNextChunk",
    "goToPreviousChunk",
}
ESTENSIONI = (
    "py js mjs cjs ts jsx tsx css html htm json md markdown go rs rb sh bash zsh "
    "java c h cpp cc hpp cs toml yaml yml"
).split()

# Carica il modulo vero: due copie di @codemirror/state fanno fallire EditorState.create.
PROVA_NODE = """
const source = require('fs').readFileSync(process.argv[1], 'utf8');
const url = 'data:text/javascript;base64,' + Buffer.from(source).toString('base64');
import(url).then((CM) => {
  for (const ext of process.argv[2].split(',')) {
    const lang = CM.languageFor('cartella/prova.' + ext);
    if (Array.isArray(lang)) throw new Error('linguaggio assente: ' + ext);
    CM.EditorState.create({ doc: 'x', extensions: [CM.basicSetup, CM.oneDark, lang] });
  }
  for (const vuoto of ['', null, undefined, 'senza-estensione']) {
    if (CM.languageFor(vuoto).length !== 0) throw new Error('atteso nessun linguaggio');
  }
  const state = CM.EditorState.create({
    doc: 'uno\\ndue nuovo\\n',
    extensions: [CM.basicSetup, CM.unifiedMergeView({ original: 'uno\\ndue\\n' })],
  });
  const blocchi = CM.getChunks(state).chunks.length;
  if (blocchi !== 1) throw new Error('blocchi di fusione: ' + blocchi);
  if (CM.getOriginalDoc(state).toString() !== 'uno\\ndue\\n') throw new Error('originale');
  process.stdout.write('ok');
}).catch((err) => { process.stderr.write(String(err.message)); process.exit(1); });
"""


def _esportati() -> set[str]:
    coda = re.search(r"export\{([^}]*)\};?\s*$", BUNDLE.read_text(encoding="utf-8"))
    assert coda, "il bundle deve chiudersi con un export"
    return {voce.split(" as ")[-1].strip() for voce in coda.group(1).split(",")}


def test_il_bundle_espone_cio_che_la_plancia_usa_gia():
    pagina = (ROOT / "ryzhuk_os" / "web" / "index.html").read_text(encoding="utf-8")
    usati = set(re.findall(r"window\.CM6\.(\w+)", pagina))
    assert usati <= IN_USO
    assert IN_USO <= _esportati()


def test_il_bundle_espone_la_vista_di_fusione():
    assert FUSIONE <= _esportati()


def test_il_bundle_non_importa_nulla_da_fuori():
    testo = BUNDLE.read_text(encoding="utf-8")
    assert not re.search(r"\bfrom\s*[\"'](?:@codemirror|@lezer|codemirror|https?:)", testo)


@pytest.mark.skipif(shutil.which("node") is None, reason="node non installato")
def test_il_bundle_si_carica_e_calcola_i_blocchi():
    esito = subprocess.run(
        [shutil.which("node"), "-e", PROVA_NODE, str(BUNDLE), ",".join(ESTENSIONI)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert esito.returncode == 0, esito.stderr
    assert esito.stdout == "ok"


def test_licenza_e_provenienza_accompagnano_il_bundle():
    licenza = (VENDOR / "LICENSE").read_text(encoding="utf-8")
    assert "Permission is hereby granted, free of charge" in licenza
    assert "Marijn Haverbeke" in licenza
    ricetta = (VENDOR / "PROVENANCE.txt").read_text(encoding="utf-8")
    assert "@codemirror/merge@6.13.0" in ricetta
    assert "esbuild@" in ricetta
    atteso = re.search(r"sha256:\s*([0-9a-f]{64})", ricetta)
    assert atteso, "PROVENANCE.txt deve dichiarare lo sha256 del bundle"
    assert hashlib.sha256(BUNDLE.read_bytes()).hexdigest() == atteso.group(1)


def test_la_riga_e_nelle_note_di_terze_parti():
    note = (ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    assert re.search(r"\|[^\n|]*@codemirror/merge[^\n|]*\| 6\.13\.0 \| MIT \|", note)
