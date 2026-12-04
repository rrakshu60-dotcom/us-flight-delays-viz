"""Generate the Power BI Project powerbi/FlightDelays.pbip from the pipeline's extracts.

  * tables and column types   <- tableau/data/*.csv (the same extracts the story and Tableau use)
  * Power Query (M)           <- generated per table: CSV load + explicit types inferred from the data
  * measures                  <- powerbi/measures.dax (names, expressions, folders, formats)
  * theme                     <- powerbi/flight_delays_theme.json
  * page titles               <- reports/narrative.json (computed by the pipeline)

Run:  python powerbi/build_pbip.py
Open: powerbi/FlightDelays.pbip in Power BI Desktop, set the ProjectFolder parameter, Refresh.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(__file__).resolve().parent
DATA_REL = "tableau/data"
DATA = ROOT / DATA_REL
NAME = "FlightDelays"
SM_DIR, RP_DIR = OUT / f"{NAME}.SemanticModel", OUT / f"{NAME}.Report"
SCHEMA = "https://developer.microsoft.com/json-schemas/fabric"
V_REPORT, V_PAGE, V_VISUAL = "3.0.0", "2.0.0", "2.3.0"
PAGE_W, PAGE_H = 1280, 720
NARRATIVE = json.loads((ROOT / "reports/narrative.json").read_text(encoding="utf-8"))
TABLES = ["by_carrier_month", "by_carrier_hour", "by_weekday_hour", "by_airport", "by_cause", "by_carrier_cause",
          "cancellations_by_month_reason", "kpis"]
SORT_BY = {("by_weekday_hour", "weekday"): "day_of_week"}


# --------------------------------------------------------------------------- model
def tom_type(s: pd.Series) -> str:
    if pd.api.types.is_bool_dtype(s):
        return "boolean"
    if pd.api.types.is_integer_dtype(s):
        return "int64"
    if pd.api.types.is_float_dtype(s):
        return "double"
    return "string"


M_TYPE = {"boolean": "type logical", "int64": "Int64.Type", "double": "type number", "string": "type text"}


def parse_measures() -> list[dict]:
    """A measure starts with 'Name = ...' at column 0 right after a blank/comment line (so VAR/RETURN lines inside a
    multi-line expression are never mistaken for a new measure); '// Format:' and '// -- Folder:' annotate it."""
    out, folder, cur, boundary = [], "", None, True
    for line in (OUT / "measures.dax").read_text(encoding="utf-8").splitlines():
        if m := re.match(r"^// -- Folder: (.+?) -+\s*$", line):
            folder, cur, boundary = m.group(1).strip(), None, True
            continue
        if m := re.match(r"^// Format: (\S+)", line):
            if cur is not None:
                cur["format"] = m.group(1)
            cur, boundary = None, True
            continue
        if not line.strip() or (line.startswith("//") and cur is None):
            boundary = boundary or not line.strip() or cur is None
            if not line.strip():
                cur = None
            continue
        m = re.match(r"^([A-Za-z][^=]*?)\s*=\s*(.*)$", line)
        if boundary and m and not re.match(r"^(VAR|RETURN)\b", line):
            cur = {"name": m.group(1).strip(), "lines": [m.group(2)] if m.group(2).strip() else [],
                   "folder": folder, "format": None}
            out.append(cur)
            boundary = False
            continue
        if cur is not None:
            cur["lines"].append(line)
    for m in out:
        m["expression"] = m.pop("lines")
    return out


def build_model() -> dict:
    tables = []
    for t in TABLES:
        df = pd.read_csv(DATA / f"{t}.csv")
        types = {c: tom_type(df[c]) for c in df.columns}
        type_list = ", ".join(f'{{"{c}", {M_TYPE[ty]}}}' for c, ty in types.items())
        m = ["let",
             f'    Source   = Csv.Document(File.Contents(ProjectFolder & "{DATA_REL.replace("/", chr(92))}\\{t}.csv"), '
             '[Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),',
             "    Promoted = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),",
             f'    Typed    = Table.TransformColumnTypes(Promoted, {{{type_list}}}, "en-US")',
             "in", "    Typed"]
        cols = []
        for c, ty in types.items():
            col = {"name": c, "dataType": ty, "sourceColumn": c, "summarizeBy": "none"}
            if (t, c) in SORT_BY:
                col["sortByColumn"] = SORT_BY[(t, c)]
            if c in ("lat", "lon"):
                col["dataCategory"] = "Latitude" if c == "lat" else "Longitude"
            cols.append(col)
        tables.append({"name": t, "columns": cols,
                       "partitions": [{"name": t, "mode": "import", "source": {"type": "m", "expression": m}}]})
    tables.append({
        "name": "AirlinePicker",
        "columns": [{"name": "carrier_name", "dataType": "string", "type": "calculatedTableColumn",
                     "isNameInferred": True, "isDataTypeInferred": True, "sourceColumn": "[carrier_name]",
                     "summarizeBy": "none"}],
        "partitions": [{"name": "AirlinePicker", "mode": "import", "source": {"type": "calculated", "expression":
                        'SELECTCOLUMNS ( DISTINCT ( by_carrier_month[carrier_name] ), "carrier_name", '
                        'by_carrier_month[carrier_name] )'}}],
    })
    measures = []
    for m in parse_measures():
        d = {"name": m["name"], "expression": m["expression"] if len(m["expression"]) > 1 else m["expression"][0].strip()}
        if m["format"]:
            d["formatString"] = m["format"]
        if m["folder"]:
            d["displayFolder"] = m["folder"]
        measures.append(d)
    tables.append({"name": "_Measures",
                   "columns": [{"name": "Column", "dataType": "string", "isHidden": True, "sourceColumn": "Column"}],
                   "partitions": [{"name": "_Measures", "mode": "import", "source": {"type": "m", "expression": [
                       "let", "    Source = #table(type table [Column = text], {})", "in", "    Source"]}}],
                   "measures": measures})
    return {"compatibilityLevel": 1567, "model": {
        "culture": "en-US", "defaultPowerBIDataSourceVersion": "powerBI_V3", "sourceQueryCulture": "en-US",
        "dataAccessOptions": {"legacyRedirects": True, "returnErrorValuesAsNull": True},
        "tables": tables,
        "relationships": [],  # each extract is a separate grain (like the Tableau sources): no joins
        "expressions": [{"name": "ProjectFolder", "kind": "m", "expression": [
            '"C:\\Projects\\us-flight-delays-viz\\" meta [IsParameterQuery = true, Type = "Text", '
            'IsParameterQueryRequired = true]'], "annotations": [{"name": "PBI_ResultType", "value": "Text"}]}],
        "annotations": [{"name": "__PBI_TimeIntelligenceEnabled", "value": "0"},
                        {"name": "PBI_QueryOrder", "value": json.dumps(["ProjectFolder"] + TABLES + ["_Measures"])}]}}


# --------------------------------------------------------------------------- report helpers
def lit(v):
    s = ("true" if v else "false") if isinstance(v, bool) else "'" + str(v).replace("'", "''") + "'"
    return {"expr": {"Literal": {"Value": s}}}


def col(t, c):
    return {"Column": {"Expression": {"SourceRef": {"Entity": t}}, "Property": c}}


def mea(n):
    return {"Measure": {"Expression": {"SourceRef": {"Entity": "_Measures"}}, "Property": n}}


def proj(f):
    k = "Column" if "Column" in f else "Measure"
    e, p = f[k]["Expression"]["SourceRef"]["Entity"], f[k]["Property"]
    return {"field": f, "queryRef": f"{e}.{p}", "nativeQueryRef": p}


def uid(*parts):
    return hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()[:20]


def visual(page, idx, vtype, pos, roles, title, alt, objects=None, sort=None):
    x, y, w, h = pos
    v = {"visualType": vtype,
         "query": {"queryState": {r: {"projections": [proj(f) for f in fs]} for r, fs in roles.items()}},
         "visualContainerObjects": {"title": [{"properties": {"show": lit(True), "text": lit(title)}}],
                                    "general": [{"properties": {"altText": lit(alt)}}]}}
    if sort:
        v["query"]["sortDefinition"] = {"sort": [{"field": sort[0], "direction": sort[1]}], "isDefaultSort": False}
    if objects:
        v["objects"] = objects
    return {"$schema": f"{SCHEMA}/item/report/definition/visualContainer/{V_VISUAL}/schema.json",
            "name": uid(page, idx),
            "position": {"x": x, "y": y, "z": idx * 1000, "width": w, "height": h, "tabOrder": idx * 1000},
            "visual": v}


def card(page, idx, pos, m, label):
    return visual(page, idx, "card", pos, {"Values": [mea(m)]}, label, f"{label} (card)")


def colour_by(measure):
    return {"dataPoint": [{"properties": {"fill": {"solid": {"color": {"expr": mea(measure)}}}},
                           "selector": {"data": [{"dataViewWildcard": {"matchingOption": 1}}]}}]}


def build_pages():
    pages = []

    def page(name, display, vs):
        pages.append(({"$schema": f"{SCHEMA}/item/report/definition/page/{V_PAGE}/schema.json", "name": name,
                       "displayName": display, "displayOption": "FitToPage", "height": PAGE_H, "width": PAGE_W}, vs))

    picker = visual("overview", 1, "slicer", (980, 8, 284, 64), {"Values": [col("AirlinePicker", "carrier_name")]},
                    "Highlight an airline", "Slicer that highlights one airline",
                    # the slicer header repeats the raw column name; the visual title is the readable label
                    objects={"data": [{"properties": {"mode": lit("Dropdown")}}],
                             "header": [{"properties": {"show": lit(False)}}],
                             "selection": [{"properties": {"singleSelect": lit(True)}}]})
    page("overview", "Overview", [
        picker,
        card("overview", 2, (16, 8, 300, 96), "Flights", "Flights"),
        card("overview", 3, (328, 8, 300, 96), "On-time Rate", "On-time rate"),
        card("overview", 4, (640, 8, 328, 96), "Cancel Rate", "Cancellation rate"),
        visual("overview", 5, "clusteredBarChart", (16, 116, 620, 588),
               {"Category": [col("by_carrier_month", "carrier_name")], "Y": [mea("On-time Rate")]},
               NARRATIVE.get("title_carriers", "On-time rate by airline"), "Bar chart of on-time rate by airline",
               objects=colour_by("Highlight Colour"), sort=(mea("On-time Rate"), "Descending")),
        visual("overview", 6, "lineChart", (644, 116, 620, 290),
               {"Category": [col("by_carrier_month", "month")], "Y": [mea("On-time Rate")]},
               NARRATIVE.get("title_season", "On-time rate by month"), "Line chart of on-time rate by month"),
        visual("overview", 7, "tableEx", (644, 414, 620, 290),
               {"Values": [col("by_carrier_month", "carrier_name"), mea("Flights"), mea("On-time Rate"),
                           mea("Wilson Low"), mea("Wilson High"), mea("Gap vs Network (pp)")]},
               "Airlines with 95% Wilson intervals", "Table of airlines with on-time rate and confidence interval"),
    ])
    page("time_of_day", "Time of Day", [
        visual("time_of_day", 1, "lineChart", (16, 16, 1248, 340),
               {"Category": [col("by_carrier_hour", "dep_hour")], "Y": [mea("On-time Rate by Hour")]},
               NARRATIVE.get("title_hour", "On-time rate by departure hour"),
               "Line chart of on-time rate by scheduled departure hour"),
        visual("time_of_day", 2, "clusteredColumnChart", (16, 364, 1248, 340),
               {"Category": [col("by_weekday_hour", "weekday")], "Y": [mea("Not On-time Rate (weekday x hour)")]},
               "Share of flights not on time, by weekday", "Column chart of the not-on-time share by weekday"),
    ])
    page("causes", "Causes", [
        visual("causes", 1, "clusteredBarChart", (16, 16, 600, 340),
               {"Category": [col("by_cause", "cause")], "Y": [mea("Share of Delay Minutes")]},
               NARRATIVE.get("title_causes", "Share of delay minutes by cause"),
               "Bar chart of the share of delay minutes by cause", sort=(mea("Share of Delay Minutes"), "Descending")),
        visual("causes", 2, "barChart", (628, 16, 636, 688),
               {"Category": [col("by_carrier_cause", "carrier_name")], "Series": [col("by_carrier_cause", "cause")],
                "Y": [mea("Delay Minutes per Flight")]},
               "Delay minutes per scheduled flight, by airline and cause",
               "Stacked bar chart of delay minutes per flight by airline and cause",
               sort=(mea("Delay Minutes per Flight"), "Descending")),
        visual("causes", 3, "columnChart", (16, 364, 600, 340),
               {"Category": [col("cancellations_by_month_reason", "month")],
                "Series": [col("cancellations_by_month_reason", "cancel_reason_label")], "Y": [mea("Cancellations")]},
               "Cancellations by month and reason", "Stacked column chart of cancellations by month and reason"),
    ])
    page("airports", "Airports", [
        visual("airports", 1, "scatterChart", (16, 16, 760, 688),
               {"Category": [col("by_airport", "code")], "X": [mea("Airport Longitude")], "Y": [mea("Airport Latitude")],
                "Size": [mea("Airport Flights")]},
               "Airports positioned by coordinates (bubble = flights)",
               "Bubble chart of airports by longitude and latitude, sized by flights"),
        visual("airports", 2, "tableEx", (784, 16, 480, 688),
               {"Values": [col("by_airport", "code"), col("by_airport", "city"), mea("Airport Flights"),
                           mea("Departure Delayed Rate")]},
               "Departure delays by airport", "Table of airports with flights and departure-delay rate",
               sort=(mea("Airport Flights"), "Descending")),
    ])
    return pages


def write_json(p: Path, obj):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main():
    for d in (SM_DIR, RP_DIR):
        if d.exists():
            shutil.rmtree(d)
    write_json(OUT / f"{NAME}.pbip", {"$schema": f"{SCHEMA}/pbip/pbipProperties/1.0.0/schema.json", "version": "1.0",
                                      "artifacts": [{"report": {"path": f"{NAME}.Report"}}],
                                      "settings": {"enableAutoRecovery": True}})
    write_json(SM_DIR / "definition.pbism", {"$schema": f"{SCHEMA}/item/semanticModel/definitionProperties/1.0.0/schema.json",
                                             "version": "4.2", "settings": {}})
    write_json(SM_DIR / "model.bim", build_model())
    write_json(RP_DIR / "definition.pbir", {"$schema": f"{SCHEMA}/item/report/definitionProperties/2.0.0/schema.json",
                                            "version": "4.0",
                                            "datasetReference": {"byPath": {"path": f"../{NAME}.SemanticModel"}}})
    theme = OUT / "flight_delays_theme.json"
    (RP_DIR / "StaticResources/RegisteredResources").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(theme, RP_DIR / "StaticResources/RegisteredResources" / theme.name)
    d = RP_DIR / "definition"
    write_json(d / "version.json", {"$schema": f"{SCHEMA}/item/report/definition/versionMetadata/1.0.0/schema.json",
                                    "version": "2.0.0"})
    write_json(d / "report.json", {
        "$schema": f"{SCHEMA}/item/report/definition/report/{V_REPORT}/schema.json",
        "themeCollection": {"customTheme": {"name": theme.name, "type": "RegisteredResources", "reportVersionAtImport":
                                            {"visual": V_VISUAL, "page": V_PAGE, "report": V_REPORT}}},
        "resourcePackages": [{"name": "RegisteredResources", "type": "RegisteredResources",
                              "items": [{"name": theme.name, "path": theme.name, "type": "CustomTheme"}]}]})
    pages = build_pages()
    write_json(d / "pages/pages.json", {"$schema": f"{SCHEMA}/item/report/definition/pagesMetadata/1.0.0/schema.json",
                                        "pageOrder": [p["name"] for p, _ in pages], "activePageName": pages[0][0]["name"]})
    for p, vs in pages:
        write_json(d / "pages" / p["name"] / "page.json", p)
        for v in vs:
            write_json(d / "pages" / p["name"] / "visuals" / v["name"] / "visual.json", v)
    (OUT / ".gitignore").write_text("**/.pbi/localSettings.json\n**/.pbi/cache.abf\n", encoding="utf-8")
    print(f"Wrote {OUT / (NAME + '.pbip')}: {len(pages)} pages, {sum(len(v) for _, v in pages)} visuals")


if __name__ == "__main__":
    main()
