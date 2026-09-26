"""Arena: il confronto affiancato diventa una classifica.

Scegliere «questa risposta e' meglio di quella» e' un giudizio, e un giudizio
isolato non dice nulla su chi e' piu' bravo in generale. L'arena mette in fila
quei giudizi: ogni preferenza dichiarata in un confronto e' un incontro, i
rating si muovono con la formula di Elo, e dopo poche partite esce una
classifica fondata sulle scelte vere, non sul listino ne' sulla scheda
tecnica.

Il vincitore di un confronto batte tutti gli altri partecipanti: un solo
incontro per ogni perdente, cosi' un confronto a tre non vale piu' di tre
confronti a due.
"""

from __future__ import annotations

INITIAL = 1500.0
K_FACTOR = 32.0


def expected(rating_a: float, rating_b: float) -> float:
    """Quanto e' probabile che A batta B, dati i due rating (fra 0 e 1)."""
    return 1.0 / (1.0 + 10.0 ** ((rating_b - rating_a) / 400.0))


def duel(rating_a: float, rating_b: float, winner_is_a: bool) -> tuple[float, float]:
    """I due rating dopo un incontro senza pareggio.

    Vince A: A sale e B scende in proporzione a quanto il risultato era
    inatteso; una vittoria scontata muove poco, una sorpresa muove tanto.
    La somma dei due rating non cambia: il punteggio si sposta, non si crea.
    """
    score_a = 1.0 if winner_is_a else 0.0
    delta = K_FACTOR * (score_a - expected(rating_a, rating_b))
    return rating_a + delta, rating_b - delta
