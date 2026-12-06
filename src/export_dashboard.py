"""Export the daily dashboard as a self-contained static site."""

import argparse
import os
from pathlib import Path

from src.config import DATABASE, ROOT
from src.dashboard import dashboard_payload
from src.presentation import dashboard_html


def export_dashboard(database, output):
    if not Path(database).is_file():
        raise ValueError(f"Database not found at {database}. Run python -m src.etl first.")
    payload = dashboard_payload(database)
    if payload is None:
        raise ValueError("The baseline contains no production dates.")
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(dashboard_html(payload), encoding="utf-8")
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=os.getenv("MANUFACTURING_DATABASE", DATABASE))
    parser.add_argument("--output", type=Path, default=ROOT / "dist" / "index.html")
    args = parser.parse_args()
    try:
        output = export_dashboard(args.database, args.output)
    except ValueError as error:
        parser.error(str(error))
    print(f"Exported dashboard to {output}")


if __name__ == "__main__":
    main()
