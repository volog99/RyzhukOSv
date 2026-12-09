"""Contratto `Squad`/`SquadMember` (S03, spec «Plancia della squadra» sez. 3 e 9)."""

from __future__ import annotations

import json
import unittest
from dataclasses import FrozenInstanceError
from pathlib import Path

import jsonschema

from ryzhuk_os.contracts.codec import decode_contract, encode_contract
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.squad import Squad, SquadMember

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "schemas" / "contracts" / "squad.schema.json"


def member(agent_id="agente-1", role="capo-squadra", provider="anthropic", model="claude-sonnet-5"):
    return SquadMember(agent_id=agent_id, role=role, provider=provider, model=model)


def make_squad(**overrides):
    base = {
        "id": "stanza-1",
        "name": "Sito di prova",
        "lead_agent_id": "agente-1",
        "members": (
            member(),
            member("agente-2", "sviluppo", "deepseek", "deepseek-v4-pro"),
        ),
    }
    base.update(overrides)
    return Squad(**base)


class TestSquadContract(unittest.TestCase):
    def test_round_trip_keeps_lead_and_members(self):
        squad = make_squad()
        self.assertEqual(decode_contract(encode_contract(squad)), squad)
        self.assertEqual(squad.lead.agent_id, "agente-1")
        self.assertEqual(squad.schema_version, "1.0")

    def test_a_squad_without_lead_is_rejected(self):
        for empty in ("", "   "):
            with self.subTest(lead=empty):
                with self.assertRaisesRegex(ContractValidationError, "capo-squadra"):
                    make_squad(lead_agent_id=empty)

    def test_the_lead_must_be_a_member(self):
        with self.assertRaisesRegex(ContractValidationError, "membro"):
            make_squad(lead_agent_id="agente-esterno")

    def test_a_squad_without_members_is_rejected(self):
        with self.assertRaisesRegex(ContractValidationError, "capo-squadra"):
            make_squad(members=())

    def test_the_id_is_the_room_id_and_is_required(self):
        with self.assertRaises(ContractValidationError):
            make_squad(id=" ")

    def test_an_agent_appears_once(self):
        with self.assertRaisesRegex(ContractValidationError, "due volte"):
            make_squad(members=(member(), member(role="revisione")))

    def test_a_member_with_a_model_outside_the_catalog_is_rejected(self):
        with self.assertRaisesRegex(ContractValidationError, "catalogo"):
            member(model="claude-inventato-9")

    def test_a_member_with_an_unknown_provider_is_rejected(self):
        with self.assertRaisesRegex(ContractValidationError, "catalogo"):
            member(provider="servizio-inventato")

    def test_local_services_accept_the_models_on_the_machine(self):
        # Ollama e custom hanno un catalogo vuoto: i modelli sono quelli scaricati.
        self.assertEqual(member(provider="ollama", model="qwen3:8b").model, "qwen3:8b")
        self.assertEqual(member(provider="custom", model="lm-studio").model, "lm-studio")

    def test_member_fields_must_not_be_empty(self):
        for field in ("agent_id", "role", "provider", "model"):
            with self.subTest(field=field):
                with self.assertRaises(ContractValidationError):
                    SquadMember(
                        **{
                            "agent_id": "agente-1",
                            "role": "sviluppo",
                            "provider": "ollama",
                            "model": "qwen3:8b",
                            field: " ",
                        }
                    )

    def test_a_row_without_members_key_does_not_crash(self):
        with self.assertRaisesRegex(ContractValidationError, "capo-squadra"):
            Squad.from_dict({"id": "stanza-1", "leadAgentId": "agente-1"})

    def test_the_contract_is_immutable(self):
        squad = make_squad()
        with self.assertRaises(FrozenInstanceError):
            squad.lead_agent_id = "agente-2"


class TestSquadSchema(unittest.TestCase):
    def setUp(self):
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        jsonschema.Draft202012Validator.check_schema(schema)
        self.validator = jsonschema.Draft202012Validator(schema)

    def test_the_contract_matches_the_schema(self):
        self.validator.validate(make_squad().to_dict())

    def test_the_schema_rejects_a_squad_without_lead(self):
        payload = make_squad().to_dict()
        payload["leadAgentId"] = ""
        with self.assertRaises(jsonschema.ValidationError):
            self.validator.validate(payload)

    def test_the_schema_rejects_a_squad_without_members(self):
        payload = make_squad().to_dict()
        payload["members"] = []
        with self.assertRaises(jsonschema.ValidationError):
            self.validator.validate(payload)


if __name__ == "__main__":
    unittest.main()
