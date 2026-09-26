import unittest

from ryzhuk_os.contracts import decode_contract, encode_contract
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.research import (
    QuarantineState,
    ResearchCandidate,
    TrustLevel,
)


class TestResearchContracts(unittest.TestCase):
    def test_candidate_round_trip_keeps_trust_and_quarantine(self):
        candidate = ResearchCandidate(
            id="rc-1",
            project_id="project-1",
            source="github:org/repo",
            author="author",
            url="https://example.com",
            date="2026-09-22",
            version="1.0",
            license="MIT",
            trust_level=TrustLevel.HYPOTHESIS,
            quarantine_state=QuarantineState.QUARANTINED,
            value_hypothesis="faster codegen",
            acquired_content="...",
            reputation="unknown",
        )
        self.assertEqual(decode_contract(encode_contract(candidate)), candidate)

    def test_empty_source_is_rejected(self):
        with self.assertRaisesRegex(ContractValidationError, "source"):
            ResearchCandidate(
                id="rc-2",
                project_id="project-1",
                source=" ",
                author="a",
                url="u",
                date="d",
                version="v",
                license="MIT",
                trust_level=TrustLevel.HYPOTHESIS,
                quarantine_state=QuarantineState.NONE,
            )
