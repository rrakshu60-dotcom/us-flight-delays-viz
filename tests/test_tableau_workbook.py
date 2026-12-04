"""Consistency checks for the generated Tableau workbook (tableau/FlightDelays.twbx).

The XML follows the file format Tableau Desktop 2025.1 saves (tableau/README.md). These tests cover what an
XSD cannot: field references, calculated-field inputs, sheet references, packaged data, and that the
re-aggregatable formulas reproduce the pipeline's KPIs.
"""
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
TAB = ROOT / "tableau"


@pytest.fixture(scope="module")
def wb():
    subprocess.run([sys.executable, str(TAB / "build_workbook.py")], check=True, capture_output=True)
    return ET.parse(TAB / "FlightDelays.twb").getroot()


def _sources(wb):
    out = {}
    for ds in wb.find("datasources"):
        cols = {c.get("name") for c in ds.findall("column")}
        rel = ds.find("connection/relation")
        out[ds.get("name")] = {"cols": cols, "rel": rel, "conn": ds.find("connection/named-connections/named-connection/connection")}
    return out


def test_every_shelf_and_encoding_reference_resolves(wb):
    sources = _sources(wb)
    problems = []
    for ws in wb.find("worksheets"):
        view = ws.find("table/view")
        declared = {}
        for dep in view.findall("datasource-dependencies"):
            ds = dep.get("datasource")
            cols = {c.get("name") for c in dep.findall("column")}
            insts = {i.get("name"): i.get("column") for i in dep.findall("column-instance")}
            for name, col in insts.items():
                if col not in cols or col not in sources[ds]["cols"]:
                    problems.append((ws.get("name"), "instance without column", name))
            declared[ds] = insts
        texts = [ws.findtext("table/rows") or "", ws.findtext("table/cols") or ""]
        texts += [e.get("column") for e in ws.findall("table/panes/pane/encodings/*")]
        texts += [s.get(a) for s in view.findall("computed-sort") for a in ("column", "using")]
        texts += [f.get("column") for f in view.findall("filter")]
        texts += [c.text for c in view.findall("slices/column")]
        for t in texts:
            for ds, inst in re.findall(r"\[([^\]]+)\]\.(\[[^\]]+\])", t):
                if inst not in declared.get(ds, {}):
                    problems.append((ws.get("name"), "unresolved", f"[{ds}].{inst}"))
    assert not problems, problems


def test_calculated_fields_only_use_existing_columns(wb):
    sources = _sources(wb)
    params = sources["Parameters"]["cols"]
    for name, s in sources.items():
        if name == "Parameters":
            continue
        for col in wb.find("datasources").find(f"datasource[@name='{name}']").findall("column"):
            calc = col.find("calculation")
            if calc is None:
                continue
            f = re.sub(r"'[^']*'|\"[^\"]*\"", "", calc.get("formula"))
            for p in re.findall(r"\[Parameters\]\.(\[[^\]]+\])", f):
                assert p in params, (name, p)
            f = re.sub(r"\[Parameters\]\.\[[^\]]+\]", "", f)
            for ref in re.findall(r"\[[^\]]+\]", f):
                assert ref in s["cols"], (col.get("caption"), ref)


def test_dashboards_and_windows_reference_real_sheets(wb):
    sheets = {w.get("name") for w in wb.find("worksheets")}
    boards = {d.get("name") for d in wb.find("dashboards")}
    for z in wb.iter("zone"):
        if z.get("name"):
            assert z.get("name") in sheets
    for w in wb.find("windows"):
        assert w.get("name") in sheets | boards
        for vp in w.iter("viewpoint"):
            assert vp.get("name") in sheets
    points = list(wb.iter("story-point"))
    assert points, "the workbook has no story"
    for p in points:
        assert p.get("captured-sheet") in sheets

def test_file_format_matches_a_tableau_2025_save(wb):
    """Version 18.1 with a feature manifest; every column listed in the relation, the metadata records and the
    object graph; no element that only Tableau 2026.1+ understands."""
    assert wb.get("version") == wb.get("original-version") == "18.1"
    manifest = [m.tag for m in wb.find("document-format-change-manifest")]
    assert "SheetIdentifierTracking" in manifest and "ManifestByVersion" not in manifest
    assert wb.find("explain-data") is None and wb[-1].tag == "windows"
    for ds in wb.find("datasources"):
        if ds.get("name") == "Parameters":
            continue
        assert ds.get("version") == "18.1"
        rel = [c.get("name") for c in ds.find("connection/relation/columns")]
        meta = [m.findtext("remote-name") for m in ds.findall("connection/metadata-records/metadata-record")]
        graph = [c.get("name") for c in ds.find("object-graph/objects/object/properties/relation/columns")]
        cols = {c.get("name") for c in ds.findall("column")}
        assert rel == meta == graph, ds.get("caption")
        assert all(f"[{c}]" in cols for c in rel), ds.get("caption")
        obj = ds.find("object-graph/objects/object").get("id")
        assert f"[__tableau_internal_object_id__].[{obj}]" in cols
    for vp in wb.iter("viewpoint"):
        assert vp.find("zoom").get("type") == "entire-view"
    # Tableau 2026.x rejects the old layout percentage attributes, and 2024.2-2025.x does not need them
    for lay in wb.iter("layout"):
        assert not {"dim-percentage", "measure-percentage"} & set(lay.attrib)


def test_packaged_data_matches_connections(wb):
    sources = _sources(wb)
    with zipfile.ZipFile(TAB / "FlightDelays.twbx") as z:
        names = set(z.namelist())
        for name, s in sources.items():
            if s["conn"] is None:
                continue
            path = f"{s['conn'].get('directory')}/{s['conn'].get('filename')}"
            assert path in names
            header = z.read(path).decode("utf-8").splitlines()[0].split(",")
            assert header == [c.get("name") for c in s["rel"].find("columns")]


def test_reaggregated_rates_reproduce_pipeline_kpis():
    """[On-time rate] = SUM(on_time)/SUM(flights) on any extract must equal the network KPI."""
    kpi = pd.read_csv(TAB / "data/kpis.csv").iloc[0]
    for f in ["by_carrier.csv", "by_carrier_hour.csv", "by_carrier_month.csv", "by_weekday_hour.csv"]:
        d = pd.read_csv(TAB / "data" / f)
        assert d["on_time"].sum() / d["flights"].sum() == pytest.approx(kpi["on_time_rate"], abs=1e-4), f
        assert d["cancelled"].sum() / d["flights"].sum() == pytest.approx(kpi["cancel_rate"], abs=1e-4), f
    cause = pd.read_csv(TAB / "data/by_hour_cause.csv")
    assert cause.groupby("dep_hour")["share"].sum().round(6).between(0.999, 1.001).all()


def test_every_data_source_has_a_matching_hyper_extract(wb, tmp_path):
    """Tableau Public only accepts extracts: each data source must carry one, packaged in the .twbx, with the same
    columns and row count as its CSV."""
    from tableauhyperapi import Connection, HyperProcess, TableName, Telemetry
    with zipfile.ZipFile(TAB / "FlightDelays.twbx") as z:
        z.extractall(tmp_path)
    with HyperProcess(Telemetry.DO_NOT_SEND_USAGE_DATA_TO_TABLEAU) as hyper:
        for ds in wb.find("datasources"):
            if ds.get("name") == "Parameters":
                continue
            ext = ds.find("extract/connection")
            assert ext is not None and ext.get("class") == "hyper", ds.get("caption")
            csv_conn = ds.find("connection/named-connections/named-connection/connection")
            csv = pd.read_csv(tmp_path / csv_conn.get("directory") / csv_conn.get("filename"))
            with Connection(hyper.endpoint, tmp_path / ext.get("dbname")) as con:
                table = TableName("Extract", "Extract")
                cols = [c.name.unescaped for c in con.catalog.get_table_definition(table).columns]
                n = con.execute_scalar_query(f"SELECT COUNT(*) FROM {table}")
            assert cols == list(csv.columns), ds.get("caption")
            assert n == len(csv), ds.get("caption")
            meta = [m.findtext("remote-name") for m in ext.findall("metadata-records/metadata-record")]
            assert meta == cols
