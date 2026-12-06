"""Serve the rotating Production Performance display from the local DuckDB baseline."""

import os
from datetime import timedelta
from pathlib import Path

import streamlit as st

from src.config import DATABASE
from src.methodology import challenge_payload
from src.operations_pages import downtime, overview, products, rejects, reliability, shifts
from src.presentation import dashboard_html
from src.queries import Analytics, Filters

WINDOW_DAYS = 7
DAY_SECONDS = 1
ABOUT_SECONDS = 5
PAGES = (
    ("Overview", "Overview", overview),
    ("Shifts", "OEE by shift", shifts),
    ("Products", "OEE by product", products),
    ("Rejects", "Primary reject reasons", rejects),
    ("Downtime", "Downtime & loss analysis", downtime),
    ("Reliability", "Equipment reliability", reliability),
)


def main():
    st.set_page_config(page_title="Production Performance", layout="wide")
    database = Path(os.getenv("MANUFACTURING_DATABASE", str(DATABASE)))
    if not database.is_file():
        st.error("Build the local DuckDB database first with `python -m src.etl`.")
        return

    with Analytics(database) as analytics:
        _, latest, lookups = analytics.scope()
        if latest is None:
            st.info("The baseline contains no production dates.")
            return
        window = Filters(latest - timedelta(days=WINDOW_DAYS - 1), latest)
        pages = [{"label": label, "title": title, **render(analytics, window, lookups)}
                 for label, title, render in PAGES]
        audit = challenge_payload(analytics)
    pages.append({"label": "About", "title": "About & methodology"})
    payload = {"pages": pages, "daySeconds": DAY_SECONDS, "aboutSeconds": ABOUT_SECONDS, "audit": audit}

    st.html("""
        <style>
            [data-testid="stHeader"] { display: none; }
            [data-testid="stMainBlockContainer"] { padding: 0; max-width: none; }
            iframe[data-testid="stIFrame"] { display: block; width: 100%; height: 100dvh !important; border: 0; }
            [data-testid="stMain"] { overflow: hidden; }
        </style>
    """)
    st.iframe(dashboard_html(payload), height="stretch", tab_index=0)


if __name__ == "__main__":
    main()
