import pytest

from ryzhuk_os.agency_contracts import DataLabel, TaintedValue
from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.local_vault import CredentialUseIntent, LocalAccessVault, api_egress
from ryzhuk_os.perception_fabric import PerceptionGraph, PerceptionNode
from ryzhuk_os.remote_hosts import RemoteHostProfile, RemoteHostRegistry, SshConfig


def test_changed_host_key_quarantines_and_config_round_trips_unknown_lines():
    registry = RemoteHostRegistry()
    first = registry.trust(RemoteHostProfile("h", "host"), "key-a")
    assert first.state == "trusted"
    assert registry.trust(first, "key-b").state == "quarantined"
    source = "# comment\nInclude conf.d/*\nHost app\n    ProxyJump jump\n    UnknownDirective keep\n"
    rendered = SshConfig(source).preview_option("app", "Port", "2222")
    assert (
        "# comment\nInclude conf.d/*\n" in rendered
        and "UnknownDirective keep\n" in rendered
    )


def test_stale_perception_node_cannot_be_clicked_after_spa_mutation():
    graph = PerceptionGraph()
    graph.observe(PerceptionNode("save", "button", "main", 1))
    graph.invalidate("save")
    with pytest.raises(ContractValidationError, match="stale"):
        graph.require_actionable("save", 1)


def test_vault_blocks_homograph_redirect_and_never_returns_plaintext():
    vault = LocalAccessVault()
    vault.put("c", "https://example.com", "super-secret")
    with pytest.raises(ContractValidationError, match="origin"):
        vault.use(
            CredentialUseIntent("c", "https://example.com", "login", "fill"),
            redirect_origin="https://exаmple.com",
        )
    result = vault.use(CredentialUseIntent("c", "https://example.com", "login", "fill"))
    assert result == {"credentialId": "c", "applied": True, "result": "redacted"}


def test_taint_survives_derivation_and_blocks_api_egress():
    credential = TaintedValue(
        "split-a", frozenset({DataLabel("credential"), DataLabel("local_only")})
    )
    derived = credential.derive("split-a" + "split-b")
    with pytest.raises(ContractValidationError, match="cannot cross"):
        api_egress(derived)
