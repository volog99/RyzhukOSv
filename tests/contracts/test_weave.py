"""Contratto della busta delle API di Weave (SPEC 003 §8): forma stabile, codici chiusi, schema."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

import jsonschema

from ryzhuk_os.contracts.codec import decode_contract, encode_contract
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.weave import ERROR_CODES, SPEC_003_CODES, WeaveError, WeaveResponse

SCHEMA_PATH = (
    Path(__file__).resolve().parents[2] / "schemas" / "contracts" / "weave-response.schema.json"
)


def _error(**kw):
    data = {"code": "HEAD_MOVED", "message": "La testa si e' mossa", "correlation_id": "c1"}
    data.update(kw)
    return WeaveError(**data)


class TestWeaveError(unittest.TestCase):
    def test_spec_codes_are_all_accepted(self):
        self.assertEqual(len(SPEC_003_CODES), 14)
        self.assertTrue(set(SPEC_003_CODES) <= ERROR_CODES)
        for code in ERROR_CODES:
            self.assertEqual(_error(code=code).code, code)

    def test_unknown_code_empty_message_and_bad_details_are_refused(self):
        for bad in (
            {"code": "BOOM"},
            {"code": ""},
            {"message": ""},
            {"correlation_id": ""},
            {"retryable": "si"},
            {"details": {"nested": {"a": 1}}},
            {"details": {1: "x"}},
            {"details": ["x"]},
        ):
            with self.subTest(bad=bad), self.assertRaises(ContractValidationError):
                _error(**bad)

    def test_round_trip(self):
        error = _error(retryable=True, details={"head": "abc", "n": 2, "ok": False, "x": None})
        self.assertEqual(WeaveError.from_dict(error.to_dict()), error)
        with self.assertRaises(ContractValidationError):
            WeaveError.from_dict({})  # vuoto: niente busta d'errore valida


class TestWeaveResponse(unittest.TestCase):
    def test_ok_has_data_and_no_error(self):
        out = WeaveResponse(ok=True, data={"head": "abc"})
        self.assertEqual(out.to_dict(), {"ok": True, "data": {"head": "abc"}})
        self.assertEqual(WeaveResponse(ok=True).to_dict(), {"ok": True, "data": {}})

    def test_failure_has_error_and_no_data(self):
        out = WeaveResponse(ok=False, error=_error())
        self.assertEqual(out.to_dict()["error"]["code"], "HEAD_MOVED")
        self.assertNotIn("data", out.to_dict())
        for bad in (
            {"ok": False},
            {"ok": True, "error": _error()},
            {"ok": False, "error": _error(), "data": {"a": 1}},
            {"ok": "si", "data": {}},
            {"ok": True, "data": ["non un oggetto"]},
            {"ok": True, "data": {"x": object()}},
        ):
            with self.subTest(bad=bad), self.assertRaises(ContractValidationError):
                WeaveResponse(**bad)

    def test_codec_round_trip(self):
        for item in (
            WeaveResponse(ok=True, data={"a": [1]}),
            WeaveResponse(ok=False, error=_error()),
        ):
            payload = encode_contract(item)
            self.assertEqual(payload["contractType"], "weave-response")
            self.assertEqual(decode_contract(payload), item)
        self.assertEqual(decode_contract(encode_contract(_error())), _error())

    def test_from_dict_of_an_api_envelope(self):
        data = {"ok": False, "error": _error().to_dict()}
        self.assertEqual(WeaveResponse.from_dict(data).error, _error())


class TestSchema(unittest.TestCase):
    def setUp(self):
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        jsonschema.Draft202012Validator.check_schema(schema)
        self.validator = jsonschema.Draft202012Validator(schema)

    def test_the_contracts_match_the_schema(self):
        self.validator.validate(WeaveResponse(ok=True, data={"a": 1}).to_dict())
        self.validator.validate(WeaveResponse(ok=False, error=_error()).to_dict())

    def test_the_schema_rejects_the_same_cases(self):
        for bad in (
            {"ok": True},
            {"ok": False},
            {"ok": False, "error": dict(_error().to_dict(), code="BOOM")},
            {"ok": True, "data": {}, "error": _error().to_dict()},
            {"ok": False, "error": dict(_error().to_dict(), details={"a": {"b": 1}})},
        ):
            with self.subTest(bad=bad), self.assertRaises(jsonschema.ValidationError):
                self.validator.validate(bad)

    def test_schema_codes_match_the_contract(self):
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        codes = schema["$defs"]["error"]["properties"]["code"]["enum"]
        self.assertEqual(set(codes), set(ERROR_CODES))


if __name__ == "__main__":
    unittest.main()
