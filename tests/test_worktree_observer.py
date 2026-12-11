"""S15b, criterio 16: `edit.live` da due fonti (hook di NativeEditor e osservatore del worktree).

Orologio finto: l'osservatore guarda il disco solo quando `tick` trova passati 300 ms.
Niente rete, niente programmi veri.
"""

from __future__ import annotations

import threading
from pathlib import Path

import pytest

from ryzhuk_os.event_buffer import squad_event_problems
from ryzhuk_os.native_edit import STATE_DIR, NativeEditor, digest
from ryzhuk_os.worktree_observer import LiveEditFeed, WorktreeObserver


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def root(tmp_path: Path) -> Path:
    (tmp_path / "app.py").write_text("uno\n", encoding="utf-8")
    return tmp_path


def _feed(events: list) -> LiveEditFeed:
    return LiveEditFeed(events.append, squad_id="squadra-1")


def _apply(editor: NativeEditor, path: str, text: str) -> None:
    old = (editor.root / path).read_bytes() if (editor.root / path).exists() else None
    proposal = editor.propose_write(
        work_order_id="wo-1",
        agent_id="agente-1",
        path=path,
        text=text,
        expected_sha256=digest(old),
    )
    editor.apply(proposal, authorize=lambda _p: True)


def test_hook_nativo_pubblica_edit_live_valido(root):
    events: list = []
    feed = _feed(events)
    editor = NativeEditor(root, on_write=feed.native)
    _apply(editor, "app.py", "due\n")
    assert len(events) == 1
    event = events[0]
    assert squad_event_problems(event) == []
    assert (event["kind"], event["source"], event["path"], event["seq"]) == (
        "edit.live",
        "native",
        "app.py",
        0,
    )
    assert event["agent_id"] == "agente-1"
    assert "-uno" in event["diff"] and "+due" in event["diff"]


def test_hook_che_fallisce_non_rompe_la_modifica(root):
    def broken(*_args, **_kwargs):
        raise RuntimeError("plancia giu'")

    editor = NativeEditor(root, on_write=broken)
    _apply(editor, "app.py", "due\n")
    assert (root / "app.py").read_text(encoding="utf-8") == "due\n"


def test_osservatore_entro_un_secondo_con_orologio_finto(root):
    events: list = []
    clock = FakeClock()
    observer = WorktreeObserver(root, _feed(events).watcher, clock=clock)
    assert observer.tick() == []  # prima scansione: solo la base
    (root / "app.py").write_text("tre\n", encoding="utf-8")
    start = clock.now
    while not events and clock.now - start <= 1.0:
        clock.now += 0.05
        observer.tick()
    assert events, "nessun edit.live entro 1 s"
    assert clock.now - start <= 1.0
    event = events[0]
    assert squad_event_problems(event) == []
    assert (event["source"], event["path"]) == ("watcher", "app.py")
    assert "+tre" in event["diff"]


def test_osservatore_non_guarda_prima_di_300_ms(root):
    clock = FakeClock()
    observer = WorktreeObserver(root, lambda **_kw: None, clock=clock)
    observer.tick()
    clock.now += 0.29
    assert observer.tick() is None  # troppo presto: nessuna scansione
    clock.now += 0.02
    assert observer.tick() == []


def test_due_fonti_entro_un_secondo_e_seq_crescente(root):
    events: list = []
    clock = FakeClock()
    feed = _feed(events)
    observer = WorktreeObserver(root, feed.watcher, clock=clock)
    feed.attach(observer)
    editor = NativeEditor(root, on_write=feed.native)
    observer.tick()
    start = clock.now
    _apply(editor, "app.py", "nativo\n")
    (root / "altro.txt").write_text("a mano\n", encoding="utf-8")
    while len(events) < 2 and clock.now - start <= 1.0:
        clock.now += 0.1
        observer.tick()
    assert {e["source"] for e in events} == {"native", "watcher"}
    assert [e["seq"] for e in events] == [0, 1]
    # la scrittura nativa non torna una seconda volta dall'osservatore
    assert [e["path"] for e in events if e["source"] == "watcher"] == ["altro.txt"]
    assert all(squad_event_problems(e) == [] for e in events)


def test_cartelle_riservate_ignorate_e_cancellazione_vista(root):
    events: list = []
    clock = FakeClock()
    observer = WorktreeObserver(root, _feed(events).watcher, clock=clock)
    observer.tick()
    (root / ".git").mkdir()
    (root / ".git" / "HEAD").write_text("ref\n", encoding="utf-8")
    (root / STATE_DIR).mkdir(mode=0o700)
    (root / STATE_DIR / "x.json").write_text("{}", encoding="utf-8")
    (root / "binario.bin").write_bytes(b"\x00\x01")
    (root / "app.py").unlink()
    clock.now += 0.3
    observer.tick()
    seen = {e["path"]: e["diff"] for e in events}
    assert sorted(seen) == ["app.py", "binario.bin"]  # niente da .git e dall'archivio
    assert "-uno" in seen["app.py"]
    assert "diff omesso" in seen["binario.bin"]


def test_diff_lungo_tagliato_allo_schema(root):
    events: list = []
    clock = FakeClock()
    observer = WorktreeObserver(root, _feed(events).watcher, clock=clock)
    observer.tick()
    (root / "grande.txt").write_text("riga\n" * 10_000, encoding="utf-8")
    clock.now += 0.3
    observer.tick()
    assert len(events[0]["diff"]) <= 20_000
    assert squad_event_problems(events[0]) == []


def test_run_si_ferma_con_l_evento_di_stop(root):
    observer = WorktreeObserver(root, lambda **_kw: None)
    stop = threading.Event()
    stop.set()
    observer.run(stop)  # ritorna subito, senza aspettare
    assert observer.scans == 1


def test_squadra_vuota_rifiutata():
    with pytest.raises(ValueError):
        LiveEditFeed(lambda _e: None, squad_id=" ")


# --- revisione #93 -----------------------------------------------------------


def test_file_di_segreti_mai_nel_diff(root):
    events: list = []
    clock = FakeClock()
    feed = _feed(events)
    observer = WorktreeObserver(root, feed.watcher, clock=clock)
    observer.tick()
    (root / ".env").write_text("TOKEN=segreto-1\n", encoding="utf-8")
    (root / "chiave.pem").write_text("segreto-2\n", encoding="utf-8")
    clock.now += 0.3
    observer.tick()
    editor = NativeEditor(root, on_write=feed.native)
    _apply(editor, ".env", "TOKEN=segreto-3\n")
    assert all("segreto" not in e["diff"] for e in events)
    assert [(e["path"], e["source"]) for e in events] == [(".env", "native")]
    assert "riservato" in events[0]["diff"]


def test_scrittura_nativa_vista_prima_dell_hook_non_esce_due_volte(root):
    events: list = []
    clock = FakeClock()
    feed = _feed(events)
    observer = WorktreeObserver(root, feed.watcher, clock=clock)
    feed.attach(observer)
    observer.tick()

    def late_hook(**kwargs):
        clock.now += 0.3
        observer.tick()  # l'osservatore guarda tra la scrittura e l'hook
        feed.native(**kwargs)

    editor = NativeEditor(root, on_write=late_hook, on_intent=feed.intent)
    _apply(editor, "app.py", "due\n")
    clock.now += 0.3
    observer.tick()
    assert [(e["source"], e["agent_id"]) for e in events] == [("native", "agente-1")]


def test_intento_senza_scrittura_scade(root):
    events: list = []
    clock = FakeClock()
    feed = _feed(events)
    observer = WorktreeObserver(root, feed.watcher, clock=clock)
    feed.attach(observer)
    observer.tick()
    feed.intent("app.py")  # la scrittura nativa poi non avviene
    clock.now += 5
    (root / "app.py").write_text("a mano\n", encoding="utf-8")
    observer.tick()
    assert [e["source"] for e in events] == ["watcher"]


# --- correzioni PR #93 -------------------------------------------------------


def test_publish_rotto_non_perde_gli_altri_cambi(root):
    visti: list = []

    def emit(**kw):
        visti.append(kw["path"])
        if kw["path"] == "a.txt":
            raise RuntimeError("bus giu'")

    clock = FakeClock()
    observer = WorktreeObserver(root, emit, clock=clock)
    observer.tick()
    (root / "a.txt").write_text("a\n", encoding="utf-8")
    (root / "b.txt").write_text("b\n", encoding="utf-8")
    clock.now += 0.3
    assert observer.tick() == ["a.txt", "b.txt"]
    assert visti == ["a.txt", "b.txt"]


def test_run_sopravvive_a_un_errore_di_scansione(root, monkeypatch):
    observer = WorktreeObserver(root, lambda **_kw: None, interval=0.001)
    stop = threading.Event()
    giri: list = []

    def rotto():
        giri.append(1)
        if len(giri) >= 3:
            stop.set()
        raise MemoryError("file enorme")

    monkeypatch.setattr(observer, "poll", rotto)
    observer.run(stop)
    assert len(giri) == 3


def test_file_enorme_non_letto_per_intero(root, monkeypatch):
    observer = WorktreeObserver(root, lambda **_kw: None)
    (root / "enorme.txt").write_bytes(b"a" * 300_000)

    def vietato(self):  # noqa: ARG001
        raise AssertionError("letto per intero")

    monkeypatch.setattr(Path, "read_bytes", vietato)
    assert observer._text("enorme.txt") is None
    assert observer._text("app.py") == "uno\n"


class _Giunzione:
    """Come una giunzione NTFS su Python 3.10/3.11: cartella, ma non link."""

    def __init__(self, entry) -> None:
        self._entry = entry
        self.name = entry.name
        self.path = entry.path

    def is_symlink(self) -> bool:
        return False

    def is_dir(self, follow_symlinks: bool = True) -> bool:
        return self._entry.is_dir()

    def is_file(self, follow_symlinks: bool = True) -> bool:
        return self._entry.is_file()

    def stat(self, follow_symlinks: bool = True):
        return self._entry.stat()


def test_giunzione_fuori_dal_worktree_ignorata(tmp_path, monkeypatch):
    import os

    import ryzhuk_os.worktree_observer as wo

    lavoro = tmp_path / "lavoro"
    fuori = tmp_path / "fuori"
    lavoro.mkdir()
    fuori.mkdir()
    (fuori / "esterno.txt").write_text("fuori\n", encoding="utf-8")
    (lavoro / "giunzione").symlink_to(fuori, target_is_directory=True)
    monkeypatch.setattr(wo, "_entries", lambda d: [_Giunzione(e) for e in os.scandir(d)])
    events: list = []
    clock = FakeClock()
    observer = WorktreeObserver(lavoro, _feed(events).watcher, clock=clock)
    observer.tick()
    (fuori / "nuovo.txt").write_text("x\n", encoding="utf-8")
    clock.now += 0.3
    observer.tick()
    assert events == []
    assert not any(k.startswith("giunzione") for k in observer._signatures)


def test_oltre_max_files_niente_finte_cancellazioni(root, monkeypatch):
    import os

    import ryzhuk_os.worktree_observer as wo

    monkeypatch.setattr(wo, "MAX_FILES", 3)
    for i in range(6):
        (root / f"f{i}.txt").write_text("x\n", encoding="utf-8")
    giri: list = []

    def entries(folder):  # l'ordine del disco cambia tra una scansione e l'altra
        giri.append(1)
        found = sorted(os.scandir(folder), key=lambda e: e.name)
        return found if len(giri) % 2 else found[::-1]

    monkeypatch.setattr(wo, "_entries", entries)
    events: list = []
    clock = FakeClock()
    observer = WorktreeObserver(root, _feed(events).watcher, clock=clock)
    observer.tick()
    clock.now += 0.3
    observer.tick()
    assert observer.partial is True
    assert events == []


def test_percorsi_con_barra_rovesciata_normalizzati(root):
    (root / "sub").mkdir()
    (root / "sub" / "a.txt").write_text("a\n", encoding="utf-8")
    events: list = []
    clock = FakeClock()
    feed = _feed(events)
    observer = WorktreeObserver(root, feed.watcher, clock=clock)
    feed.attach(observer)
    observer.tick()
    feed.intent("sub\\a.txt")
    (root / "sub" / "a.txt").write_text("b\n", encoding="utf-8")
    clock.now += 0.3
    observer.tick()
    assert events == []  # scrittura nativa attesa: niente doppione «watcher»
    feed.native(path="sub\\a.txt", agent_id="agente-1", diff="d")
    assert events[-1]["path"] == "sub/a.txt"
    assert "sub\\a.txt" not in observer._signatures


# -- delta-revisione #93 -------------------------------------------------------


class _Reparse:
    def __init__(self, tag: int) -> None:
        self.tag = tag

    def is_symlink(self) -> bool:
        return False

    def is_junction(self) -> bool:
        return False

    def stat(self, follow_symlinks: bool = True):
        import types

        return types.SimpleNamespace(st_file_attributes=0x400, st_reparse_tag=self.tag)


def test_file_onedrive_su_richiesta_resta_visibile():
    import ryzhuk_os.worktree_observer as wo

    assert not wo._is_link(_Reparse(0x9000101A))  # IO_REPARSE_TAG_CLOUD_1
    assert wo._is_link(_Reparse(0xA000000C))  # collegamento simbolico
    assert wo._is_link(_Reparse(0xA0000003))  # giunzione


def test_hook_nativo_con_nome_corto_non_espone_il_segreto(root, monkeypatch):
    import os

    import ryzhuk_os.native_edit as ne

    monkeypatch.setattr(
        ne, "_realpath", lambda p: os.path.realpath(p).replace(os.sep + "ENV~1", os.sep + ".env")
    )
    (root / "ENV~1").write_text("TOKEN=segreto-1\n", encoding="utf-8")
    events: list = []
    editor = NativeEditor(root, on_write=_feed(events).native)
    _apply(editor, "ENV~1", "TOKEN=segreto-2\n")
    assert [e["path"] for e in events] == [".env"]
    assert all("segreto" not in e["diff"] for e in events)


def test_osservatore_scarta_nomi_non_canonici(root):
    observer = WorktreeObserver(root, lambda **_k: None)
    assert observer._skip("data ") and observer._skip(".git.") and observer._skip("a:b")
    assert not observer._skip("file~") and not observer._skip(".gitignore")


# -- S15b parte B1: file OneDrive solo online ------------------------------------


class _SoloOnline:
    """Una voce di scandir con gli attributi di un file OneDrive non scaricato."""

    def __init__(self, entry, attributes: int, tag: int = 0) -> None:
        self._entry = entry
        self.name = entry.name
        self.path = entry.path
        self._attributes = attributes
        self._tag = tag

    def is_symlink(self) -> bool:
        return False

    def is_dir(self, follow_symlinks: bool = True) -> bool:
        return self._entry.is_dir(follow_symlinks=False)

    def is_file(self, follow_symlinks: bool = True) -> bool:
        return self._entry.is_file(follow_symlinks=False)

    def stat(self, follow_symlinks: bool = True):
        import types

        info = self._entry.stat(follow_symlinks=False)
        return types.SimpleNamespace(
            st_mtime_ns=info.st_mtime_ns,
            st_size=info.st_size,
            st_file_attributes=self._attributes,
            st_reparse_tag=self._tag,
        )


@pytest.mark.parametrize(
    ("attributi", "tag"),
    [(0x400000, 0), (0x1000, 0), (0x40000, 0), (0x400400, 0x9000101A)],
)
def test_file_solo_online_firmato_ma_non_letto(root, monkeypatch, attributi, tag):
    import builtins
    import os

    import ryzhuk_os.worktree_observer as wo

    (root / "nuvola.txt").write_text("prima\n", encoding="utf-8")

    def entries(folder):
        return [
            _SoloOnline(e, attributi, tag) if e.name == "nuvola.txt" else e
            for e in os.scandir(folder)
        ]

    monkeypatch.setattr(wo, "_entries", entries)
    aperto = builtins.open

    def guardia(file, *args, **kwargs):
        assert not str(file).endswith("nuvola.txt"), "file solo online letto"
        return aperto(file, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", guardia)
    events: list = []
    clock = FakeClock()
    observer = WorktreeObserver(root, _feed(events).watcher, clock=clock)
    observer.tick()
    assert "nuvola.txt" in observer._signatures
    (root / "nuvola.txt").write_bytes(b"dopo, piu' lungo\n")
    clock.now += 0.3
    observer.tick()
    assert [e["path"] for e in events] == ["nuvola.txt"]
    assert "file non scaricato" in events[0]["diff"]
    assert "dopo" not in events[0]["diff"]
    assert squad_event_problems(events[0]) == []


def test_file_scaricato_con_tag_cloud_resta_leggibile():
    """Un file OneDrive scaricato tiene il tag cloud: conta solo l'attributo di richiamo."""
    import types

    import ryzhuk_os.worktree_observer as wo

    def info(attributi: int, tag: int = 0):
        return types.SimpleNamespace(st_file_attributes=attributi, st_reparse_tag=tag)

    assert not wo._offline(info(0x20))
    assert not wo._offline(info(0x400, 0x9000F01A))  # scaricato: tag cloud, niente richiamo
    assert wo._offline(info(0x400400, 0x9000F01A))
    assert not wo._offline(types.SimpleNamespace())  # Linux e macOS: niente attributi


def test_file_scaricato_dopo_essere_solo_online_ha_il_diff_vero(root, monkeypatch):
    import os

    import ryzhuk_os.worktree_observer as wo

    (root / "nuvola.txt").write_text("prima\n", encoding="utf-8")
    online = {"solo": True}

    def entries(folder):
        return [
            _SoloOnline(e, 0x400400, 0x9000101A) if e.name == "nuvola.txt" and online["solo"] else e
            for e in os.scandir(folder)
        ]

    monkeypatch.setattr(wo, "_entries", entries)
    events: list = []
    clock = FakeClock()
    observer = WorktreeObserver(root, _feed(events).watcher, clock=clock)
    observer.tick()
    online["solo"] = False  # OneDrive lo scarica: stessa data e dimensione
    clock.now += 0.3
    assert observer.tick() == []
    (root / "nuvola.txt").write_text("dopo\n", encoding="utf-8")
    clock.now += 0.3
    observer.tick()
    assert len(events) == 1
    assert "-prima" in events[0]["diff"] and "+dopo" in events[0]["diff"]


def test_file_scaricato_e_cambiato_insieme_dice_non_scaricato(root, monkeypatch):
    import os

    import ryzhuk_os.worktree_observer as wo

    (root / "nuvola.txt").write_text("prima\n", encoding="utf-8")
    online = {"solo": True}

    def entries(folder):
        return [
            _SoloOnline(e, 0x400000) if e.name == "nuvola.txt" and online["solo"] else e
            for e in os.scandir(folder)
        ]

    monkeypatch.setattr(wo, "_entries", entries)
    events: list = []
    clock = FakeClock()
    observer = WorktreeObserver(root, _feed(events).watcher, clock=clock)
    observer.tick()
    online["solo"] = False
    (root / "nuvola.txt").write_text("dopo, scaricato\n", encoding="utf-8")
    clock.now += 0.3
    observer.tick()
    assert len(events) == 1 and "file non scaricato" in events[0]["diff"]
    assert "binario" not in events[0]["diff"]


def test_scansione_parziale_non_dimentica_i_file_solo_online(root, monkeypatch):
    observer = WorktreeObserver(root, lambda **_k: None)
    observer._offline = {"nuvola.txt"}
    monkeypatch.setattr(observer, "_walk", lambda: ({}, True, set()))
    observer.poll()
    assert "nuvola.txt" in observer._offline


def test_refresh_di_un_file_solo_online_non_lo_legge(root, monkeypatch):
    import ryzhuk_os.worktree_observer as wo

    (root / "nuvola.txt").write_text("prima\n", encoding="utf-8")
    observer = WorktreeObserver(root, lambda **_k: None)
    monkeypatch.setattr(wo, "_offline", lambda _info: True)
    monkeypatch.setattr(observer, "_text", lambda _rel: pytest.fail("file solo online letto"))
    observer.refresh("nuvola.txt")
    assert "nuvola.txt" in observer._offline and "nuvola.txt" in observer._signatures
