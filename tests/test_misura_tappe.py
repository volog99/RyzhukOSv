"""scripts/misura_tappe.py: solo transcript finti in tmp_path, nessun dato reale."""

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("misura_tappe", ROOT / "scripts" / "misura_tappe.py")
mt = importlib.util.module_from_spec(_spec)
sys.modules["misura_tappe"] = mt  # le dataclass cercano il modulo per nome
_spec.loader.exec_module(mt)


def _turno(mid, ctx, letta, chiamate, ts="2026-12-10T10:00:00Z"):
    blocchi = [
        {"type": "tool_use", "id": cid, "name": nome, "input": ingresso}
        for cid, nome, ingresso in chiamate
    ]
    uso = {
        "input_tokens": ctx - letta,
        "cache_read_input_tokens": letta,
        "cache_creation_input_tokens": 0,
    }
    return {
        "type": "assistant",
        "timestamp": ts,
        "message": {"id": mid, "usage": uso, "content": blocchi},
    }


def _risultato(cid, testo):
    return {
        "type": "user",
        "message": {"content": [{"type": "tool_result", "tool_use_id": cid, "content": testo}]},
    }


def _agente(cartella, nome, righe, meta):
    d = cartella / "sessione" / "subagents"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"agent-{nome}.jsonl").write_text(
        "\n".join(json.dumps(r) for r in righe) + "\n", encoding="utf-8"
    )
    (d / f"agent-{nome}.meta.json").write_text(json.dumps(meta), encoding="utf-8")


def test_misura_turni_contesto_kb_e_quota(tmp_path):
    righe = [
        {
            "type": "user",
            "timestamp": "2026-12-10T09:59:00Z",
            "message": {"content": "incarico segreto"},
        },
        _turno(
            "m1", 20000, 0, [("c1", "Bash", {"command": "git checkout -b pv9-prova origin/main"})]
        ),
        _risultato("c1", "x" * 1000),
        _turno(
            "m2",
            40000,
            20000,
            [("c2", "Read", {"file_path": "a.py"}), ("c3", "Bash", {"command": "gh pr view 1"})],
        ),
        _risultato("c2", [{"type": "text", "text": "y" * 3000}]),
        _risultato("c3", "z" * 2000),
        _turno("m2", 40000, 20000, []),  # stesso messaggio su due righe: un turno solo
        _turno("m3", 60000, 40000, []),
        "riga non json",
    ]
    _agente(tmp_path, "a1", righe, {"agentType": "esecutore-tappa", "description": "Tappa PV9"})
    (tmp_path / "sessione" / "subagents" / "agent-a1.jsonl").open("a", encoding="utf-8").write(
        "{rotto\n"
    )
    [m] = mt.raccogli(tmp_path)
    assert (m.tappa, m.tipo, m.inizio, m.turni) == ("pv9-prova", "esecutore-tappa", "2026-12-10", 3)
    assert m.cache_letta == 60000
    assert m.kb["Read"] == 3000 and m.kb["Bash"] == 1000 and m.kb["CI"] == 2000
    assert (m.turni_con_strumenti, m.turni_una_chiamata) == (2, 1)
    t = mt.tabella([m])
    assert (
        "| pv9-prova | esecutore-tappa | 2026-12-10 | 3 | 40 | 60 | 0.06 | 3 | 1 | 2 | 0 | 50% |"
        in t
    )
    assert "segreto" not in t


def test_agenti_ripartiti_sommati_e_filtri(tmp_path):
    for nome, ts in (("a1", "2026-12-09T10:00:00Z"), ("a2", "2026-12-11T10:00:00Z")):
        _agente(
            tmp_path,
            nome,
            [_turno(f"{nome}-1", 10000, 5000, [], ts=ts)],
            {"agentType": "esecutore-tappa", "description": "Tappa X"},
        )
    _agente(
        tmp_path,
        "r1",
        [_turno("r", 8000, 0, [])],
        {"agentType": "revisore-pr", "description": "Rev"},
    )
    tutte = mt.per_tappa(mt.raccogli(tmp_path))
    assert [(g.tappa, g.tipo, g.turni) for g in tutte] == [
        ("Tappa X", "esecutore-tappa", 2),
        ("Rev", "revisore-pr", 1),
    ]
    assert [m.inizio for m in mt.raccogli(tmp_path, da="2026-12-10", tipo="esecutore-tappa")] == [
        "2026-12-11"
    ]
    assert mt.raccogli(tmp_path, min_turni=2) == []


def test_valori_vuoti_non_rompono(tmp_path):
    _agente(tmp_path, "vuoto", [], {})
    d = tmp_path / "sessione" / "subagents"
    (d / "agent-senza-meta.jsonl").write_text(
        json.dumps(_turno("m", 1000, 0, [])) + "\n", encoding="utf-8"
    )
    (d / "agent-meta-rotto.meta.json").write_text("{", encoding="utf-8")
    (d / "agent-meta-rotto.jsonl").write_text(
        json.dumps(_turno("n", 0, 0, [])) + "\n", encoding="utf-8"
    )
    misure = mt.raccogli(tmp_path)
    assert sorted(m.tappa for m in misure) == ["?", "?"]
    assert "| ? | ? |" in mt.tabella(misure)
    assert mt.tabella([]).count("\n") == 1
    assert mt.main(["--cartella", str(tmp_path / "manca")]) == 1
    assert mt.main(["--cartella", str(tmp_path)]) == 0
