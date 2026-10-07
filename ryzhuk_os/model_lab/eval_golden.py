"""Valutazione deterministica base-vs-candidato sul set golden RYZHUK (T-011c).

Il set (`data/eval/ryzhuk_golden.jsonl`, scritto dal Director) non si modifica
qui. Ogni domanda porta `must_include_any_of_each`: una lista di gruppi, ogni
gruppo con alternative separate da "|"; un gruppo è soddisfatto se la risposta
contiene, senza distinguere maiuscole/minuscole, almeno un'alternativa. Il
punteggio per domanda è gruppi soddisfatti / gruppi totali; la promozione a
Candidate rimane possibile solo se la media del candidato supera quella del
base — deciso da questo punteggio deterministico, mai da un giudice LLM.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from pathlib import Path

import httpx

DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"
DEFAULT_REPORT_DIR = Path("data") / "eval" / "reports"
AskFunc = Callable[..., str]


def load_golden(path: Path) -> list[dict]:
    rows: list[dict] = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def score_answer(answer: str, groups: list[str]) -> float:
    """Gruppi soddisfatti / gruppi totali; nessun gruppo = punteggio pieno."""
    if not groups:
        return 1.0
    text = (answer or "").lower()
    hit = 0
    for group in groups:
        alternatives = [a.strip().lower() for a in str(group).split("|") if a.strip()]
        if any(alt in text for alt in alternatives):
            hit += 1
    return hit / len(groups)


def ask_ollama(
    model: str,
    question: str,
    *,
    base_url: str = DEFAULT_OLLAMA_URL,
    timeout: float = 180.0,
) -> str:
    response = httpx.post(
        base_url.rstrip("/") + "/api/generate",
        json={"model": model, "prompt": question, "stream": False},
        timeout=timeout,
    )
    response.raise_for_status()
    return str(response.json().get("response") or "")


def evaluate_model(
    model: str,
    golden: list[dict],
    *,
    base_url: str = DEFAULT_OLLAMA_URL,
    ask: AskFunc = ask_ollama,
) -> dict:
    details: list[dict] = []
    total = 0.0
    for row in golden:
        answer = ask(model, row["question"], base_url=base_url)
        score = score_answer(answer, row.get("must_include_any_of_each") or [])
        total += score
        details.append(
            {
                "id": row.get("id", ""),
                "question": row["question"],
                "answer": answer,
                "score": round(score, 4),
            }
        )
    average = total / len(golden) if golden else 0.0
    return {"model": model, "average": round(average, 4), "details": details}


def run_comparison(
    golden_path: Path,
    base_model: str,
    candidate_model: str,
    *,
    base_url: str = DEFAULT_OLLAMA_URL,
    report_dir: Path = DEFAULT_REPORT_DIR,
    ask: AskFunc = ask_ollama,
) -> dict:
    """Valuta base e candidato sugli stessi 20 golden e scrive il report JSON."""
    golden = load_golden(golden_path)
    base_result = evaluate_model(base_model, golden, base_url=base_url, ask=ask)
    candidate_result = evaluate_model(
        candidate_model, golden, base_url=base_url, ask=ask
    )
    promotable = candidate_result["average"] > base_result["average"]
    report = {
        "goldenPath": str(golden_path),
        "baseModel": base_result,
        "candidateModel": candidate_result,
        "status": "promotable" if promotable else "rejected",
        "reason": (
            "" if promotable else "media del candidato non supera la media del base"
        ),
        "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    report_dir = Path(report_dir)
    report_dir.mkdir(parents=True, exist_ok=True)
    safe_name = candidate_model.replace(":", "_").replace("/", "_")
    report_path = report_dir / f"{safe_name}-{int(time.time())}.json"
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    report["reportPath"] = str(report_path)
    return report
