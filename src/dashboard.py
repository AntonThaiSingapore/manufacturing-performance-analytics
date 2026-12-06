"""Build the shared data payload for the Streamlit app and static dashboard."""

from datetime import timedelta

from src.methodology import challenge_payload
from src.operations_pages import downtime, overview, products, rejects, reliability, shifts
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


def dashboard_payload(database):
    with Analytics(database) as analytics:
        _, latest, lookups = analytics.scope()
        if latest is None:
            return None
        window = Filters(latest - timedelta(days=WINDOW_DAYS - 1), latest)
        pages = [{"label": label, "title": title, **render(analytics, window, lookups)}
                 for label, title, render in PAGES]
        audit = challenge_payload(analytics)
    pages.append({"label": "About", "title": "About & methodology"})
    return {"pages": pages, "daySeconds": DAY_SECONDS, "aboutSeconds": ABOUT_SECONDS, "audit": audit}
