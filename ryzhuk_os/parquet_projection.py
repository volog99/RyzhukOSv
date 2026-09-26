"""Proiezione analitica Parquet degli eventi (Task D3).

pyarrow è opzionale: senza di esso, la proiezione non è disponibile e il sistema
continua a funzionare in modalità degradata (SQLite resta l'indice primario).
"""

from __future__ import annotations

import importlib.util


def parquet_available() -> bool:
    return importlib.util.find_spec("pyarrow") is not None


def to_parquet(events: list[dict]) -> bytes:
    import pyarrow as pa
    import pyarrow.parquet as pq

    table = pa.Table.from_pylist(events)
    buffer = pa.BufferOutputStream()
    pq.write_table(table, buffer)
    return buffer.getvalue().to_pybytes()


def from_parquet(data: bytes) -> list[dict]:
    import pyarrow as pa
    import pyarrow.parquet as pq

    table = pq.read_table(pa.BufferReader(data))
    return table.to_pylist()
