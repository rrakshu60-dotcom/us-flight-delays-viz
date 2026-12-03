"""Extract (chunked), repair airport codes, derive analysis fields. Works for any BTS-style on-time file mapped in config."""
from __future__ import annotations

import re

import numpy as np
import pandas as pd

from .config import Config

NUMERIC = ["dep_delay", "taxi_out", "arr_delay", "distance", "diverted", "cancelled", "delay_air_system",
           "delay_security", "delay_carrier", "delay_late_aircraft", "delay_weather"]


class SchemaError(ValueError):
    pass


def extract(cfg: Config, path=None) -> tuple[pd.DataFrame, list]:
    cols = cfg.s["columns"]
    path = path or cfg.raw("flights_file")
    header = pd.read_csv(path, nrows=0).columns.str.strip().tolist()
    missing = [k for k in cfg.s["required"] if cols[k] not in header]
    if missing:
        raise SchemaError(f"required columns missing: {[(k, cols[k]) for k in missing]} — edit config/settings.json → columns")
    present = {v: k for k, v in cols.items() if v in header}
    log = [("optional columns absent", ", ".join(k for k, v in cols.items() if v not in header) or "none")]
    parts = []
    for ch in pd.read_csv(path, usecols=lambda c: c.strip() in present, dtype=str, chunksize=cfg.s["source"]["chunksize"],
                          keep_default_na=False):
        ch.columns = [present[c.strip()] for c in ch.columns]
        for c in NUMERIC:
            if c in ch:
                ch[c] = pd.to_numeric(ch[c], errors="coerce").astype("float32")
        for c in ["year", "month", "day", "day_of_week"]:
            if c in ch:
                ch[c] = pd.to_numeric(ch[c], errors="coerce").astype("Int16")
        parts.append(ch)
    df = pd.concat(parts, ignore_index=True)
    for c in NUMERIC:
        if c not in df:
            df[c] = np.float32(np.nan)
    log.append(("rows read", f"{len(df):,}"))
    return df, log


def repair_airport_codes(df: pd.DataFrame, cfg: Config, log: list) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Some months publish numeric airport IDs instead of IATA codes. Detect such months automatically and rebuild a
    crosswalk by matching the same scheduled flight (carrier + flight no. + scheduled time) in valid months.
    A numeric ID is mapped only if ≥ min_vote_share of matched flights agree; one IATA code per ID (highest votes wins)."""
    ac = cfg.s["airport_code"]
    pat = re.compile(ac["valid_pattern"])
    valid = df.origin.str.match(pat) & df.dest.str.match(pat)
    share = (~valid).groupby(df.month).mean()
    bad_months = share[share > ac["repair_month_if_invalid_share_above"]].index.tolist()
    log.append(("months with non-IATA airport codes", ", ".join(map(str, bad_months)) or "none"))
    cw = pd.DataFrame(columns=["num", "iata", "votes", "share"])
    if not bad_months:
        return df, cw
    keys = [k for k in ac["crosswalk_keys"] if k in df]
    bad = df.month.isin(bad_months) & ~valid
    w = ac.get("reference_window_months")
    near = df.month.isin({m + d for m in bad_months for d in range(-w, w + 1)}) if w else True
    ref = df[valid & ~df.month.isin(bad_months) & near]
    votes = []
    for side in ["origin", "dest"]:
        m = df.loc[bad, keys + [side]].merge(ref[keys + [side]].drop_duplicates(), on=keys, suffixes=("_num", "_iata"))
        votes.append(m.rename(columns={f"{side}_num": "num", f"{side}_iata": "iata"})[["num", "iata"]])
    v = pd.concat(votes).value_counts().rename("votes").reset_index()
    v["share"] = v.votes / v.groupby("num").votes.transform("sum")
    best = v.sort_values("votes", ascending=False).drop_duplicates("num")
    best = best[best.share >= ac["crosswalk_min_vote_share"]].drop_duplicates("iata")
    cw = best.reset_index(drop=True)
    lut = dict(zip(cw.num, cw.iata))
    for side in ["origin", "dest"]:
        is_num = bad & ~df[side].str.match(pat)
        df.loc[is_num, side] = df.loc[is_num, side].map(lut).fillna(df.loc[is_num, side])
    still = df.month.isin(bad_months) & ~(df.origin.str.match(pat) & df.dest.str.match(pat))
    log.append(("airport IDs mapped by crosswalk", f"{len(cw)} IDs; {1 - still.sum() / max(bad.sum(), 1):.2%} of affected flights repaired"))
    log.append(("flights still with unmapped airport code", f"{int(still.sum()):,} (kept for airline/time views, excluded from airport views)"))
    df["airport_code_valid"] = ~still & df.origin.str.match(pat) & df.dest.str.match(pat)
    return df, cw


def hhmm_to_hour(s: pd.Series) -> pd.Series:
    v = pd.to_numeric(s, errors="coerce")
    return (v // 100 % 24).astype("Int8")


def transform(df: pd.DataFrame, cfg: Config, log: list) -> pd.DataFrame:
    if "airport_code_valid" not in df:
        pat = cfg.s["airport_code"]["valid_pattern"]
        df["airport_code_valid"] = df.origin.str.match(pat) & df.dest.str.match(pat)
    df["date"] = pd.to_datetime(dict(year=df.year, month=df.month, day=df.day), errors="coerce")
    bad = df.date.isna().sum()
    if bad:
        log.append(("invalid dates dropped", f"{bad:,}")); df = df[df.date.notna()]
    if "day_of_week" not in df or df.day_of_week.isna().all():
        df["day_of_week"] = (df.date.dt.dayofweek + 1).astype("Int16")
    df["dep_hour"] = hhmm_to_hour(df.sched_dep)
    df["cancelled"] = df.cancelled.fillna(0).astype("int8")
    df["diverted"] = df.diverted.fillna(0).astype("int8")
    df["completed"] = ((df.cancelled == 0) & (df.diverted == 0)).astype("int8")
    thr = cfg.thr
    # DOT definition: on time = arrived < threshold minutes late; cancelled/diverted are not on time
    df["on_time"] = ((df.completed == 1) & (df.arr_delay < thr)).astype("int8")
    df["delayed"] = ((df.completed == 1) & (df.arr_delay >= thr)).astype("int8")
    df["dep_delayed"] = ((df.cancelled == 0) & (df.dep_delay >= thr)).astype("int8")
    labels = cfg.s.get("cancel_reason_labels", {})
    df["cancel_reason_label"] = df.cancel_reason.map(labels) if "cancel_reason" in df else pd.NA
    for c in ["carrier", "origin", "dest"]:
        df[c] = df[c].astype("category")
    missing_arr = ((df.completed == 1) & df.arr_delay.isna()).sum()
    log.append(("completed flights with no arrival delay", f"{missing_arr:,}"))
    log.append(("rows analysed", f"{len(df):,}"))
    return df


def load_lookups(cfg: Config):
    lc = cfg.s["lookup_columns"]
    car = pd.read_csv(cfg.raw("carriers_file"), dtype=str).rename(columns={v: k for k, v in lc["carriers"].items()})
    ap = pd.read_csv(cfg.raw("airports_file"), dtype=str).rename(columns={v: k for k, v in lc["airports"].items()})
    for c in ["lat", "lon"]:
        ap[c] = pd.to_numeric(ap[c], errors="coerce")
    return car[["code", "name"]], ap[[c for c in ["code", "name", "city", "state", "lat", "lon"] if c in ap]]
