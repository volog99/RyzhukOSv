import unittest

from ryzhuk_os.connector_governance import (
    ConnectorGovernance,
    ConnectorGovernanceError,
    ConnectorManifest,
    ConnectorState,
)


def manifest(**overrides):
    base = dict(
        connector_id="github",
        name="GitHub",
        endpoint="https://api.github.com/mcp",
        license_name="MIT",
        capabilities=("read", "network"),
        network=True,
        permissions=("read",),
    )
    base.update(overrides)
    return ConnectorManifest(**base)


class ConnectorGovernanceTests(unittest.TestCase):
    def test_discovery_is_quarantined(self):
        self.assertEqual(
            ConnectorGovernance().discover(manifest()).state, ConnectorState.QUARANTINED
        )

    def test_approval_requires_both_verifications(self):
        m = ConnectorGovernance()
        m.discover(manifest())
        m.verify("github", security_ok=True, license_ok=False)
        with self.assertRaises(ConnectorGovernanceError):
            m.approve("github", actor="owner")

    def test_approved_connector_can_be_admitted(self):
        m = ConnectorGovernance()
        m.discover(manifest())
        m.verify("github", security_ok=True, license_ok=True)
        m.approve("github", actor="owner")
        self.assertTrue(m.admit("github", capabilities=("read",)).admitted)

    def test_production_is_read_only(self):
        m = ConnectorGovernance()
        m.discover(
            manifest(
                capabilities=("read", "write", "network"), permissions=("read", "write")
            )
        )
        m.verify("github", security_ok=True, license_ok=True)
        m.approve("github", actor="owner")
        self.assertFalse(
            m.admit("github", capabilities=("write",), production=True).admitted
        )

    def test_update_returns_to_quarantine(self):
        m = ConnectorGovernance()
        m.discover(manifest())
        m.verify("github", security_ok=True, license_ok=True)
        m.approve("github", actor="owner")
        m.update(manifest(version="2.0.0"))
        self.assertEqual(m.get("github").state, ConnectorState.QUARANTINED)
        self.assertFalse(m.get("github").security_verified)

    def test_snapshot_restore(self):
        m = ConnectorGovernance()
        m.discover(manifest())
        m.verify("github", security_ok=True, license_ok=True)
        m.approve("github", actor="owner")
        r = ConnectorGovernance()
        r.restore(m.snapshot())
        self.assertEqual(r.get("github").state, ConnectorState.APPROVED)

    def test_invalid_endpoint_rejected(self):
        with self.assertRaises(ConnectorGovernanceError):
            ConnectorGovernance().discover(
                manifest(endpoint="http://127.0.0.1:8080/mcp")
            )


if __name__ == "__main__":
    unittest.main()
