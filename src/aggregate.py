"""Builds the tidy aggregate extracts used by the story page, Tableau and Power BI (all small CSVs)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .config import Config


from scipy.stats import norm

Z95 = float(norm.ppf(0.975))


def wilson(k, n, z=Z95):
    k, n = np.asarray(k, float), np.asarray(n, float)
    p = np.divide(k, n, out=np.zeros_like(k), where=n > 0)
    den = 1 + z ** 2 / n
    c = (p + z ** 2 / (2 * n)) / den
    h = z * np.sqrt(p * (1 - p) / n + z ** 2 / (4 * n ** 2)) / den
    return c - h, c + h


def _rates(g):
    out = g.agg(flights=("cancelled", "size"), cancelled=("cancelled", "sum"), diverted=("diverted", "sum"),
                completed=("completed", "sum"), on_time=("on_time", "sum"), delayed=("delayed", "sum"),
                arr_delay_mean=("arr_delay", "mean"), dep_delay_mean=("dep_delay", "mean"))
    out["on_time_rate"] = out.on_time / out.flights
    out["cancel_rate"] = out.cancelled / out.flights
    out["delayed_rate"] = out.delayed / out.flights
    return out


def build(df: pd.DataFrame, cfg: Config, carriers: pd.DataFrame, airports: pd.DataFrame) -> dict[str, pd.DataFrame]:
    s, r = cfg.s, cfg.s["ranking"]
    cause_cols = [c for c in s["delay_cause_labels"] if df[c].notna().any()]
    names = dict(zip(carriers.code, carriers.name))
    wk = {int(k): v for k, v in s["weekday_labels"].items()}
    t = {}

    k = _rates(df.assign(_=1).groupby("_")).iloc[0]
    delayed = df[df.delayed == 1]
    t["kpis"] = pd.DataFrame([{
        "flights": int(k.flights), "on_time_rate": k.on_time_rate, "cancel_rate": k.cancel_rate,
        "divert_rate": k.diverted / k.flights, "delayed_rate": k.delayed_rate,
        "avg_delay_when_delayed": delayed.arr_delay.mean(), "median_delay_when_delayed": delayed.arr_delay.median(),
        "total_delay_hours": delayed.arr_delay.sum() / 60, "carriers": df.carrier.nunique(),
        "airports": df.loc[df.airport_code_valid, "origin"].nunique(), "first_date": df.date.min().date(),
        "last_date": df.date.max().date(), "threshold_min": cfg.thr}])

    a = _rates(df.groupby("carrier", observed=True)).reset_index()
    a["carrier_name"] = a.carrier.map(names).fillna(a.carrier)
    a["ci_low"], a["ci_high"] = wilson(a.on_time, a.flights)
    a["avg_delay_when_delayed"] = df[df.delayed == 1].groupby("carrier", observed=True).arr_delay.mean().reindex(a.carrier).values
    t["by_carrier"] = a.sort_values("on_time_rate", ascending=False)

    m = _rates(df.groupby("month")).reset_index(); t["by_month"] = m
    am = _rates(df.groupby(["carrier", "month"], observed=True)).reset_index()
    am["carrier_name"] = am.carrier.map(names).fillna(am.carrier); t["by_carrier_month"] = am

    d = _rates(df.groupby("date")).reset_index(); t["by_date"] = d

    wh = _rates(df.groupby(["day_of_week", "dep_hour"], observed=True)).reset_index()
    wh["weekday"] = wh.day_of_week.astype(int).map(wk); t["by_weekday_hour"] = wh

    h = _rates(df.groupby("dep_hour", observed=True)).reset_index()
    dd = df[df.delayed == 1]
    if cause_cols:
        cs = dd.groupby("dep_hour", observed=True)[cause_cols].sum()
        h = h.merge((cs.div(cs.sum(axis=1), axis=0)).add_prefix("share_").reset_index(), on="dep_hour", how="left")
    t["by_hour"] = h
    ch = _rates(df.groupby(["carrier", "dep_hour"], observed=True)).reset_index()
    ch["carrier_name"] = ch.carrier.map(names).fillna(ch.carrier); t["by_carrier_hour"] = ch

    if cause_cols:
        tot = dd[cause_cols].sum()
        c = pd.DataFrame({"cause_key": tot.index, "delay_minutes": tot.values})
        c["cause"] = c.cause_key.map(s["delay_cause_labels"]); c["share"] = c.delay_minutes / c.delay_minutes.sum()
        t["by_cause"] = c.sort_values("delay_minutes", ascending=False)
        cc = dd.groupby("carrier", observed=True)[cause_cols].sum()
        cc = cc.div(df.groupby("carrier", observed=True).size(), axis=0)          # minutes per scheduled flight
        cc = cc.rename(columns=s["delay_cause_labels"]).reset_index().melt("carrier", var_name="cause", value_name="minutes_per_flight")
        cc["carrier_name"] = cc.carrier.map(names).fillna(cc.carrier); t["by_carrier_cause"] = cc
        cm = dd.groupby("month")[cause_cols].sum().rename(columns=s["delay_cause_labels"]).reset_index() \
            .melt("month", var_name="cause", value_name="delay_minutes")
        t["by_month_cause"] = cm

    if df.cancel_reason_label.notna().any():
        cr = df[df.cancelled == 1].groupby(["month", "cancel_reason_label"], observed=True).size().rename("cancellations").reset_index()
        t["cancellations_by_month_reason"] = cr

    ok = df[df.airport_code_valid]
    ap = _rates(ok.groupby("origin", observed=True)).reset_index().rename(columns={"origin": "code"})
    ap["dep_delayed_rate"] = ok.groupby("origin", observed=True).dep_delayed.mean().reindex(ap.code).values
    ap["taxi_out_mean"] = ok.groupby("origin", observed=True).taxi_out.mean().reindex(ap.code).values
    ap = ap.merge(airports, on="code", how="left")
    ap["ranked"] = ap.flights >= r["min_flights_airport"]
    t["by_airport"] = ap.sort_values("flights", ascending=False)

    rt = _rates(ok.groupby(["origin", "dest"], observed=True)).reset_index()
    rt = rt[rt.flights >= r["min_flights_route"]]
    rt["route"] = rt.origin.astype(str) + "→" + rt.dest.astype(str)
    t["by_route"] = rt.sort_values("delayed_rate", ascending=False)

    comp = df[df.completed == 1].arr_delay.dropna()
    inner = sorted(set(s["distribution_edges_minutes"]) | {cfg.thr})
    edges = [-np.inf, *inner, np.inf]

    def label(lo, hi):
        if hi <= 0:
            return f"early {abs(hi):g}+" if lo == -np.inf else f"early {abs(hi):g}-{abs(lo):g}"
        return f"{hi:g}+" if hi == np.inf else f"{lo:g}-{hi:g}" if lo >= 0 else f"<{hi:g}"
    lab = [label(lo, hi) for lo, hi in zip(edges[:-1], edges[1:])]
    lower = edges[:-1]
    b = pd.cut(comp, edges, labels=lab, right=False)
    hist = b.value_counts().reindex(lab)
    late_min = comp.clip(lower=0).groupby(b, observed=False).sum().reindex(lab)
    t["arrival_delay_distribution"] = pd.DataFrame({"bucket": lab, "lower_edge": lower, "flights": hist.values,
                                                    "share": hist.values / hist.sum(), "late_minutes": late_min.values,
                                                    "is_late": [lo >= cfg.thr for lo in lower], "is_early": [lo < 0 for lo in lower]})
    return t


def save(t: dict[str, pd.DataFrame], cfg: Config, extra_dirs=()):
    for d in [cfg.processed, *extra_dirs]:
        d.mkdir(parents=True, exist_ok=True)
        for k, v in t.items():
            v.to_csv(d / f"{k}.csv", index=False, float_format="%.6g")
