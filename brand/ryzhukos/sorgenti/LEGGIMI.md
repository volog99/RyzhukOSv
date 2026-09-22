# Sorgenti del marchio

Gli script che generano tutti i file del marchio RyzhukOS. Servono solo per
rifare o modificare il logo: il programma non li usa.

    python genera.py   # logo statico, icone, favicon, PNG  -> out/
    python cinema.py   # versioni animate                   -> out/animati/
    python video.py    # video MP4 delle animazioni         -> out/animati/

Richiedono: `fonttools`, `uharfbuzz`, `playwright` (per PNG e video), `ffmpeg`
(per i video) e i file del carattere Space Grotesk (Bold e Medium) in
`/tmp/font/` — il percorso si cambia in cima a `testo.py`.
