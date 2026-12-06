"""Serialize the dashboard and the Plotly runtime into a self-contained frame."""

import json
from functools import lru_cache
from pathlib import Path

import pandas as pd
from plotly.offline import get_plotlyjs
from plotly.utils import PlotlyJSONEncoder

PALETTE = ("#63E6BF", "#75A8FF", "#F7BE7A", "#C3A8FF", "#F09ABD")
INK = "#EDF4FF"
MUTED = "#ACC0D9"
ASSETS = Path(__file__).resolve().parent / "assets"


def number(value, decimals=0, unit=""):
    return "N/A" if pd.isna(value) else f"{value:,.{decimals}f}{unit}"


def percent(value):
    return "N/A" if pd.isna(value) else f"{value:.2%}"


@lru_cache(maxsize=1)
def dashboard_assets():
    files = ("dashboard.html", "dashboard.css", "methodology.html", "dashboard.js")
    return (*(ASSETS.joinpath(file).read_text(encoding="utf-8") for file in files), get_plotlyjs())


def dashboard_html(payload):
    template, styles, methodology, controller, plotly = dashboard_assets()
    # Only the local assets supply executable code. Encode source labels and data as JSON.
    data = json.dumps(payload, cls=PlotlyJSONEncoder, separators=(",", ":"))
    data = data.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    return (template.replace("<!--stylesheet-->", f"<style>{styles}</style>")
            .replace("<!--methodology-->", methodology)
            .replace("<!--runtime-->", f'<script type="application/json" id="dashboard-data">{data}</script>'
                     f"<script>{plotly}</script><script>{controller}</script>"))
