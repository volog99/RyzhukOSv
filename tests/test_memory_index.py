from types import SimpleNamespace

from ryzhuk_os.memory_index import MemoryIndex


class Repo:
    def list(self, contract_type, project_id="", state=""):
        assert contract_type == "code-piece"
        return [
            SimpleNamespace(
                piece_id="rzcm.ai.snippet.login.v1",
                name="Login helper",
                type="snippet",
                language="python",
                framework="",
                search_keys=("authentication",),
                facet_tags=(),
                domain_tags=("auth",),
                when_to_use="reuse for login",
                when_not_to_use="",
                visibility="ryzhuk_internal",
                status="approved",
            )
        ]


def test_memory_index_searches_metadata_only():
    result = MemoryIndex(Repo()).search(query="login authentication")
    assert result
    assert result[0].ref.startswith("memory://")
    assert "Login helper" in result[0].text
