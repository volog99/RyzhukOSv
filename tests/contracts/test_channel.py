"""Canali e privacy delle bacheche (S12, spec «Plancia della squadra» sez. 4 e 9).

Il test a tabella segue la tabella privacy per canale dello spec (sez. 4): una
riga per canale, una colonna per ruolo. «Vede» = il testo entra nel prompt di
quell'agente. Il capo umano vede tutto nella plancia (eventi solo al suo
browser), non in un prompt: per lui `visible_to` risponde sempre di no.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

import jsonschema

from ryzhuk_os import context_builder
from ryzhuk_os.contracts.channel import (
    OWNER_ID,
    BoardPost,
    Channel,
    PostKind,
    PostState,
    moderate,
    visible_to,
)
from ryzhuk_os.contracts.codec import decode_contract, encode_contract
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.organization import OrganizationCoordinator

SCHEMA_PATH = (
    Path(__file__).resolve().parents[2] / "schemas" / "contracts" / "board-post.schema.json"
)

# Due sentinelle distinte: nessuna e' il prefisso dell'altra.
SENTINEL = "sk-SENTINELLA-PROPRIETARIO-0000"
SENTINEL_LEAD = "sk-SENTINELLA-CAPOSQUADRA-0000"

SQUAD, LEAD = "stanza-1", "capo-1"
OTHER_SQUAD, OTHER_LEAD = "stanza-2", "capo-2"


def post(channel, author, agent="", kind="", text="testo", squad=SQUAD, **extra):
    return BoardPost(
        channel=channel,
        author_id=author,
        squad_id=squad,
        agent_id=agent,
        kind=kind,
        text=text,
        **extra,
    )


# Chi legge: (id dell'agente, squadra dell'agente, capo-squadra di quella squadra).
READERS = {
    "capo-squadra": (LEAD, SQUAD, LEAD),
    "autore A": ("agente-a", SQUAD, LEAD),
    "altro B": ("agente-b", SQUAD, LEAD),
    "altro C": ("agente-c", SQUAD, LEAD),
    "altra squadra": ("agente-z", OTHER_SQUAD, OTHER_LEAD),
    "capo dell'altra squadra": (OTHER_LEAD, OTHER_SQUAD, OTHER_LEAD),
    "capo umano": (OWNER_ID, SQUAD, LEAD),
}

# Righe della tabella privacy (spec sez. 4). Ogni riga: post, insieme di chi lo vede nel prompt.
TABLE = [
    (
        "chat capo <-> capo-squadra",
        post(Channel.CHAT, OWNER_ID),
        {"capo-squadra"},
    ),
    (
        "chat, risposta del capo-squadra",
        post(Channel.CHAT, LEAD),
        {"capo-squadra"},
    ),
    (
        "privata agente->capo umano, scrive l'agente",
        post(Channel.PRIVATE_TO_OWNER, "agente-a", agent="agente-a"),
        {"autore A"},
    ),
    (
        "privata agente->capo umano, risponde il capo",
        post(Channel.PRIVATE_TO_OWNER, OWNER_ID, agent="agente-a"),
        {"autore A"},
    ),
    (
        "privata agente->capo-squadra, scrive l'agente",
        post(Channel.PRIVATE_TO_LEAD, "agente-a", agent="agente-a"),
        {"autore A", "capo-squadra"},
    ),
    (
        "privata agente->capo-squadra, risponde il capo-squadra",
        post(Channel.PRIVATE_TO_LEAD, LEAD, agent="agente-a"),
        {"autore A", "capo-squadra"},
    ),
    (
        "privata agente->capo-squadra, scrive il capo",
        post(Channel.PRIVATE_TO_LEAD, OWNER_ID, agent="agente-a"),
        {"autore A", "capo-squadra"},
    ),
    (
        "bacheca comune",
        post(Channel.COMMON, "agente-a", kind=PostKind.STATO),
        {"autore A", "altro B", "altro C", "capo-squadra"},
    ),
    (
        "incarico del capo-squadra ad A",
        post(Channel.ASSIGNMENT, LEAD, agent="agente-a"),
        {"autore A", "capo-squadra"},
    ),
    (
        "passaggio di consegne da A a B",
        post(Channel.HANDOFF, "agente-a", agent="agente-b"),
        {"autore A", "altro B", "capo-squadra"},
    ),
]


def sees(item, reader):
    agent_id, squad_id, lead_id = READERS[reader]
    return visible_to(item, agent_id, lead_id, squad_id=squad_id)


class TestVisibility(unittest.TestCase):
    def test_visibility_table(self):
        for name, item, expected in TABLE:
            for reader in READERS:
                with self.subTest(riga=name, lettore=reader):
                    self.assertEqual(sees(item, reader), reader in expected)

    def test_the_table_covers_every_channel_and_both_private_boards(self):
        covered = {item.channel for _name, item, _expected in TABLE}
        self.assertEqual(covered, set(Channel))

    def test_a_forged_post_in_a_private_board_is_seen_by_nobody(self):
        # B scrive nella bacheca privata di A verso il capo-squadra: nessuno lo vede.
        forged = post(Channel.PRIVATE_TO_LEAD, "agente-b", agent="agente-a")
        for reader in READERS:
            with self.subTest(lettore=reader):
                self.assertFalse(sees(forged, reader))

    def test_empty_values_deny(self):
        common = post(Channel.COMMON, "agente-a", kind=PostKind.DOMANDA)
        self.assertFalse(visible_to(common, "", LEAD, squad_id=SQUAD))
        self.assertFalse(visible_to(common, "agente-b", LEAD, squad_id=""))
        self.assertFalse(visible_to(common, "   ", "", squad_id=SQUAD))
        chat = post(Channel.CHAT, OWNER_ID)
        self.assertFalse(visible_to(chat, "agente-b", "", squad_id=SQUAD))
        self.assertFalse(visible_to(None, "agente-b", LEAD, squad_id=SQUAD))


class TestBoardPostContract(unittest.TestCase):
    def test_round_trip_and_schema(self):
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        for _name, item, _expected in TABLE:
            with self.subTest(canale=item.channel.value):
                self.assertEqual(decode_contract(encode_contract(item)), item)
                jsonschema.validate(item.to_dict(), schema)
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate(dict(TABLE[0][1].to_dict(), channel="segreto"), schema)

    def test_empty_or_wrong_values_are_rejected_in_italian(self):
        cases = [
            {},
            {"channel": "common", "authorId": "agente-a", "squadId": SQUAD, "text": "x"},
            {"channel": "boh", "authorId": "a", "squadId": SQUAD, "text": "x"},
            {"channel": "common", "authorId": "a", "squadId": SQUAD, "text": " ", "kind": "stato"},
            {"channel": "private_to_owner", "authorId": "a", "squadId": SQUAD, "text": "x"},
            {
                "channel": "private_to_owner",
                "authorId": "agente-b",
                "agentId": "agente-a",
                "squadId": SQUAD,
                "text": "x",
            },
            {"channel": "assignment", "authorId": LEAD, "squadId": SQUAD, "text": "x"},
        ]
        for data in cases:
            with self.subTest(dati=data):
                with self.assertRaises(ContractValidationError) as caught:
                    BoardPost.from_dict(data)
                self.assertNotIn("Error", str(caught.exception))

    def test_an_agent_writes_on_the_common_board_and_the_lead_moderates(self):
        written = post(Channel.COMMON, "agente-a", kind=PostKind.RISULTATO, text="pagina pronta")
        self.assertEqual(written.state, PostState.OPEN)
        pinned = moderate(written, LEAD, LEAD, PostState.PINNED)
        self.assertEqual(pinned.state, PostState.PINNED)
        archived = moderate(pinned, OWNER_ID, LEAD, PostState.ARCHIVED)
        self.assertEqual(archived.state, PostState.ARCHIVED)
        with self.assertRaises(ContractValidationError):
            moderate(written, "agente-b", LEAD, PostState.PINNED)
        with self.assertRaises(ContractValidationError):
            moderate(written, "", "", PostState.PINNED)
        private = post(Channel.PRIVATE_TO_LEAD, "agente-a", agent="agente-a")
        with self.assertRaises(ContractValidationError):
            moderate(private, LEAD, LEAD, PostState.PINNED)


def _sources():
    return context_builder.ContextSources(
        search_files=lambda query, k: [],
        search_knowledge=lambda query, k: "",
        recall_memories=lambda level, scope, k: [],
        list_tools=lambda: [],
    )


def _private_posts():
    return [
        post(Channel.PRIVATE_TO_OWNER, "agente-a", agent="agente-a", text=SENTINEL),
        post(Channel.PRIVATE_TO_LEAD, "agente-a", agent="agente-a", text=SENTINEL_LEAD),
    ]


class TestContextFilter(unittest.TestCase):
    def build(self, agent_id, posts, budget=4000):
        view = context_builder.BoardView(
            posts=posts, agent_id=agent_id, lead_id=LEAD, squad_id=SQUAD
        )
        return context_builder.build_context(
            "prepara la pagina", _sources(), board=view, token_budget_max=budget
        )

    def test_the_sentinel_never_reaches_another_agent(self):
        for reader in ("agente-b", "agente-z", OWNER_ID, ""):
            with self.subTest(lettore=reader):
                self.assertNotIn("SENTINELLA", json.dumps(self.build(reader, _private_posts())))

    def test_the_lead_sees_neither_content_nor_count_of_private_to_owner(self):
        only_owner = _private_posts()[:1]
        self.assertEqual(self.build(LEAD, only_owner), self.build(LEAD, []))

    def test_the_author_and_the_lead_see_what_they_are_allowed_to(self):
        author = json.dumps(self.build("agente-a", _private_posts()))
        self.assertIn(SENTINEL, author)
        lead = self.build(LEAD, _private_posts())
        self.assertEqual([item["text"] for item in lead["board"]], [SENTINEL_LEAD])

    def test_a_post_cut_by_the_budget_leaves_no_text_in_the_excluded_list(self):
        big = post(Channel.COMMON, "agente-a", kind=PostKind.STATO, text=SENTINEL * 200)
        result = self.build("agente-b", [big], budget=200)
        self.assertEqual(result["board"], [])
        self.assertNotIn("SENTINELLA", json.dumps(result))
        self.assertTrue(any("bacheca" in item["item"] for item in result["excluded_context"]))

    def test_output_readers_narrow_the_view(self):
        # Il testo che A produce va anche al capo-squadra: niente privata verso il capo umano.
        view = context_builder.BoardView(
            posts=_private_posts(),
            agent_id="agente-a",
            lead_id=LEAD,
            squad_id=SQUAD,
            output_readers=(LEAD,),
        )
        texts = [item["text"] for item in context_builder.board_block(view)]
        self.assertEqual(texts, [SENTINEL_LEAD])

    def test_shared_output_keeps_only_the_common_board(self):
        # Uscita verso un filo persistente: chi entrera' in squadra non e' noto oggi.
        posts = _private_posts() + [
            post(Channel.ASSIGNMENT, LEAD, agent="agente-a", text="incarico"),
            post(Channel.HANDOFF, "agente-b", agent="agente-a", text="consegna"),
            post(Channel.COMMON, "agente-b", kind=PostKind.STATO, text="comune"),
        ]
        view = context_builder.BoardView(
            posts=posts, agent_id="agente-a", lead_id=LEAD, squad_id=SQUAD, shared_output=True
        )
        self.assertEqual([item["text"] for item in context_builder.board_block(view)], ["comune"])

    def test_archived_posts_stay_out_and_pinned_come_first(self):
        first = post(Channel.COMMON, "agente-b", kind=PostKind.STATO, text="primo")
        second = moderate(
            post(Channel.COMMON, "agente-c", kind=PostKind.DECISIONE, text="fissato"),
            LEAD,
            LEAD,
            PostState.PINNED,
        )
        gone = moderate(
            post(Channel.COMMON, "agente-c", kind=PostKind.STATO, text="vecchio"),
            LEAD,
            LEAD,
            PostState.ARCHIVED,
        )
        view = context_builder.BoardView(
            posts=[first, second, gone], agent_id="agente-a", lead_id=LEAD, squad_id=SQUAD
        )
        self.assertEqual(
            [item["text"] for item in context_builder.board_block(view)], ["fissato", "primo"]
        )

    def test_without_a_board_the_result_keeps_its_old_shape(self):
        result = context_builder.build_context("domanda", _sources())
        self.assertNotIn("board", result)
        empty = context_builder.BoardView(posts=(), agent_id="", lead_id="", squad_id="")
        self.assertEqual(context_builder.board_block(empty), [])


class _Store:
    """Archivio finto: una stanza con capo-squadra e due specialisti."""

    def __init__(self):
        self.messages = []
        self.agents = {
            aid: {"id": aid, "name": aid, "enabled": True, "role": "", "capabilities": []}
            for aid in (LEAD, "agente-a", "agente-b", "agente-c")
        }
        self.room_row = {
            "id": SQUAD,
            "name": "Sito",
            "members": [LEAD, "agente-a", "agente-b", "agente-c"],
        }

    def setting(self, key):
        return LEAD if key.endswith(SQUAD) else ""

    def agent(self, aid):
        return self.agents.get(aid)

    def room(self, rid):
        return self.room_row if rid == SQUAD else None

    def add_message(self, thread, role, author, text, agent_id=""):
        self.messages.append({"thread": thread, "text": text})
        return {"id": str(len(self.messages)), "thread": thread, "text": text}


class _Gate:
    def may_start(self, agent):
        return True, ""


class _Hub:
    """Modello finto: ogni agente risponde ripetendo il prompt ricevuto."""

    def __init__(self):
        self.gate = _Gate()
        self.prompts = []  # (agente, prompt)
        self.last = {}

    def ask(self, agent, system, messages, thread, wait=True):
        prompt = messages[0]["content"][0]["text"]
        self.prompts.append((agent["id"], prompt))
        if "lead-plan" in thread:
            self.last[thread] = json.dumps(
                {
                    "plan": [
                        {"agentId": "agente-a", "task": "scrivi il testo"},
                        {"agentId": "agente-b", "task": "controlla il testo"},
                    ]
                }
            )
        else:
            self.last[thread] = prompt

    def _reply_of(self, thread):
        return self.last.get(thread, "")


def _ask_and_approve(coordinator):
    """S14a: il capo-squadra propone il piano e delega solo dopo «Approva piano»."""
    proposal = coordinator.room_chat(SQUAD, "sito nuovo")
    assert proposal["ok"] and proposal.get("pending"), proposal
    return coordinator.room_chat(
        SQUAD, "Approva piano", from_owner=True, plan_hash=coordinator.pending_plan(SQUAD)["hash"]
    )


class TestAssignmentFilter(unittest.TestCase):
    def run_room(self, posts):
        store, hub = _Store(), _Hub()
        coordinator = OrganizationCoordinator(
            store, hub, lambda event: None, board=lambda room_id: posts
        )
        self.assertTrue(_ask_and_approve(coordinator)["ok"])
        return store, hub

    def test_a_private_board_never_reaches_another_agent_even_indirectly(self):
        # Il risultato di A finisce nella sintesi del capo-squadra, salvata nel filo
        # `room:` che leggono tutti i membri: nessun post privato di A entra.
        common = post(Channel.COMMON, "agente-b", kind=PostKind.DECISIONE, text="colori blu")
        handoff = post(Channel.HANDOFF, "agente-a", agent="agente-b", text=SENTINEL + "-consegna")
        store, hub = self.run_room(_private_posts() + [handoff, common])
        by_agent = {}
        for agent_id, prompt in hub.prompts:
            by_agent.setdefault(agent_id, []).append(prompt)
        self.assertIn("colori blu", "\n".join(by_agent["agente-a"]))
        self.assertIn("colori blu", "\n".join(by_agent["agente-b"]))
        room_texts = [m["text"] for m in store.messages if m["thread"] == "room:" + SQUAD]
        self.assertEqual(len(room_texts), 4)  # richiesta, piano, «Approva piano», sintesi
        others = [p for aid, p in hub.prompts if aid in ("agente-b", "agente-c")]
        for secret in (SENTINEL, SENTINEL_LEAD):
            with self.subTest(sentinella=secret):
                for text in room_texts + others:
                    self.assertNotIn(secret, text)
                for _agent_id, prompt in hub.prompts:
                    self.assertNotIn(secret, prompt)
                for message in store.messages:
                    self.assertNotIn(secret, message["text"])

    def test_a_member_who_joins_later_reads_no_private_post_in_the_room_history(self):
        # Squadra di due (capo-squadra e A): i lettori di oggi vedrebbero tutto, ma la
        # sintesi resta nel filo `room:` e C, entrato dopo, legge quella storia.
        store, hub = _Store(), _Hub()
        store.room_row["members"] = [LEAD, "agente-a"]
        posts = [
            post(Channel.PRIVATE_TO_LEAD, "agente-a", agent="agente-a", text=SENTINEL_LEAD),
            post(Channel.ASSIGNMENT, LEAD, agent="agente-a", text=SENTINEL + "-incarico"),
            post(Channel.HANDOFF, LEAD, agent="agente-a", text=SENTINEL + "-consegna"),
            post(Channel.COMMON, "agente-a", kind=PostKind.STATO, text="colori blu"),
        ]
        coordinator = OrganizationCoordinator(
            store, hub, lambda event: None, board=lambda room_id: posts
        )
        self.assertTrue(_ask_and_approve(coordinator)["ok"])
        store.room_row["members"].append("agente-c")  # C entra in squadra dopo
        self.assertIn("colori blu", "\n".join(p for aid, p in hub.prompts if aid == "agente-a"))
        history = [m["text"] for m in store.messages if m["thread"] == "room:" + SQUAD]
        self.assertTrue(history)
        for secret in (SENTINEL, SENTINEL_LEAD):
            with self.subTest(sentinella=secret):
                for text in history:
                    self.assertNotIn(secret, text)
                for _agent_id, prompt in hub.prompts:
                    self.assertNotIn(secret, prompt)

    def test_the_board_block_is_not_saved_in_the_work_thread(self):
        common = post(Channel.COMMON, "agente-b", kind=PostKind.DECISIONE, text="colori blu")
        store, hub = self.run_room([common])
        sent = [p for aid, p in hub.prompts if aid == "agente-a"]
        self.assertTrue(sent and "colori blu" in sent[0])
        work = [m["text"] for m in store.messages if ".work:" in m["thread"]]
        self.assertTrue(work)
        for text in work:
            self.assertNotIn("BACHECA", text)
            self.assertNotIn("colori blu", text)

    def test_an_unreadable_or_empty_board_leaves_the_assignment_as_before(self):
        def broken(room_id):
            raise OSError("archivio non leggibile")

        expected = ["Obiettivo: sito nuovo\nIl tuo incarico: scrivi il testo"]
        for source in (broken, lambda room_id: None, lambda room_id: _private_posts()[:1]):
            with self.subTest(fonte=source):
                store, hub = _Store(), _Hub()
                coordinator = OrganizationCoordinator(store, hub, lambda event: None, board=source)
                self.assertTrue(_ask_and_approve(coordinator)["ok"])
                prompts = [prompt for agent_id, prompt in hub.prompts if agent_id == "agente-a"]
                self.assertEqual(prompts, expected)

    def test_without_a_board_the_assignment_prompt_is_unchanged(self):
        store, hub = _Store(), _Hub()
        _ask_and_approve(OrganizationCoordinator(store, hub, lambda event: None))
        prompts = [prompt for agent_id, prompt in hub.prompts if agent_id == "agente-a"]
        self.assertEqual(prompts, ["Obiettivo: sito nuovo\nIl tuo incarico: scrivi il testo"])


if __name__ == "__main__":
    unittest.main()
