"""Consistency checks for the generated Power BI Project (powerbi/).

The JSON files are additionally validated against Microsoft's published PBIR schemas
(https://github.com/microsoft/json-schemas) — see powerbi/README.md. These tests check what a schema can't:
that every field a visual uses, and every reference inside every DAX measure, exists in the model.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "powerbi"


@pytest.fixture(scope="module")
def project():
    subprocess.run([sys.executable, str(REPORT / "build_pbip.py")], check=True, capture_output=True)
    model = json.loads((REPORT / "FlightDelays.SemanticModel/model.bim").read_text(encoding="utf-8"))["model"]
    visuals = [json.loads(p.read_text(encoding="utf-8"))
               for p in (REPORT / "FlightDelays.Report/definition/pages").glob("*/visuals/*/visual.json")]
    pages = [json.loads(p.read_text(encoding="utf-8"))
             for p in (REPORT / "FlightDelays.Report/definition/pages").glob("*/page.json")]
    return model, visuals, pages


def _catalog(model):
    cols = {(t["name"], c["name"]): c for t in model["tables"] for c in t.get("columns", [])}
    meas = {m["name"]: t["name"] for t in model["tables"] for m in t.get("measures", [])}
    return cols, meas


def _fields(obj):
    """Yield every Column / Measure reference anywhere in a report JSON document."""
    if isinstance(obj, dict):
        for kind in ("Column", "Measure"):
            if kind in obj and isinstance(obj[kind], dict) and "Property" in obj[kind]:
                yield kind, obj[kind]["Expression"]["SourceRef"]["Entity"], obj[kind]["Property"]
        for v in obj.values():
            yield from _fields(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _fields(v)


def test_every_visual_field_exists_in_model(project):
    model, visuals, pages = project
    cols, meas = _catalog(model)
    missing = []
    for doc in visuals + pages:
        for kind, table, prop in _fields(doc):
            ok = (table, prop) in cols if kind == "Column" else meas.get(prop) == table
            if not ok:
                missing.append((kind, table, prop))
    assert not missing, missing


def test_all_dax_references_resolve(project):
    model, _, _ = project
    cols, meas = _catalog(model)
    tables = {t["name"] for t in model["tables"]}
    problems = []
    for t in model["tables"]:
        for m in t.get("measures", []):
            expr = m["expression"] if isinstance(m["expression"], str) else "\n".join(m["expression"])
            expr = re.sub(r"//[^\n]*", "", expr)
            expr = re.sub(r'"[^"]*"', '""', expr)
            for tbl, c in re.findall(r"(?:'([^']+)'|\b([A-Za-z_]\w*))\[([^\]]+)\]", expr) and [
                    (a or b, c) for a, b, c in re.findall(r"(?:'([^']+)'|\b([A-Za-z_]\w*))\[([^\]]+)\]", expr)]:
                if tbl not in tables or ((tbl, c) not in cols and meas.get(c) != tbl):
                    problems.append((m["name"], f"{tbl}[{c}]"))
            bare = re.sub(r"(?:'[^']+'|\b[A-Za-z_]\w*)\[[^\]]+\]", "", expr)
            for ref in re.findall(r"\[([^\]]+)\]", bare):
                if ref not in meas and not ref.startswith("@"):
                    problems.append((m["name"], f"[{ref}]"))
            assert expr.count("(") == expr.count(")"), m["name"]
    assert not problems, problems


def test_relationships_and_sort_columns(project):
    model, _, _ = project
    cols, _ = _catalog(model)
    for r in model.get("relationships", []):
        a, b = cols[(r["fromTable"], r["fromColumn"])], cols[(r["toTable"], r["toColumn"])]
        assert a["dataType"] == b["dataType"], r
    for t in model["tables"]:
        for c in t.get("columns", []):
            if "sortByColumn" in c:
                assert (t["name"], c["sortByColumn"]) in cols


def test_model_matches_extracts_and_dax_library(project):
    model, _, _ = project
    names = {m["name"] for t in model["tables"] for m in t.get("measures", [])}
    assert len(names) >= 15
    import pandas as pd
    header = list(pd.read_csv(ROOT / "tableau/data/by_carrier_month.csv", nrows=1).columns)
    t = next(t for t in model["tables"] if t["name"] == "by_carrier_month")
    assert [c["name"] for c in t["columns"]] == header
