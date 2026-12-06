from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
SQL = ROOT / "sql"
DATABASE = DATA / "database" / "manufacturing.duckdb"
CONFIRMED_FAILURE_CODES = frozenset({"D02", "D08"})
