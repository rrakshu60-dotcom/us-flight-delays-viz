"""Tests on a real 0.5% sample of the Kaggle file (data/sample). Config-driven behaviour is checked by editing config only."""
import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from statsmodels.stats.proportion import proportion_confint

from src import aggregate, config, etl, narrative, story

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "data/sample"


def make_cfg(tmp, edit=None, flights=None):
    shutil.copytree(ROOT / "config", tmp / "config")
    raw = tmp / "data/raw"; raw.mkdir(parents=True)
    for f in ["airlines.csv", "airports.csv"]:
        shutil.copy(SAMPLE / f, raw / f)
    shutil.copy(flights or SAMPLE / "flights_sample_raw.csv", raw / "flights.csv")
    s = json.loads((tmp / "config/settings.json").read_text())
    s["ranking"].update(min_flights_airport=100, min_flights_route=20)
    if edit:
        edit(s)
    (tmp / "config/settings.json").write_text(json.dumps(s))
    return config.load(tmp / "config", tmp)


def run(cfg):
    df, log = etl.extract(cfg)
    df, cw = etl.repair_airport_codes(df, cfg, log)
    df = etl.transform(df, cfg, log)
    car, ap = etl.load_lookups(cfg)
    return df, aggregate.build(df, cfg, car, ap), cw, log


@pytest.fixture(scope="module")
def base(tmp_path_factory):
    cfg = make_cfg(tmp_path_factory.mktemp("b"))
    return (cfg, *run(cfg))


def test_outcomes_partition_all_flights(base):
    _, df, t, _, _ = base
    k = t["kpis"].iloc[0]
    assert k.flights == len(df)
    assert (df.on_time + df.delayed + df.cancelled + df.diverted - (df.cancelled & df.diverted)).eq(1).all()
    assert k.on_time_rate + k.delayed_rate + k.cancel_rate + k.divert_rate == pytest.approx(1, abs=1e-9)


def test_wilson_matches_statsmodels():
    lo, hi = aggregate.wilson(np.array([80]), np.array([100]))
    rlo, rhi = proportion_confint(80, 100, method="wilson")
    assert lo[0] == pytest.approx(rlo) and hi[0] == pytest.approx(rhi)


def test_hhmm_parsing():
    assert etl.hhmm_to_hour(pd.Series(["0005", "2359", "2400", "1230"])).tolist() == [0, 23, 0, 12]


def test_crosswalk_recovers_known_mapping(tmp_path):
    raw = pd.read_csv(SAMPLE / "flights_sample_raw.csv", dtype=str, keep_default_na=False)
    raw = raw[raw.MONTH != "10"]
    sep = raw[raw.MONTH == "9"].copy()
    codes = sorted(set(sep.ORIGIN_AIRPORT) | set(sep.DESTINATION_AIRPORT))
    truth = {c: str(10000 + i) for i, c in enumerate(codes)}           # known numeric IDs
    fake = sep.copy(); fake["MONTH"] = "10"; fake["DAY"] = "1"
    fake["ORIGIN_AIRPORT"] = fake.ORIGIN_AIRPORT.map(truth); fake["DESTINATION_AIRPORT"] = fake.DESTINATION_AIRPORT.map(truth)
    p = tmp_path / "f.csv"; pd.concat([raw, fake]).to_csv(p, index=False)
    cfg = make_cfg(tmp_path / "c", flights=p)
    df, log = etl.extract(cfg)
    df, cw = etl.repair_airport_codes(df, cfg, log)
    inv = {v: k for k, v in truth.items()}
    assert len(cw) > 0 and all(inv[n] == i for n, i in zip(cw.num, cw.iata))   # every mapping it makes is correct
    oct_ = df[df.month == 10]
    assert oct_.origin.str.fullmatch("[A-Z]{3}").mean() > 0.95


def test_real_october_codes_detected(base):
    _, _, _, _, log = base
    assert dict(log)["months with non-IATA airport codes"] == "10"


def test_renamed_columns_via_config(tmp_path, base):
    _, _, t0, _, _ = base
    raw = pd.read_csv(SAMPLE / "flights_sample_raw.csv", dtype=str, keep_default_na=False)
    raw = raw.rename(columns={"AIRLINE": "Carrier", "ARRIVAL_DELAY": "ArrDelay", "ORIGIN_AIRPORT": "Origin"})
    p = tmp_path / "r.csv"; raw.to_csv(p, index=False)
    cfg = make_cfg(tmp_path / "c", lambda s: s["columns"].update(carrier="Carrier", arr_delay="ArrDelay", origin="Origin"), flights=p)
    _, t, _, _ = run(cfg)
    assert t["kpis"].iloc[0].on_time_rate == pytest.approx(t0["kpis"].iloc[0].on_time_rate)


def test_missing_optional_cause_columns(tmp_path):
    raw = pd.read_csv(SAMPLE / "flights_sample_raw.csv", dtype=str, keep_default_na=False)
    raw = raw.drop(columns=["AIR_SYSTEM_DELAY", "SECURITY_DELAY", "AIRLINE_DELAY", "LATE_AIRCRAFT_DELAY", "WEATHER_DELAY", "CANCELLATION_REASON"])
    p = tmp_path / "m.csv"; raw.to_csv(p, index=False)
    cfg = make_cfg(tmp_path / "c", flights=p)
    df, t, _, _ = run(cfg)
    assert "by_cause" not in t and "cancellations_by_month_reason" not in t
    n = narrative.build(t, cfg)
    assert "causes" not in n and n["hour"]
    story.build(t, n, cfg, tmp_path / "s.html")


def test_missing_required_column(tmp_path):
    raw = pd.read_csv(SAMPLE / "flights_sample_raw.csv", dtype=str, keep_default_na=False).drop(columns=["ARRIVAL_DELAY"])
    p = tmp_path / "x.csv"; raw.to_csv(p, index=False)
    with pytest.raises(etl.SchemaError):
        etl.extract(make_cfg(tmp_path / "c", flights=p))


def test_threshold_from_config(tmp_path, base):
    _, _, t0, _, _ = base
    cfg = make_cfg(tmp_path, lambda s: s.update(delay_threshold_minutes=30))
    _, t, _, _ = run(cfg)
    assert t["kpis"].iloc[0].on_time_rate > t0["kpis"].iloc[0].on_time_rate
    assert "less than 30 minutes" in narrative.build(t, cfg)["subtitle"]


def test_narrative_wording_follows_data(base):
    cfg, _, t, _, _ = base
    t2 = dict(t)
    h = t["by_hour"].copy(); h["on_time_rate"] = h.on_time_rate.values[::-1]          # reverse the daily pattern
    t2["by_hour"] = h
    assert narrative.build(t2, cfg)["title_hour"] != narrative.build(t, cfg)["title_hour"]


def test_story_has_no_unfilled_placeholders(base, tmp_path):
    cfg, _, t, _, _ = base
    html = story.build(t, narrative.build(t, cfg), cfg, tmp_path / "s.html").read_text()
    assert "__DATA__" not in html and "__NARRATIVE__" not in html and "__PLOTLY_CDN__" not in html
    data = json.loads(html.split('<script id="data" type="application/json">')[1].split("</script>")[0])
    assert data["kpis"]["flights"] == t["kpis"].iloc[0].flights
