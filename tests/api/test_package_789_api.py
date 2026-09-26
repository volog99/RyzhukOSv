"""Le superfici dei pacchetti 7–9 hanno endpoint reali, con stato redatto."""

from __future__ import annotations

import unittest

from tests.test_ryzhuk_os import ServerCase


class TestPackage789Api(ServerCase):
    def test_project_brain_state_is_available(self):
        status, body = self.call("GET", "/api/project-intelligence/state")
        self.assertEqual(status, 200)
        self.assertIn("capabilities", body)

    def test_model_lab_reuses_the_model_plane_state(self):
        status, body = self.call("GET", "/api/model-lab/state")
        self.assertEqual(status, 200)
        self.assertIn("base", body)
        self.assertIn("runtimes", body)

    def test_remote_agency_state_never_discloses_credentials(self):
        status, body = self.call("GET", "/api/remote-agency/state")
        self.assertEqual(status, 200)
        rendered = repr(body)
        self.assertNotIn("credentialId", rendered)
        self.assertEqual(body["vault"]["apiModels"], "forbidden")


if __name__ == "__main__":
    unittest.main()
