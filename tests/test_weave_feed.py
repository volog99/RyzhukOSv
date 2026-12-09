"""Feed causale e invalidazione (SPEC Weave 002 §7, §11 outbox, §16.3 e §16.9)."""

import pytest

from ryzhuk_os import weave_ibct as w
from ryzhuk_os.weave_feed import CausalFeed, FeedError, Journal, feed_snapshot
from ryzhuk_os.weave_ibct import IbctBook, IbctError, IbctTransaction

SRC = """def create_booking(name):
    return name


def booking_controller(name):
    return create_booking(name)


def cancel_booking(b):
    return b
"""


def new_event(feed, **over):
    data = dict(
        event_id="e1",
        project="easybook",
        revision="sha256:r1",
        path="src/booking.py",
        symbol="create_booking",
        requirements=["BOOK-12"],
        affected_symbols=["booking_controller"],
    )
    data.update(over)
    return feed.symbol_updated(**data)


def test_evento_come_da_spec_e_invalida_le_prove():
    feed = CausalFeed()
    feed.record_test_run(
        "test-run-391", name="unit:booking", revision="sha256:r0", symbols=["create_booking"]
    )
    feed.record_test_run(
        "run-x", name="unit:other", revision="sha256:r0", symbols=["cancel_booking"]
    )
    event = new_event(feed)
    assert event["event"] == "symbol.updated" and event["seq"] == 1
    assert event["invalidates"] == ["test-run-391"]
    assert event["affected_symbols"] == ["booking_controller"]
    assert feed.stale_runs(["create_booking"]) == ["unit:booking"]
    assert feed.stale_runs(["cancel_booking"]) == []
    # una prova nuova con lo stesso nome rimette le cose a posto
    feed.record_test_run(
        "run-2", name="unit:booking", revision="sha256:r1", symbols=["create_booking"]
    )
    assert feed.stale_runs(["create_booking"]) == []


def test_stesso_evento_non_si_duplica_e_valori_vuoti_non_rompono():
    feed = CausalFeed()
    assert new_event(feed)["seq"] == new_event(feed)["seq"] == 1
    assert len(feed.events()) == 1
    assert new_event(feed, event_id="e2", requirements=None, affected_symbols=())["seq"] == 2
    with pytest.raises(FeedError):
        new_event(feed, event_id=" ")
    with pytest.raises(FeedError):
        new_event(feed, event_id="e3", affected_symbols="abc")
    assert feed.stale_runs([]) == [] and feed.checkpoint("a", "write", [])["status"] == "ok"


def test_checkpoint_chiede_rilettura_prima_di_scrivere_o_testare():
    feed = CausalFeed()
    feed.read_snapshot("b")
    new_event(feed)
    stale = feed.checkpoint("b", "write", ["booking_controller"])
    assert stale["status"] == "rebase_required" and stale["events"][0]["symbol"] == "create_booking"
    assert feed.checkpoint("b", "test", ["cancel_booking"])["status"] == "ok"
    feed.read_snapshot("b")
    assert feed.checkpoint("b", "write", ["booking_controller"])["status"] == "ok"
    with pytest.raises(FeedError):
        feed.checkpoint("b", "delete", [])
    with pytest.raises(FeedError):
        feed.read_snapshot("")


def test_outbox_ritenta_senza_duplicare(tmp_path):
    journal = Journal(tmp_path / "feed.jsonl")
    feed = CausalFeed(journal)
    new_event(feed)
    new_event(feed, event_id="e2")
    got = []
    down = [True]

    def flaky(event):
        if event["event_id"] == "e2" and down[0]:
            down[0] = False
            raise RuntimeError("rete giu'")
        got.append(event["event_id"])

    assert feed.deliver(flaky) == 1
    assert [e["event_id"] for e in feed.pending_outbox()] == ["e2"]
    again = CausalFeed(journal)  # riavvio: la coda si ricostruisce dal diario
    assert [e["event_id"] for e in again.pending_outbox()] == ["e2"]
    assert again.deliver(flaky) == 1 and again.pending_outbox() == []
    assert got == ["e1", "e2"]
    assert feed_snapshot(again)["pending"] == 0


def test_prove_legate_a_snapshot_e_ambiente():
    feed = CausalFeed()
    feed.record_test_run("r1", name="unit", revision="sha256:a", symbols=["f"], env="py3.10")
    assert feed.proof_valid("r1", "sha256:a", "py3.10")
    assert not feed.proof_valid("r1", "sha256:b", "py3.10")
    assert not feed.proof_valid("r1", "sha256:a", "py3.13")
    assert not feed.proof_valid("nessuna", "sha256:a")
    with pytest.raises(FeedError):
        feed.record_test_run("", name="n", revision="r", symbols=[])


def test_riga_spezzata_del_diario_e_ignorata(tmp_path):
    journal = Journal(tmp_path / "j.jsonl")
    feed = CausalFeed(journal)
    new_event(feed)
    with open(tmp_path / "j.jsonl", "ab") as stream:
        stream.write(b'{"feed": "event", "ev')  # arresto a meta' scrittura
    assert len(CausalFeed(journal).events()) == 1


@pytest.fixture
def book(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "booking.py").write_text(SRC, encoding="utf-8")
    feed = CausalFeed()
    b = IbctBook(tmp_path, feed=feed, approval_check=lambda tx, by: True, project="easybook")
    b.feed = feed
    return b


def make(book, symbol, payload, agent):
    text = book.current_text("src/booking.py")
    return IbctTransaction.from_dict(
        {
            "task_id": "T",
            "spec": {"id": "S", "version": 1, "requirements": ["BOOK-12"]},
            "agent": {"id": agent, "role": "implementer"},
            "base": {
                "project_revision": book.revision(["src/booking.py"]),
                "file": "src/booking.py",
                "symbol": symbol,
                "symbol_hash": w.symbol_hash(text, symbol),
            },
            "intent": "prova",
            "operations": [{"kind": "replace_symbol", "target": symbol, "payload": payload}],
            "idempotency_key": agent,
        }
    )


def test_il_commit_pubblica_l_evento_e_il_secondo_patch_richiede_un_nuovo_test(book):
    """§16.3: A cambia un simbolo, il test che ne dipende e' invalidato."""
    book.feed.record_test_run(
        "run-1",
        name="unit:booking",
        revision=book.revision(["src/booking.py"]),
        symbols=["create_booking"],
    )
    first = book.propose(
        make(book, "create_booking", "def create_booking(name):\n    return name or 'x'\n", "a")
    )
    book.precheck(first.transaction_id)
    book.stage(first.transaction_id)
    book.verify(first.transaction_id, [])
    book.approve(first.transaction_id, "capo")
    assert book.commit(first.transaction_id).state == w.COMMITTED
    event = book.feed.events()[0]
    assert event["symbol"] == "create_booking" and event["path"] == "src/booking.py"
    assert event["affected_symbols"] == ["booking_controller"]
    assert event["invalidates"] == ["run-1"] and event["project"] == "easybook"
    assert book.feed.checkpoint("b", "write", ["booking_controller"])["status"] == "rebase_required"
    # il secondo patch e' correlato: non si integra senza un nuovo test
    second = book.propose(
        make(
            book,
            "booking_controller",
            "def booking_controller(name):\n    return create_booking(name) + '!'\n",
            "b",
        )
    )
    book.precheck(second.transaction_id)
    book.stage(second.transaction_id)
    with pytest.raises(IbctError, match="nuovo test"):
        book.verify(second.transaction_id, [])
    assert book.get(second.transaction_id).state == w.STAGED
    book.feed.record_test_run(
        "run-2",
        name="unit:booking",
        revision=book.revision(["src/booking.py"]),
        symbols=["create_booking"],
    )
    assert book.verify(second.transaction_id, []).state == w.VERIFIED


def test_diario_dopo_frammento_la_riga_successiva_sopravvive(tmp_path):
    """Un arresto lascia un frammento senza a capo: la riga dopo non si deve attaccare."""
    journal = Journal(tmp_path / "j.jsonl")
    journal.append({"n": 1})
    with open(tmp_path / "j.jsonl", "ab") as stream:
        stream.write(b'{"n": 2, "ro')
    journal.append({"n": 3})
    assert [r["n"] for r in Journal(tmp_path / "j.jsonl").read()] == [1, 3]


def test_invalidazione_ed_evento_sono_un_solo_record(tmp_path):
    journal = Journal(tmp_path / "j.jsonl")
    feed = CausalFeed(journal)
    feed.record_test_run("r1", name="unit", revision="x", symbols=["create_booking"])
    new_event(feed)
    kinds = [r["feed"] for r in journal.read()]
    assert kinds == ["run", "event"]  # niente record separato: o tutto o niente
    assert CausalFeed(journal).stale_runs(["create_booking"]) == ["unit"]
