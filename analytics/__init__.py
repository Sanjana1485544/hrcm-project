"""SQL shared by the API, the Metabase dashboard and the report script.

Each file runs unchanged on PostgreSQL and SQLite.
"""
from pathlib import Path

QUERY_DIR = Path(__file__).parent / "queries"


def query_names():
    return sorted(path.stem for path in QUERY_DIR.glob("*.sql"))


def load_query(name):
    return (QUERY_DIR / f"{name}.sql").read_text(encoding="utf-8")
