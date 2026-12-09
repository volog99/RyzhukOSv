## Cosa cambia
- Causa di «il file è cambiato» su Windows: `selfedit.py` leggeva con `read_text` (CRLF -> `\n`) e calcolava l'impronta sul testo, mentre `files.write`/`NativeEditor` confrontano lo sha256 dei byte su disco. Con CRLF le due impronte non coincidono mai. `_lock` e mtime non c'entrano.
- Correzione minima in `selfedit.py`: `_text` legge i byte e normalizza; `_disk` rimette i CRLF se il file li usa, così impronta e scrittura tornano e il file mantiene i suoi fine riga.
- `test_native_edit_routes`: il fixture usava `write_text` (CRLF su Windows) ma il test salva `before\n`: ora `write_bytes`.
- Nuovo test su file CRLF in `TestSelfEdit`.
- Tolte le 10 righe `windows` (selfedit, collisioni, rotte) da `scripts/tests_baseline.txt`; restano le 8 di Weave.

## Deviazioni dallo spec
Nessuna. Nessun codice copiato da Aider (non serviva): `THIRD_PARTY_NOTICES.md` intatto. File con fine riga misti: vengono normalizzati, il confronto d'impronta fallisce in modo sicuro (nessuna sovrascrittura).

## Errori nuovi
`docs/ottimizzazione/errori-s04.md` #1 (impronta su testo normalizzato invece che sui byte).

## Registro (testo pronto per il piano)
S04 - fatta: selfedit con CRLF su Windows (impronta sui byte), 10 righe `windows` tolte dalla baseline. Locale Windows: 43 passed, 1 skipped.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
