import unittest
from dataclasses import dataclass

from ryzhuk_os.contracts.codec import (
    UnknownContractType,
    UnsupportedSchemaVersion,
    decode_contract,
    encode_contract,
    register_contract,
)
from ryzhuk_os.contracts.common import (
    ContractValidationError,
    canonical_json,
    require_text,
)


class TestCommonContracts(unittest.TestCase):
    def test_canonical_json_is_stable(self):
        self.assertEqual(
            canonical_json({"b": 2, "a": [3, 1]}), canonical_json({"a": [3, 1], "b": 2})
        )

    def test_required_text_names_the_field(self):
        with self.assertRaisesRegex(ContractValidationError, "objective"):
            require_text("objective", " ")

    def test_unknown_contract_type_is_rejected(self):
        with self.assertRaises(UnknownContractType):
            decode_contract(
                {"contractType": "unknown", "schemaVersion": "1.0", "data": {}}
            )

    def test_unknown_version_is_rejected(self):
        @dataclass(frozen=True)
        class Sample:
            schema_version: str = "1.0"

            def to_dict(self):
                return {"schemaVersion": self.schema_version}

            @classmethod
            def from_dict(cls, data):
                return cls(schema_version=data["schemaVersion"])

        register_contract("sample-test", "1.0", Sample)
        encoded = encode_contract(Sample())
        encoded["schemaVersion"] = "9.0"
        with self.assertRaises(UnsupportedSchemaVersion):
            decode_contract(encoded)
