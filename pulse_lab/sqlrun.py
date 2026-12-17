"""Run .sql files statement by statement against the local DuckDB copy and render Markdown tables."""
import re
from pathlib import Path

import duckdb

from . import config as C


def split_statements(sql: str):
    """Split on ';' at end of line. Returns [(leading comment, statement)]."""
    out = []
    for chunk in re.split(r";\s*\n", sql + "\n"):
        lines = chunk.strip("\n").splitlines()
        comments = [l[2:].strip() for l in lines if l.strip().startswith("--")]
        body = "\n".join(l for l in lines if not l.strip().startswith("--")).strip()
        if body:
            out.append((comments, body))
    return out


def fmt(v):
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v).replace("|", "\\|")


def md_table(cols, rows, limit=60):
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for r in rows[:limit]:
        lines.append("| " + " | ".join(fmt(v) for v in r) + " |")
    if len(rows) > limit:
        lines.append(f"| ... {len(rows) - limit} more rows | " + " | " * (len(cols) - 1))
    return "\n".join(lines)


def run(con, sql):
    cur = con.execute(sql)
    cols = [d[0] for d in cur.description]
    return cols, cur.fetchall()


def connect():
    if not C.DUCKDB_PATH.exists():
        raise SystemExit("data/lab.duckdb not found. Run: python -m pulse_lab.generate")
    return duckdb.connect(str(C.DUCKDB_PATH), read_only=True)


def run_file(con, path: Path):
    """Return [(comments, sql, cols, rows)] for each statement in the file."""
    return [(c, s, *run(con, s)) for c, s in split_statements(path.read_text(encoding="utf-8"))]
