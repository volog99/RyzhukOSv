"""Gli exporter di dataset manifest-driven (Task D8).

Ogni tipo di dataset (SFT, DPO, coding, tool, memory, Governor, office, voice
autorizzato, negative experience) formatta i record idonei in esempi. Solo i
record `training_eligible` (già filtrati a monte) vengono esportati.
"""

from __future__ import annotations

KINDS = (
    "sft",
    "dpo",
    "coding",
    "tool",
    "memory",
    "governor",
    "office",
    "voice",
    "negative",
)

_FORMATTERS = {
    "sft": lambda r: {"instruction": r.text, "response": ""},
    "coding": lambda r: {"task": r.text, "patch": "", "tests": []},
    "tool": lambda r: {"query": r.text, "tool": "", "params": {}},
    "memory": lambda r: {"query": r.text, "relevant": [], "irrelevant": []},
    "governor": lambda r: {"objective": r.text, "decomposition": [], "result": ""},
    "office": lambda r: {"scenario": r.text, "steps": []},
    "voice": lambda r: {"transcript": r.text, "correction": ""},
    "negative": lambda r: {"failure": r.text, "correction": ""},
}


def export(records, kind: str) -> list[dict]:
    if kind not in KINDS:
        raise ValueError("unknown dataset kind: " + kind)
    formatter = _FORMATTERS[kind]
    return [formatter(r) for r in records]


def export_dpo(chosen, rejected) -> list[dict]:
    """Coppie di preferenza: la risposta preferita rispetto a quella rifiutata."""
    pairs = []
    for chosen_record, rejected_record in zip(chosen, rejected):
        pairs.append(
            {
                "prompt": chosen_record.text,
                "chosen": chosen_record.text,
                "rejected": rejected_record.text,
            }
        )
    return pairs
