"""Turns the aggregates into narrative sentences. Wording depends on the direction/size of each result,
so the text stays correct when the data (year, carriers, threshold) changes."""
from __future__ import annotations

import pandas as pd


def pct(x, d=0):
    return f"{x * 100:.{d}f}%"


def build(t: dict[str, pd.DataFrame], cfg) -> dict[str, str]:
    k = t["kpis"].iloc[0]
    thr = int(k.threshold_min)
    n = {}
    period = f"{pd.Timestamp(k.first_date):%b %Y} – {pd.Timestamp(k.last_date):%b %Y}"
    n["subtitle"] = (f"{int(k.flights):,} US domestic flights · {int(k.carriers)} airlines · {int(k.airports)} airports · {period}. "
                     f"A flight is on time if it arrives less than {thr} minutes late (US DOT definition); cancelled and diverted flights are not on time.")
    n["kpi_lede"] = (f"{pct(k.on_time_rate)} of flights were on time. The {pct(k.delayed_rate)} that arrived late were late by "
                     f"{k.avg_delay_when_delayed:.0f} minutes on average (median {k.median_delay_when_delayed:.0f}), adding up to "
                     f"{k.total_delay_hours / 1e6:.2f} million aircraft-hours of arrival delay. {pct(k.cancel_rate, 1)} of flights were cancelled.")

    h = t["by_hour"]; hb = h[h.flights >= h.flights.max() * 0.05]            # ignore near-empty night hours
    first, last = hb.iloc[0], hb.iloc[-1]
    worst = hb.loc[hb.on_time_rate.idxmin()]
    trend = "falls" if last.on_time_rate < first.on_time_rate else "rises"
    n["hour"] = (f"On-time performance {trend} through the day: {pct(first.on_time_rate)} of {int(first.dep_hour):02d}:00 departures arrive on time, "
                 f"bottoming out at {pct(worst.on_time_rate)} for {int(worst.dep_hour):02d}:00 departures.")
    if "share_delay_late_aircraft" in h:
        la0, la1 = hb.share_delay_late_aircraft.iloc[0], hb.loc[hb.on_time_rate.idxmin(), "share_delay_late_aircraft"]
        n["cascade"] = (f"The reason is a cascade: early in the day, late-arriving aircraft cause {pct(la0)} of delay minutes; by "
                        f"{int(worst.dep_hour):02d}:00 they cause {pct(la1)}. Each delay is passed on to the aircraft's next flight."
                        if la1 > la0 else
                        f"Late-arriving aircraft cause {pct(la0)} of early-morning delay minutes and {pct(la1)} at {int(worst.dep_hour):02d}:00.")
        n["advice"] = f"Practical takeaway: book the earliest departures of the day; it is {(first.on_time_rate - worst.on_time_rate) * 100:.0f} points more likely to arrive on time than the worst slot."

    wh = t["by_weekday_hour"]; whb = wh[wh.flights >= wh.flights.quantile(0.25)]
    b, w = whb.loc[whb.on_time_rate.idxmax()], whb.loc[whb.on_time_rate.idxmin()]
    n["title_hour"] = "Delays snowball through the day" if trend == "falls" else "Punctuality improves through the day"
    n["heatmap"] = f"Best slot: {b.weekday} {int(b.dep_hour):02d}:00 ({pct(b.on_time_rate)} on time). Worst: {w.weekday} {int(w.dep_hour):02d}:00 ({pct(w.on_time_rate)})."

    c = t["by_carrier"]
    top, bot = c.iloc[0], c.iloc[-1]
    overlap = not (top.ci_low > c.iloc[1].ci_high)
    n["title_carriers"] = f"Airlines are not equal: a {(top.on_time_rate - bot.on_time_rate) * 100:.0f}-point spread"
    n["carriers"] = (f"{top.carrier_name} is the most punctual airline ({pct(top.on_time_rate, 1)} on time), {bot.carrier_name} the least "
                     f"({pct(bot.on_time_rate, 1)}): a {(top.on_time_rate - bot.on_time_rate) * 100:.0f}-point gap. The 95% intervals are narrow "
                     f"(every airline flew at least {int(c.flights.min()):,} flights), so " + ("the ranking at the top is statistically clear." if not overlap else
                                                                       "but the top two overlap and should be read as tied."))
    if "by_cause" in t:
        cs = t["by_cause"]
        ctrl = cs[cs.cause_key.isin(["delay_carrier", "delay_late_aircraft"])].share.sum()
        wshare = cs.set_index("cause_key").share.get("delay_weather", 0)
        n["title_causes"] = ("Most delay is home-made, not weather" if ctrl > 0.5 and wshare < cs.share.max()
                             else f"{cs.iloc[0].cause} drives most delay")
        n["causes"] = (f"{cs.iloc[0].cause} is the largest cause of delay minutes ({pct(cs.iloc[0].share)}), followed by "
                       f"{cs.iloc[1].cause.lower()} ({pct(cs.iloc[1].share)}). Extreme weather accounts for only "
                       f"{pct(cs.set_index('cause_key').share.get('delay_weather', 0))}. About {pct(ctrl)} of delay minutes are attributed to "
                       "the airline itself or to delay carried over from the aircraft's previous flight.")
    m = t["by_month"]
    bm, wm = m.loc[m.on_time_rate.idxmax()], m.loc[m.on_time_rate.idxmin()]
    mc = m.loc[m.cancel_rate.idxmax()]
    mn = lambda i: pd.Timestamp(2000, int(i), 1).strftime("%B")  # noqa: E731
    n["title_season"] = f"Seasons: {mn(wm.month)} is the worst month, {mn(bm.month)} the best"
    n["season"] = (f"{mn(bm.month)} is the most reliable month ({pct(bm.on_time_rate)} on time), {mn(wm.month)} the least ({pct(wm.on_time_rate)}). "
                   f"Cancellations peak in {mn(mc.month)} ({pct(mc.cancel_rate, 1)} of flights).")
    if "cancellations_by_month_reason" in t:
        cr = t["cancellations_by_month_reason"]; cm = cr[cr.month == mc.month].set_index("cancel_reason_label").cancellations
        n["season"] += f" In that month {cm.idxmax().lower()} causes {pct(cm.max() / cm.sum())} of cancellations."
    ap = t["by_airport"]; ap = ap[ap.ranked]
    ba, wa = ap.loc[ap.dep_delayed_rate.idxmin()], ap.loc[ap.dep_delayed_rate.idxmax()]
    corr = ap[["flights", "dep_delayed_rate"]].corr(method="spearman").iloc[0, 1]
    n["airports"] = (f"Among the {len(ap)} airports with at least {cfg.s['ranking']['min_flights_airport']:,} departures, {ba['name']} ({ba.code}) has the "
                     f"fewest delayed departures ({pct(ba.dep_delayed_rate)}) and {wa['name']} ({wa.code}) the most ({pct(wa.dep_delayed_rate)}). "
                     + ("Bigger airports are not systematically worse" if abs(corr) < 0.3 else
                        ("Busier airports tend to have more delays" if corr > 0 else "Busier airports tend to have fewer delays"))
                     + f" (Spearman ρ = {corr:.2f} between departures and delay rate).")
    dist = t["arrival_delay_distribution"]
    early = dist[dist.is_early.astype(bool)].share.sum()
    long_m = cfg.s.get("long_delay_minutes", 60)
    tail = dist[dist.lower_edge >= long_m]
    big, big_min = tail.share.sum(), tail.late_minutes.sum() / dist.late_minutes.sum()
    n["distribution"] = (f"Most flights are fine: {pct(early)} of completed flights arrive early. The problem is the long tail: "
                         f"only {pct(big, 1)} arrive {long_m}+ minutes late, yet they account for {pct(big_min)} of all late-arrival minutes.")
    return n
