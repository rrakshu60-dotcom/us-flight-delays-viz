"""Generates story/index.html: a self-contained interactive data story (Plotly) whose data and narrative are injected
from the aggregates — nothing in the page is typed in by hand."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

TEMPLATE = Path(__file__).with_name("story_template.html")


def _records(df: pd.DataFrame, cols=None):
    d = df[cols] if cols else df
    return json.loads(d.to_json(orient="records", date_format="iso", double_precision=6))


def build(t: dict, narrative: dict, cfg, out: Path) -> Path:
    s = cfg.s
    data = {
        "kpis": _records(t["kpis"])[0],
        "byHour": _records(t["by_hour"]),
        "byCarrierHour": _records(t["by_carrier_hour"], ["carrier", "carrier_name", "dep_hour", "flights", "on_time_rate"]),
        "byWeekdayHour": _records(t["by_weekday_hour"], ["day_of_week", "weekday", "dep_hour", "flights", "on_time_rate"]),
        "byCarrier": _records(t["by_carrier"], ["carrier", "carrier_name", "flights", "on_time_rate", "ci_low", "ci_high", "cancel_rate", "avg_delay_when_delayed"]),
        "byMonth": _records(t["by_month"], ["month", "flights", "on_time_rate", "cancel_rate"]),
        "byCarrierMonth": _records(t["by_carrier_month"], ["carrier", "month", "flights", "on_time_rate"]),
        "byCause": _records(t["by_cause"]) if "by_cause" in t else [],
        "byCarrierCause": _records(t["by_carrier_cause"]) if "by_carrier_cause" in t else [],
        "cancellations": _records(t["cancellations_by_month_reason"]) if "cancellations_by_month_reason" in t else [],
        "airports": _records(t["by_airport"][t["by_airport"].ranked], ["code", "name", "city", "state", "flights", "dep_delayed_rate", "on_time_rate", "taxi_out_mean"]),
        "distribution": _records(t["arrival_delay_distribution"]),
        "weekdays": [s["weekday_labels"][k] for k in sorted(s["weekday_labels"], key=int)],
        "causeLabels": s["delay_cause_labels"],
        "settings": s["story"] | {"threshold": cfg.thr, "source": s["source"]["kaggle_dataset"]},
    }
    html = TEMPLATE.read_text()
    html = html.replace("__PLOTLY_CDN__", s["story"]["plotly_cdn"])
    html = html.replace("__DATA__", json.dumps(data).replace("</", "<\\/"))
    html = html.replace("__NARRATIVE__", json.dumps(narrative).replace("</", "<\\/"))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html)
    return out
