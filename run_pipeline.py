"""python run_pipeline.py [--download] [--input flights.csv] [--config-dir DIR] [--sample-only]
Raw flights -> repaired/cleaned -> tidy aggregates (data/processed + tableau/data) -> narrative -> story/index.html + makeovers."""
import argparse
import json
import subprocess
import sys

from src import aggregate, config, etl, makeovers, narrative, story


def load_processed(cfg):
    import pandas as pd
    skip = {"airport_id_crosswalk"}
    return {f.stem: pd.read_csv(f) for f in sorted(cfg.processed.glob("*.csv")) if f.stem not in skip}


def publish(t, cfg):
    n = narrative.build(t, cfg)
    (cfg.root / "reports").mkdir(exist_ok=True)
    (cfg.root / "reports" / "narrative.json").write_text(json.dumps(n, indent=1))
    story.build(t, n, cfg, cfg.root / "story" / "index.html")
    makeovers.build(t, cfg, [cfg.root / "story" / "img", cfg.root / "reports" / "makeovers"])
    print("story ->", cfg.root / "story" / "index.html")
    # BI files are regenerated from the same extracts, so they never drift from the story
    for script in ("tableau/build_workbook.py", "powerbi/build_pbip.py"):
        subprocess.run([sys.executable, str(cfg.root / script)], check=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--input"); p.add_argument("--config-dir"); p.add_argument("--download", action="store_true")
    p.add_argument("--from-processed", action="store_true", help="rebuild story/makeovers from data/processed only (no raw data needed)")
    a = p.parse_args()
    cfg = config.load(a.config_dir)
    if a.from_processed:
        t = load_processed(cfg)
        publish(t, cfg)
        return
    if a.download:
        subprocess.run([sys.executable, "scripts/kaggle_download.py", "--config", str(cfg.root / "config/settings.json")], check=True)
    df, log = etl.extract(cfg, a.input)
    df, cw = etl.repair_airport_codes(df, cfg, log)
    df = etl.transform(df, cfg, log)
    carriers, airports = etl.load_lookups(cfg)
    t = aggregate.build(df, cfg, carriers, airports)
    aggregate.save(t, cfg, extra_dirs=[cfg.root / "tableau" / "data"])
    cw.to_csv(cfg.processed / "airport_id_crosswalk.csv", index=False)
    with open(cfg.processed / "etl_log.json", "w") as f:
        json.dump(log, f, indent=1)
    # flight-level sample for Tableau / Power BI exploration (raw grain, cleaned)
    smp = df.sample(frac=cfg.s["sample_fraction"], random_state=cfg.s["random_seed"])
    keep = ["date", "month", "day_of_week", "dep_hour", "carrier", "origin", "dest", "distance", "dep_delay", "arr_delay", "cancelled",
            "diverted", "on_time", "cancel_reason_label", *cfg.s["delay_cause_labels"].keys()]
    smp[[c for c in keep if c in smp]].to_csv(cfg.root / "tableau" / "data" / "flights_sample.csv", index=False, float_format="%.6g")
    publish(t, cfg)
    for k, v in log:
        print(f"{k:45s} {v}")


if __name__ == "__main__":
    main()
