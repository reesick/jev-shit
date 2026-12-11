"""
jev_cot.lab.store
=================
The one database JEV Lab reads its data from: a SQLite file (``data/jev.db`` by default,
override with ``JEV_DB_PATH``).

* ``kb_passages``            the RAG knowledge base for Ask JEV and the Prompt Layer (5 domains)
* ``<use_case>__<table>``    every table of every use case (institution, marketing, healthcare)
* ``_columns``               the Python type of each column, so rows load back exactly as written

The database is built from the deterministic generators on first use (``ensure()``), so a fresh
checkout needs no download. ``uv run python -m jev_cot.lab.store --rebuild`` rebuilds it. The BM25
indexes are built in memory from these rows when the server starts.
"""

from __future__ import annotations

import os
import sqlite3
import sys
import threading
from pathlib import Path
from typing import Any, get_type_hints

ROOT = Path(__file__).resolve().parents[3]
_LOCK = threading.Lock()


def db_path() -> Path:
    return Path(os.environ.get("JEV_DB_PATH") or ROOT / "data" / "jev.db")


def _connect() -> sqlite3.Connection:
    p = db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(p)
    con.row_factory = sqlite3.Row
    return con


def _sql_type(v: Any) -> str:
    # Numeric columns get no declared type (BLOB affinity), so SQLite keeps each value exactly as
    # written: an INTEGER or REAL column would coerce a column that mixes 85 and 85.5.
    return "" if isinstance(v, (bool, int, float)) else "TEXT"


def _write_table(con: sqlite3.Connection, name: str, rows: list[dict[str, Any]]) -> None:
    con.execute(f'DROP TABLE IF EXISTS "{name}"')
    con.execute("DELETE FROM _columns WHERE tbl = ?", (name,))
    if not rows:
        return
    cols = list(rows[0].keys())
    kinds = {
        c: next((type(r[c]).__name__ for r in rows if r.get(c) is not None), "str") for c in cols
    }
    sample = {c: next((r[c] for r in rows if r.get(c) is not None), "") for c in cols}
    con.execute(
        f'CREATE TABLE "{name}" ({", ".join(f"{chr(34)}{c}{chr(34)} {_sql_type(sample[c])}" for c in cols)})'
    )
    con.executemany(
        f'INSERT INTO "{name}" VALUES ({", ".join("?" * len(cols))})',
        [tuple(r.get(c) for c in cols) for r in rows],
    )
    con.executemany(
        "INSERT INTO _columns VALUES (?, ?, ?, ?)",
        [(name, i, c, kinds[c]) for i, c in enumerate(cols)],
    )


def _read_table(con: sqlite3.Connection, name: str) -> list[dict[str, Any]]:
    cols = con.execute(
        "SELECT col, kind FROM _columns WHERE tbl = ? ORDER BY pos", (name,)
    ).fetchall()
    if not cols:
        return []
    bools = {c["col"] for c in cols if c["kind"] == "bool"}
    names = [c["col"] for c in cols]
    out = []
    for row in con.execute(
        f'SELECT {", ".join(chr(34) + n + chr(34) for n in names)} FROM "{name}" ORDER BY rowid'
    ):
        d = dict(zip(names, tuple(row)))
        for b in bools:
            if d[b] is not None:
                d[b] = bool(d[b])
        out.append(d)
    return out


def kb_rows() -> list[dict[str, Any]]:
    from jev_cot.lab.domains import DOMAINS

    rows = []
    for dom, d in DOMAINS.items():
        for di, (doc, texts) in enumerate(d["docs"].items()):
            for j, t in enumerate(texts):
                rows.append({"id": f"{dom}-{di}-{j}", "domain": dom, "doc": doc, "text": t})
    return rows


def build() -> Path:
    """(Re)write the whole database from the generators."""
    import jev_cot.lab.usecases  # noqa: F401  (registers every use case)
    from jev_cot.lab.usecases.base import REGISTRY

    with _LOCK, _connect() as con:
        con.execute(
            "CREATE TABLE IF NOT EXISTS _columns (tbl TEXT, pos INTEGER, col TEXT, kind TEXT)"
        )
        _write_table(con, "kb_passages", kb_rows())
        for uc_id, uc in REGISTRY.items():
            data = uc.build_data(uc.seed)
            for name, rows in data.tables().items():
                _write_table(con, f"{uc_id}__{name}", rows)
        con.commit()
    return db_path()


def ensure() -> Path:
    p = db_path()
    if not p.exists():
        build()
    return p


def load_kb() -> list[dict[str, Any]]:
    ensure()
    with _connect() as con:
        return _read_table(con, "kb_passages")


def load_use_case(uc: Any) -> Any:
    """The use case's data object, read from the database (built on first use)."""
    ensure()
    with _connect() as con:
        prefix = f"{uc.id}__"
        names = [
            r["name"] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")
        ]
        tables = {n[len(prefix) :]: _read_table(con, n) for n in names if n.startswith(prefix)}
    if not tables:  # a database from before this use case existed
        build()
        return load_use_case(uc)
    cls = get_type_hints(uc.build_data)["return"]
    return cls(**tables)


def summary() -> dict[str, Any]:
    """What is in the database, for the System page."""
    p = ensure()
    with _connect() as con:
        names = [
            r["name"]
            for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name != '_columns' ORDER BY name"
            )
        ]
        counts = {n: con.execute(f'SELECT COUNT(*) FROM "{n}"').fetchone()[0] for n in names}
    groups: dict[str, dict[str, int]] = {}
    for n, c in counts.items():
        g, _, t = n.partition("__") if "__" in n else ("knowledge_base", "", n)
        groups.setdefault(g, {})[t] = c
    return {"path": str(p), "size_mb": round(p.stat().st_size / 1e6, 2), "tables": groups}


if __name__ == "__main__":
    if "--rebuild" in sys.argv or not db_path().exists():
        print("built", build())
    import json

    print(json.dumps(summary(), indent=2))
