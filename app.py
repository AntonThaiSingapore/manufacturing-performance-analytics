"""Serve the rotating Production Performance display from the local DuckDB baseline."""

import os
from pathlib import Path

import streamlit as st

from src.config import DATABASE
from src.dashboard import dashboard_payload
from src.presentation import dashboard_html


def main():
    st.set_page_config(page_title="Production Performance", layout="wide")
    database = Path(os.getenv("MANUFACTURING_DATABASE", str(DATABASE)))
    if not database.is_file():
        st.error("Build the local DuckDB database first with `python -m src.etl`.")
        return

    payload = dashboard_payload(database)
    if payload is None:
        st.info("The baseline contains no production dates.")
        return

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
