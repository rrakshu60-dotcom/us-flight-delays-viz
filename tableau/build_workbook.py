"""Generate the Tableau workbook tableau/FlightDelays.twbx from the pipeline's extracts.

Everything is derived from the data and config:
  * data sources and column types      <- headers/values of tableau/data/*.csv
  * parameter lists (airlines)         <- tableau/data/by_carrier.csv
  * cause / cancellation colours       <- config/settings.json -> story.cause_colors / cancel_reason_colors
  * on-time threshold, ranking minimum <- config/settings.json
  * calculated fields                  <- CALCS below (same formulas as tableau/calculated_fields.md)
  * sheet and dashboard titles         <- reports/narrative.json (written by the pipeline)

The XML follows the file format Tableau Desktop 2025.1 writes (workbook version 18.1 with its feature manifest, the
object-graph data model and metadata records) with a Hyper extract in every data source, as Tableau Public
requires, so it opens in Tableau Desktop / Public 2024.2 and later; newer
releases upgrade it on open.

Run:  python tableau/build_workbook.py
"""
from __future__ import annotations

import csv
import hashlib
import json
import sys
import uuid
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
TAB = ROOT / "tableau"
DATA = TAB / "data"
OUT_TWB = TAB / "FlightDelays.twb"
OUT_TWBX = TAB / "FlightDelays.twbx"
VERSION = "18.1"
SOURCE_BUILD = "2025.1.10 (20251.25.1121.1650)"
MANIFEST = ["AccessibleZoneTabOrder", "AnimationOnByDefault", "AutoCreateAndUpdateDSDPhoneLayouts", "MarkAnimation",
            "ObjectModelEncapsulateLegacy", "ObjectModelTableType", "SchemaViewerObjectModel", "SetMembershipControl",
            "ObjectModelExtractV2", "SheetIdentifierTracking", "SortTagCleanup", "WindowsPersistSimpleIdentifiers", "ZoneFriendlyName"]
REMOTE_TYPE = {"string": 129, "integer": 20, "real": 5, "date": 133, "boolean": 11}
PKG_DIR = "Data/data"  # folder inside the .twbx that holds the CSVs
EXTRACT_DIR = "Data/Extracts"  # folder inside the .twbx that holds the Hyper extracts
EXTRACTS = TAB / "extracts"  # local build folder for the .hyper files (gitignored)
UPDATE_TIME = "01/01/2026 12:00:00 AM"
# the object graph names the extract table too; without it Tableau cannot open the extract
EXTRACT_CONTEXT = """          <properties context='extract'>
            <relation name='Extract' table='[Extract].[Extract]' type='table' />
          </properties>
"""
OUT_LIVE = TAB / "FlightDelays_live.twbx"  # same workbook with live CSV connections only
WITH_EXTRACTS = True

sys.path.insert(0, str(ROOT))
from src.config import load  # noqa: E402

SETTINGS = load().s
STORY = SETTINGS["story"]
NARRATIVE = json.loads((ROOT / "reports/narrative.json").read_text(encoding="utf-8"))

TEXT = "#191919"
MUTED = "#666666"
FOCUS, CONTEXT = "#257de0", "#c4c4c4"
SEQ_BLUE = "Flight Delays · sequential blue"


def q(s: str) -> str:
    """XML attribute escaping (Tableau writes attributes in single quotes)."""
    return escape(str(s), {"'": "&apos;", '"': "&quot;"})


def sid(*parts) -> str:
    return hashlib.md5("|".join(parts).encode()).hexdigest()


def guid(*parts) -> str:
    return "{" + str(uuid.UUID(sid(*parts))).upper() + "}"


# --------------------------------------------------------------------------- derived tidy extract
def write_hour_cause() -> None:
    """Long format of the per-hour cause shares (by_hour.csv is wide), so Tableau can colour by cause."""
    h = pd.read_csv(DATA / "by_hour.csv")
    labels = SETTINGS["delay_cause_labels"]
    rows = [{"dep_hour": r["dep_hour"], "cause": labels[k], "share": r[f"share_{k}"]}
            for _, r in h.iterrows() for k in labels if f"share_{k}" in h]
    pd.DataFrame(rows).to_csv(DATA / "by_hour_cause.csv", index=False, float_format="%.6g")
    # the distribution extract is written in bucket order; keep that order explicitly for sorting
    d = pd.read_csv(DATA / "arrival_delay_distribution.csv", keep_default_na=False)
    d.insert(0, "bucket_order", range(1, len(d) + 1))
    d.drop(columns=["lower_edge"]).to_csv(DATA / "delay_distribution.csv", index=False)


# --------------------------------------------------------------------------- data sources
class Source:
    def __init__(self, file: str, caption: str):
        self.file, self.caption = file, caption
        self.name = "federated." + sid("ds", file)[:28]
        self.conn = "textscan." + sid("tx", file)[:28]
        self.hyper = file.removesuffix(".csv") + ".hyper"
        df = pd.read_csv(DATA / file, nrows=5000, keep_default_na=False, na_values=[""])
        self.cols = []
        for c in df.columns:
            s = df[c].dropna()
            if s.astype(str).str.lower().isin(["true", "false"]).all() and len(s):
                t = "boolean"
            elif pd.api.types.is_integer_dtype(df[c]) or (pd.api.types.is_float_dtype(df[c]) and len(s) and (s % 1 == 0).all()
                                                           and not c.endswith(("rate", "share", "low", "high", "mean"))):
                t = "integer"
            elif pd.api.types.is_numeric_dtype(df[c]) or (s.astype(str).isin(["-inf", "inf"]).any()):
                t = "real"
            elif c == "date":
                t = "date"
            else:
                t = "string"
            self.cols.append((c, t))
        self.calcs: dict[str, tuple] = {}

    def coltype(self, c):
        return dict(self.cols)[c]

    def role(self, c):
        t = self.coltype(c)
        if t in ("integer", "real") and c not in KEY_DIMS:
            return "measure", "quantitative"
        if t == "date":
            return "dimension", "ordinal"
        return "dimension", ("ordinal" if t == "integer" else "nominal")


KEY_DIMS = {"dep_hour", "month", "day_of_week"}
GEO = {"lat": "[Geographical].[Latitude]", "lon": "[Geographical].[Longitude]"}

# name -> (caption, formula, datatype, role, type)
CALCS = {
    "on_time_rate": ("On-time rate", "SUM([on_time]) / SUM([flights])", "real", "measure", "quantitative"),
    "cancel_rate": ("Cancel rate", "SUM([cancelled]) / SUM([flights])", "real", "measure", "quantitative"),
    "not_on_time": ("Not on time", "1 - SUM([on_time]) / SUM([flights])", "real", "measure", "quantitative"),
    "network_rate": ("Network on-time rate", "{ FIXED : SUM([on_time]) } / { FIXED : SUM([flights]) }", "real",
                     "measure", "quantitative"),
    "gap_pp": ("Gap vs network (pp)",
               "(SUM([on_time]) / SUM([flights]) - MIN({ FIXED : SUM([on_time]) } / { FIXED : SUM([flights]) })) * 100",
               "real", "measure", "quantitative"),
    "highlight": ("Highlight", "IF [Parameters].[p_highlight] = \"(all)\" OR [carrier_name] = [Parameters].[p_highlight] "
                               "THEN \"focus\" ELSE \"context\" END", "string", "dimension", "nominal"),
    "month_name": ("Month name", "DATENAME('month', MAKEDATE(2000, [month], 1))", "string", "dimension", "ordinal"),
    "ci_low": ("CI low", "MIN([ci_low])", "real", "measure", "quantitative"),
    "ci_high": ("CI high", "MAX([ci_high])", "real", "measure", "quantitative"),
}
PCT = "p0.0%"


def is_pct(col: str) -> bool:
    return col.endswith(("_rate", "share")) or col.startswith("share_") or col in {"ci_low", "ci_high"}


def calc_id(key):
    return "Calculation_" + str(int(sid("calc", key)[:15], 16))


# --------------------------------------------------------------------------- Hyper extracts
def write_extract(src: "Source") -> int:
    """Write the CSV as a Tableau Hyper extract (table Extract.Extract) and return its row count.

    Tableau Public only accepts workbooks whose data sources are extracts, so every data source carries one.
    """
    from tableauhyperapi import (Connection, CreateMode, HyperProcess, Inserter, SqlType, TableDefinition,
                                 TableName, Telemetry)
    sql = {"string": SqlType.text(), "integer": SqlType.big_int(), "real": SqlType.double(),
           "boolean": SqlType.bool(), "date": SqlType.date()}
    df = pd.read_csv(DATA / src.file, keep_default_na=False, na_values=[""], dtype=str)
    conv = {
        "string": lambda v: v,
        "integer": lambda v: int(float(v)),
        "real": float,
        "boolean": lambda v: v.strip().lower() == "true",
        "date": lambda v: pd.Timestamp(v).date(),
    }
    rows = [[None if pd.isna(v) else conv[t](v) for v, (_, t) in zip(r, src.cols)]
            for r in df.itertuples(index=False, name=None)]
    EXTRACTS.mkdir(exist_ok=True)
    path = EXTRACTS / src.hyper
    table = TableDefinition(TableName("Extract", "Extract"),
                            [TableDefinition.Column(c, sql[t]) for c, t in src.cols])
    # file format 2 is what Tableau 2026.x writes for its own extracts; log_config='' keeps hyperd.log out of the repo
    params = {"default_database_version": "2", "log_config": ""}
    with HyperProcess(Telemetry.DO_NOT_SEND_USAGE_DATA_TO_TABLEAU, parameters=params) as hyper:
        with Connection(hyper.endpoint, path, CreateMode.CREATE_AND_REPLACE) as con:
            con.catalog.create_schema("Extract")
            con.catalog.create_table(table)
            with Inserter(con, table) as ins:
                ins.add_rows(rows)
                ins.execute()
    return len(rows)


def extract_xml(src: "Source", obj: str, nrows: int) -> str:
    meta = []
    for i, (c, t) in enumerate(src.cols):
        agg_m = "Sum" if t in ("integer", "real") else ("Year" if t == "date" else "Count")
        meta.append(f"""          <metadata-record class='column'>
            <remote-name>{escape(c)}</remote-name>
            <remote-type>{REMOTE_TYPE[t]}</remote-type>
            <local-name>[{escape(c)}]</local-name>
            <parent-name>[Extract]</parent-name>
            <remote-alias>{escape(c)}</remote-alias>
            <ordinal>{i}</ordinal>
            <family>{escape(src.file)}</family>
            <local-type>{t}</local-type>
            <aggregation>{agg_m}</aggregation>
            <approx-count>{nrows}</approx-count>
            <contains-null>true</contains-null>
            <object-id>[{escape(obj)}]</object-id>
          </metadata-record>""")
    # attributes match what Tableau Public 2026.3 writes for an extract it created itself
    return f"""    <extract count='-1' enabled='true' object-id='' units='records'>
      <connection access_mode='readonly' author-locale='en_US' class='hyper' dbname='{EXTRACT_DIR}/{src.hyper}' default-settings='hyper' schema='Extract' sslmode='' tablename='Extract' update-time='{UPDATE_TIME}' username='tableau_internal_user'>
        <relation name='Extract' table='[Extract].[Extract]' type='table' />
        <metadata-records>
{chr(10).join(meta)}
        </metadata-records>
      </connection>
    </extract>
"""


# --------------------------------------------------------------------------- XML builders
def datasource_xml(src: Source, calcs: list[str], color_maps: dict | None = None) -> str:
    cols_rel = "\n".join(
        f"            <column datatype='{t}' name='{q(c)}' ordinal='{i}' />" for i, (c, t) in enumerate(src.cols))
    cols_ds = []
    for c, t in src.cols:
        role, typ = src.role(c)
        extra = f" semantic-role='{GEO[c]}'" if c in GEO else ""
        agg = " aggregation='Avg'" if c in GEO else ""
        fmt = f" default-format='{PCT}'" if is_pct(c) else ""
        cap = c.replace("_", " ").capitalize()
        cols_ds.append(f"    <column caption='{q(cap)}' datatype='{t}'{fmt} name='[{q(c)}]' role='{role}' type='{typ}'{extra}{agg} />")
    for k in calcs:
        cap, f, dt, role, typ = CALCS[k]
        fmt = f" default-format='{PCT}'" if dt == "real" and "pp" not in cap else ""
        cols_ds.append(f"    <column caption='{q(cap)}' datatype='{dt}'{fmt} name='[{calc_id(k)}]' role='{role}' "
                       f"type='{typ}'>\n      <calculation class='tableau' formula='{q(f)}' />\n    </column>")
    style = ""
    if color_maps:
        rules = []
        for field, mapping in color_maps.items():
            maps = "\n".join(f"          <map to='{c}'>\n            <bucket>&quot;{q(v)}&quot;</bucket>\n          </map>"
                             for v, c in mapping.items())
            rules.append(f"        <encoding attr='color' field='{field}' type='palette'>\n{maps}\n        </encoding>")
        style = ("  <style>\n    <style-rule element='mark'>\n" + "\n".join(rules) + "\n    </style-rule>\n  </style>\n")
    obj = f"{src.file}_{sid('obj', src.file).upper()}"
    meta = []
    for i, (c, t) in enumerate(src.cols):
        agg_m = "Sum" if t in ("integer", "real") else ("Year" if t == "date" else "Count")
        meta.append(f"""          <metadata-record class='column'>
            <remote-name>{escape(c)}</remote-name>
            <remote-type>{REMOTE_TYPE[t]}</remote-type>
            <local-name>[{escape(c)}]</local-name>
            <parent-name>[{escape(src.file)}]</parent-name>
            <remote-alias>{escape(c)}</remote-alias>
            <ordinal>{i}</ordinal>
            <local-type>{t}</local-type>
            <aggregation>{agg_m}</aggregation>
            <contains-null>true</contains-null>
            <object-id>[{escape(obj)}]</object-id>
          </metadata-record>""")
    relation = f"""<relation connection='{src.conn}' name='{q(src.file)}' table='[{q(src.file.replace(".", "#"))}]' type='table'>
        <columns character-set='UTF-8' header='yes' locale='en_US' separator=','>
{cols_rel}
        </columns>
      </relation>"""
    cols_ds.insert(0, f"    <column caption='{q(src.file)}' datatype='table' name='[__tableau_internal_object_id__].[{q(obj)}]' "
                      f"role='measure' type='quantitative' />")
    return f"""  <datasource caption='{q(src.caption)}' inline='true' name='{src.name}' version='{VERSION}'>
    <connection class='federated'>
      <named-connections>
        <named-connection caption='{q(src.caption)}' name='{src.conn}'>
          <connection class='textscan' directory='{PKG_DIR}' filename='{q(src.file)}' password='' server='' />
        </named-connection>
      </named-connections>
      {relation}
      <metadata-records>
{chr(10).join(meta)}
      </metadata-records>
    </connection>
    <aliases enabled='yes' />
{chr(10).join(cols_ds)}
{extract_xml(src, obj, write_extract(src)) if WITH_EXTRACTS else ''}    <layout dim-ordering='alphabetic' measure-ordering='alphabetic' show-structure='true' />
{style}    <object-graph>
      <objects>
        <object caption='{q(src.file)}' id='{q(obj)}'>
          <properties context=''>
            {relation}
          </properties>
{EXTRACT_CONTEXT if WITH_EXTRACTS else ''}        </object>
      </objects>
    </object-graph>
  </datasource>
"""


def parameters_xml(carriers: list[str]) -> str:
    members = "\n".join(f"        <member value='&quot;{q(c)}&quot;' />" for c in ["(all)"] + carriers)
    thr = SETTINGS["delay_threshold_minutes"]
    mn = SETTINGS["ranking"]["min_flights_airport"]
    return f"""  <datasource hasconnection='false' inline='true' name='Parameters' version='{VERSION}'>
    <aliases enabled='yes' />
    <column caption='p Highlight Airline' datatype='string' name='[p_highlight]' param-domain-type='list' role='measure' type='nominal' value='&quot;(all)&quot;'>
      <calculation class='tableau' formula='&quot;(all)&quot;' />
      <members>
{members}
      </members>
    </column>
    <column caption='p Delay Threshold' datatype='integer' name='[p_threshold]' param-domain-type='range' role='measure' type='quantitative' value='{thr}'>
      <calculation class='tableau' formula='{thr}' />
      <range granularity='5' max='60' min='5' />
    </column>
    <column caption='p Min Flights' datatype='integer' name='[p_min_flights]' param-domain-type='range' role='measure' type='quantitative' value='{mn}'>
      <calculation class='tableau' formula='{mn}' />
      <range granularity='1000' max='100000' min='0' />
    </column>
  </datasource>
"""


class Sheet:
    """A worksheet: rows/cols shelves, a mark type and encodings, all expressed as fields of one data source."""

    def __init__(self, name, src: Source, title, mark, rows=(), cols=(), color=None, size=None, text=None,
                 detail=(), tooltip=(), sort=None, calcs=(), params=False, color_palette=None, hide_headers=(),
                 label_size=None, keep=None, header_size=None):
        self.name, self.src, self.title, self.mark = name, src, title, mark
        self.hide_headers, self.label_size = list(hide_headers), label_size
        # keep: (dimension spec, member) kept by a categorical filter; header_size: (spec, font size) for a header
        self.keep, self.header_size = keep, header_size
        self.rows, self.cols = list(rows), list(cols)
        self.color, self.size, self.text = color, size, text
        self.detail, self.tooltip, self.sort = list(detail), list(tooltip), sort
        self.calcs, self.params, self.color_palette = list(calcs), params, color_palette

    # field reference helpers -------------------------------------------------
    def inst(self, spec):
        """spec: 'dim:col', 'cont:col', 'sum:col', 'avg:col', 'calc:key', 'calcdim:key' -> (instance name, xml)."""
        kind, f = spec.split(":", 1)
        if kind in ("calc", "calcdim"):
            cid = calc_id(f)
            _, _, dt, role, typ = CALCS[f]
            if role == "measure":
                return f"[usr:{cid}:qk]", f"<column-instance column='[{cid}]' derivation='User' name='[usr:{cid}:qk]' pivot='key' type='quantitative' />"
            return f"[none:{cid}:nk]", f"<column-instance column='[{cid}]' derivation='None' name='[none:{cid}:nk]' pivot='key' type='nominal' />"
        deriv = {"dim": "None", "ord": "None", "cont": "None", "sum": "Sum", "avg": "Avg", "min": "Min"}[kind]
        if kind == "dim":
            code, typ = "nk", "nominal"
        elif kind == "ord":
            code, typ = "ok", "ordinal"
        else:
            code, typ = "qk", "quantitative"
        n = f"[{deriv.lower()}:{f}:{code}]"
        return n, f"<column-instance column='[{f}]' derivation='{deriv}' name='{n}' pivot='key' type='{typ}' />"

    def ref(self, spec):
        return f"[{self.src.name}].{self.inst(spec)[0]}"

    def all_specs(self):
        specs = self.rows + self.cols + self.detail + self.tooltip
        specs += [s for s in (self.color, self.size, self.text) if s]
        if self.keep:
            specs.append(self.keep[0])
        if self.sort:
            specs += [self.sort[0], self.sort[1]]
        return list(dict.fromkeys(specs))

    def window_xml(self) -> str:
        legend = ""
        if self.color:
            legend += f"<card pane-specification-id='0' param='{self.ref(self.color)}' type='color' />"
        if self.size:
            legend += f"<card pane-specification-id='0' param='{self.ref(self.size)}' type='size' />"
        right = f"""
        <edge name='right'>
          <strip size='160'>
            {legend}
          </strip>
        </edge>""" if legend else ""
        return f"""    <window class='worksheet' name='{q(self.name)}'>
      <cards>
        <edge name='left'>
          <strip size='160'>
            <card type='pages' />
            <card type='filters' />
            <card type='marks' />
          </strip>
        </edge>
        <edge name='top'>
          <strip size='2147483647'>
            <card type='columns' />
          </strip>
          <strip size='2147483647'>
            <card type='rows' />
          </strip>
          <strip size='31'>
            <card type='title' />
          </strip>
        </edge>{right}
      </cards>
      <simple-id uuid='{guid("win", self.name)}' />
    </window>
"""

    def xml(self) -> str:
        used_cols, insts = set(), []
        for s in self.all_specs():
            kind, f = s.split(":", 1)
            if kind in ("calc", "calcdim"):
                used_cols.add(("calc", f))
                # base columns used inside the formula must also be declared
                for c, _ in self.src.cols:
                    if f"[{c}]" in CALCS[f][1]:
                        used_cols.add(("col", c))
            else:
                used_cols.add(("col", f))
            insts.append(self.inst(s)[1])
        decl = []
        for kind, f in sorted(used_cols):
            if kind == "col":
                role, typ = self.src.role(f)
                extra = f" semantic-role='{GEO[f]}'" if f in GEO else ""
                decl.append(f"<column datatype='{self.src.coltype(f)}' name='[{q(f)}]' role='{role}' type='{typ}'{extra} />")
            else:
                cap, fm, dt, role, typ = CALCS[f]
                fmt = f" default-format='{PCT}'" if dt == "real" and "pp" not in cap else ""
                decl.append(f"<column caption='{q(cap)}' datatype='{dt}'{fmt} name='[{calc_id(f)}]' role='{role}' type='{typ}'>"
                            f"<calculation class='tableau' formula='{q(fm)}' /></column>")
        dep = "\n".join("            " + d for d in decl + list(dict.fromkeys(insts)))
        param_ds = "\n              <datasource name='Parameters' />" if self.params else ""
        param_dep = ""
        if self.params:
            param_dep = """
          <datasource-dependencies datasource='Parameters'>
            <column caption='p Highlight Airline' datatype='string' name='[p_highlight]' param-domain-type='list' role='measure' type='nominal' value='&quot;(all)&quot;'>
              <calculation class='tableau' formula='&quot;(all)&quot;' />
            </column>
          </datasource-dependencies>"""
        sort = ""
        if self.sort:
            dim, meas, direction = self.sort
            sort = (f"\n          <computed-sort column='{self.ref(dim)}' direction='{direction}' using='{self.ref(meas)}' />")
        keep, slices = "", ""
        if self.keep:
            spec, member = self.keep
            inst = self.inst(spec)[0]
            keep = (f"\n          <filter class='categorical' column='{self.ref(spec)}'>"
                    f"\n            <groupfilter function='member' level='{inst}' member='{member}' user:ui-domain='database' "
                    f"user:ui-enumeration='inclusive' user:ui-marker='enumerate' />\n          </filter>")
            slices = f"\n          <slices>\n            <column>{self.ref(spec)}</column>\n          </slices>"
        enc = []
        if self.color:
            enc.append(f"<color column='{self.ref(self.color)}' />")
        if self.size:
            enc.append(f"<size column='{self.ref(self.size)}' />")
        if self.text:
            enc.append(f"<text column='{self.ref(self.text)}' />")
        for d in self.detail:
            enc.append(f"<lod column='{self.ref(d)}' />")
        for t in self.tooltip:
            enc.append(f"<tooltip column='{self.ref(t)}' />")
        encodings = ("\n              <encodings>\n" + "\n".join("                " + e for e in enc)
                     + "\n              </encodings>") if enc else ""
        rows = " / ".join(self.ref(r) for r in self.rows)
        cols = " / ".join(self.ref(c) for c in self.cols)
        rows = f"({rows})" if len(self.rows) > 1 else rows
        cols = f"({cols})" if len(self.cols) > 1 else cols
        is_map = any(s.split(":", 1)[1] in GEO for s in self.rows + self.cols)
        # a map view must name its background map, otherwise Tableau draws nothing
        mapsources = "\n          <mapsources>\n            <mapsource name='Tableau' />\n          </mapsources>" if is_map else ""
        rules = []
        if is_map:
            rules.append("<style-rule element='map'><format attr='washout' value='0.0' /></style-rule>")
        for element in ("header", "label") if self.hide_headers else ():
            rules.append(f"<style-rule element='{element}'>" + "".join(
                f"<format attr='display' field='{self.ref(h)}' value='false' />" for h in self.hide_headers) + "</style-rule>")
        if self.header_size:
            rules.append(f"<style-rule element='label'><format attr='font-size' field='{self.ref(self.header_size[0])}' "
                         f"value='{self.header_size[1]}' /></style-rule>")
        if self.label_size:
            # pane font settings; the customized label alone is not enough for Tableau to draw the KPI text large
            rules.append(f"<style-rule element='cell'><format attr='font-size' value='{self.label_size}' />"
                         f"<format attr='font-weight' value='bold' /><format attr='text-align' value='center' /></style-rule>")
        style = "<style>" + "".join(rules) + "</style>" if rules else "<style />"
        label = ""
        if self.label_size and self.text:
            label = (f"\n            <customized-label>\n              <formatted-text>\n"
                     f"                <run bold='true' fontcolor='{TEXT}' fontsize='{self.label_size}'>&lt;{self.ref(self.text)}&gt;</run>\n"
                     f"              </formatted-text>\n            </customized-label>")
        return f"""    <worksheet name='{q(self.name)}'>
      <layout-options>
        <title>
          <formatted-text>
            <run bold='true' fontcolor='{TEXT}' fontsize='13'>{escape(self.title)}</run>
          </formatted-text>
        </title>
      </layout-options>
      <table>
        <view>
          <datasources>
            <datasource caption='{q(self.src.caption)}' name='{self.src.name}' />{param_ds}
          </datasources>{mapsources}
          <datasource-dependencies datasource='{self.src.name}'>
{dep}
          </datasource-dependencies>{param_dep}{keep}{sort}{slices}
          <aggregation value='true' />
        </view>
        {style}
        <panes>
          <pane selection-relaxation-option='selection-relaxation-allow'>
            <view>
              <breakdown value='auto' />
            </view>
            <mark class='{self.mark}' />{encodings}{label}
          </pane>
        </panes>
        {f"<rows>{rows}</rows>" if rows else "<rows />"}
        {f"<cols>{cols}</cols>" if cols else "<cols />"}
      </table>
      <simple-id uuid='{guid("ws", self.name)}' />
    </worksheet>
"""


def dashboard_window(name, viewpoints, maximized=False, active=-1) -> str:
    vps = "\n".join(f"        <viewpoint name='{q(v)}'>\n          <zoom type='entire-view' />\n        </viewpoint>"
                    for v in viewpoints)
    mx = " maximized='true'" if maximized else ""
    return f"""    <window class='dashboard'{mx} name='{q(name)}'>
      <viewpoints>
{vps}
      </viewpoints>
      <active id='{active}' />
      <simple-id uuid='{guid("win", name)}' />
    </window>
"""


def dashboard_xml(name, sheets_grid, title, w=1200, h=900) -> str:
    """sheets_grid: list of rows; each row is (height_share, [sheet names])."""
    zid = iter(range(3, 1000))
    zones, y = [], 0
    title_h = 6000
    zones.append(f"""          <zone h='{title_h}' id='{next(zid)}' type-v2='text' w='98400' x='800' y='800'>
            <formatted-text>
              <run bold='true' fontcolor='{TEXT}' fontsize='18'>{escape(title)}</run>
            </formatted-text>
          </zone>""")
    y = 800 + title_h
    avail = 100000 - y - 800
    total = sum(r[0] for r in sheets_grid)
    for share, names in sheets_grid:
        hh = int(avail * share / total)
        ww = int(98400 / len(names))
        for i, n in enumerate(names):
            zones.append(f"          <zone h='{hh}' id='{next(zid)}' name='{q(n)}' w='{ww}' x='{800 + i * ww}' y='{y}' />")
        y += hh
    return f"""    <dashboard enable-sort-zone-taborder='true' name='{q(name)}'>
      <style />
      <size maxheight='{h}' maxwidth='{w}' minheight='{h}' minwidth='{w}' />
      <zones>
        <zone h='100000' id='2' type-v2='layout-basic' w='100000' x='0' y='0'>
{chr(10).join(zones)}
        </zone>
      </zones>
      <simple-id uuid='{guid("db", name)}' />
    </dashboard>
"""


# (sheet, caption) for each story point, in the order of dashboard_spec.md section 3. The story navigator shows
# about 25 characters per point, so captions only name the step; each sheet's title states the result.
STORY_POINTS = [
    ("Delay by hour", "Delays build up all day"),
    ("Cascade", "Late aircraft pass it on"),
    ("Weekday x hour", "Best and worst slots"),
    ("Airlines", "Airlines compared"),
    ("Cause share", "What causes delay"),
    ("Season", "Best and worst months"),
    ("Cancellations", "Why flights get cancelled"),
    ("Airport map", "Delay by airport"),
    ("Long tail", "Long delays dominate"),
]


def story_xml(name: str, w=1200, h=1000) -> str:
    points = []
    for i, (sheet, caption) in enumerate(STORY_POINTS, start=1):
        points.append(f"                  <story-point caption='{q(caption)}' captured-sheet='{q(sheet)}' id='{i}' />")
    return f"""    <dashboard name='{q(name)}' type='storyboard'>
      <style />
      <size maxheight='{h}' maxwidth='{w}' minheight='{h}' minwidth='{w}' />
      <zones>
        <zone h='100000' id='2' type-v2='layout-basic' w='100000' x='0' y='0'>
          <zone h='98340' id='1' param='vert' removable='false' type-v2='layout-flow' w='98426' x='787' y='830'>
            <zone h='5187' id='3' type-v2='title' w='98426' x='787' y='830' />
            <zone h='10477' id='4' is-fixed='true' paired-zone-id='5' removable='false' type-v2='flipboard-nav' w='98426' x='787' y='6017' />
            <zone h='82676' id='5' paired-zone-id='4' removable='false' type-v2='flipboard' w='98426' x='787' y='16494'>
              <flipboard active-id='1' nav-type='caption' show-nav-arrows='true'>
                <story-points>
{chr(10).join(points)}
                </story-points>
              </flipboard>
            </zone>
          </zone>
        </zone>
      </zones>
      <simple-id uuid='{guid("story", name)}' />
    </dashboard>
"""


def story_window(name: str) -> str:
    return f"""    <window class='dashboard' name='{q(name)}'>
      <viewpoints />
      <active id='4' />
      <simple-id uuid='{guid("win", name)}' />
    </window>
"""


# --------------------------------------------------------------------------- workbook
def build() -> str:
    write_hour_cause()
    carriers = sorted(pd.read_csv(DATA / "by_carrier.csv")["carrier_name"].dropna().unique().tolist())
    cause_map = {SETTINGS["delay_cause_labels"][k]: c for k, c in STORY["cause_colors"].items()}
    cancel_map = dict(STORY["cancel_reason_colors"])

    S = {f: Source(f, f.removesuffix(".csv")) for f in [
        "by_carrier.csv", "by_carrier_hour.csv", "by_hour_cause.csv", "by_weekday_hour.csv", "by_cause.csv",
        "by_carrier_cause.csv", "by_carrier_month.csv", "cancellations_by_month_reason.csv", "by_airport.csv",
        "delay_distribution.csv", "kpis.csv"]}
    thr = SETTINGS["delay_threshold_minutes"]

    sheets = [
        Sheet("KPI On-time", S["kpis.csv"], f"On-time rate (arrival < {thr} min late)", "Text",
              text="avg:on_time_rate", label_size=26),
        Sheet("KPI Flights", S["kpis.csv"], "Flights", "Text", text="sum:flights", label_size=26),
        Sheet("KPI Cancelled", S["kpis.csv"], "Cancellation rate", "Text", text="avg:cancel_rate", label_size=26),
        # one network line: the rate re-aggregated over all airlines at each hour
        Sheet("Delay by hour", S["by_carrier_hour.csv"], NARRATIVE.get("title_hour", "On-time rate by departure hour"),
              "Line", rows=["calc:on_time_rate"], cols=["ord:dep_hour"], calcs=["on_time_rate"]),
        Sheet("Cascade", S["by_hour_cause.csv"], "Share of delay minutes by cause, by departure hour", "Area",
              rows=["sum:share"], cols=["cont:dep_hour"], color="dim:cause"),
        Sheet("Weekday x hour", S["by_weekday_hour.csv"], "Share of flights not on time, by weekday and hour", "Square",
              rows=["ord:day_of_week", "dim:weekday"], cols=["ord:dep_hour"], color="calc:not_on_time",
              tooltip=["sum:flights"], calcs=["not_on_time"], hide_headers=["ord:day_of_week"],
              header_size=("ord:dep_hour", 7)),
        Sheet("Airlines", S["by_carrier.csv"], NARRATIVE.get("title_carriers", "On-time rate by airline"), "Bar",
              rows=["dim:carrier_name"], cols=["calc:on_time_rate"], color="calcdim:highlight",
              tooltip=["calc:ci_low", "calc:ci_high", "sum:flights", "calc:gap_pp"],
              sort=("dim:carrier_name", "calc:on_time_rate", "DESC"),
              calcs=["on_time_rate", "highlight", "ci_low", "ci_high", "gap_pp"], params=True),
        Sheet("Cause share", S["by_cause.csv"], NARRATIVE.get("title_causes", "Share of delay minutes by cause"), "Bar",
              rows=["dim:cause"], cols=["sum:share"], color="dim:cause", text="sum:share",
              sort=("dim:cause", "sum:share", "DESC")),
        Sheet("Cause by airline", S["by_carrier_cause.csv"], "Delay minutes per scheduled flight, by airline and cause",
              "Bar", rows=["dim:carrier_name"], cols=["sum:minutes_per_flight"], color="dim:cause",
              sort=("dim:carrier_name", "sum:minutes_per_flight", "DESC")),
        Sheet("Season", S["by_carrier_month.csv"], NARRATIVE.get("title_season", "On-time rate by month"), "Line",
              rows=["calc:on_time_rate"], cols=["ord:month"], calcs=["on_time_rate"]),
        Sheet("Cancellations", S["cancellations_by_month_reason.csv"], "Cancellations by month and reason", "Bar",
              rows=["sum:cancellations"], cols=["ord:month"], color="dim:cancel_reason_label"),
        Sheet("Airport map", S["by_airport.csv"], "Departure delays by airport (size = flights)", "Circle",
              rows=["avg:lat"], cols=["avg:lon"], size="sum:flights", color="avg:dep_delayed_rate",
              # no Name or City in the tooltip: with either, Tableau Public 2026.3 never finishes drawing the map
              detail=["dim:code"], tooltip=["avg:taxi_out_mean"],
              # only the ranked airports (enough departures); the Pacific islands otherwise zoom the map out to the world
              keep=("dim:ranked", "true")),
        Sheet("Long tail", S["delay_distribution.csv"], "Share of flights by arrival delay", "Bar",
              rows=["sum:share"], cols=["dim:bucket"], color="dim:is_late", sort=("dim:bucket", "sum:bucket_order", "ASC")),
    ]

    ds_calcs = {}
    for sh in sheets:
        ds_calcs.setdefault(sh.src.file, set()).update(sh.calcs)
    colour = {
        "by_hour_cause.csv": {"[none:cause:nk]": cause_map},
        "by_cause.csv": {"[none:cause:nk]": cause_map},
        "by_carrier_cause.csv": {"[none:cause:nk]": cause_map},
        "cancellations_by_month_reason.csv": {"[none:cancel_reason_label:nk]": cancel_map},
    }
    highlight_map = {"focus": FOCUS, "context": CONTEXT}
    for f, calcs in ds_calcs.items():
        if "highlight" in calcs:
            colour.setdefault(f, {})[f"[none:{calc_id('highlight')}:nk]"] = highlight_map

    sources = "".join(datasource_xml(s, sorted(ds_calcs.get(f, set())), colour.get(f)) for f, s in S.items())
    sources += parameters_xml(carriers)

    dash = dashboard_xml("Why flights run late", [
        (1, ["KPI On-time", "KPI Flights", "KPI Cancelled"]),
        (3, ["Delay by hour", "Weekday x hour"]),
        (3, ["Airlines", "Cause by airline"]),
        (3, ["Airport map"]),
    ], NARRATIVE.get("title_main", "Why flights run late"), h=1400)
    windows = "".join(s.window_xml() for s in sheets)
    windows += dashboard_window("Why flights run late", ["KPI On-time", "KPI Flights", "KPI Cancelled", "Delay by hour",
                                                         "Weekday x hour", "Airlines", "Cause by airline", "Airport map"],
                                maximized=True, active=3)
    story_name = "The story"
    dash += story_xml(story_name)
    windows += story_window(story_name)
    manifest = "\n".join(f"    <{m} />" for m in MANIFEST)
    palettes = """    <color-palette name='Flight Delays · categorical (CVD-validated)' type='regular'>
      <color>#257de0</color>
      <color>#f47230</color>
      <color>#00b894</color>
      <color>#f2a600</color>
      <color>#9c9c9c</color>
    </color-palette>
    <color-palette name='Flight Delays · sequential blue' type='ordered-sequential'>
      <color>#eaf2fc</color>
      <color>#bcd6f6</color>
      <color>#7fb2ec</color>
      <color>#3d84d6</color>
      <color>#1757ac</color>
      <color>#0b3d78</color>
    </color-palette>
"""
    return f"""<?xml version='1.0' encoding='utf-8' ?>
<workbook locale='en_US' original-version='{VERSION}' source-build='{SOURCE_BUILD}' source-platform='win' version='{VERSION}' xmlns:user='http://www.tableausoftware.com/xml/user'>
  <document-format-change-manifest>
{manifest}
  </document-format-change-manifest>
  <preferences>
{palettes}  </preferences>
  <datasources>
{sources}  </datasources>
  <mapsources>
    <mapsource name='Tableau' />
  </mapsources>
  <worksheets>
{''.join(s.xml() for s in sheets)}  </worksheets>
  <dashboards>
{dash}  </dashboards>
  <windows source-height='30'>
{windows}  </windows>
</workbook>
"""


def package(twb: str, out: Path) -> None:
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(OUT_TWB.name, twb)
        used = {line.split("filename='")[1].split("'")[0] for line in twb.splitlines() if "filename='" in line}
        for f in sorted(used):
            z.write(DATA / f, f"{PKG_DIR}/{f}")
        hypers = {line.split(f"dbname='{EXTRACT_DIR}/")[1].split("'")[0] for line in twb.splitlines()
                  if f"dbname='{EXTRACT_DIR}/" in line}
        for h in sorted(hypers):
            z.write(EXTRACTS / h, f"{EXTRACT_DIR}/{h}")
    print(f"Wrote {out} ({out.stat().st_size / 1e6:.1f} MB)")


def main() -> None:
    global WITH_EXTRACTS
    WITH_EXTRACTS = False
    package(build(), OUT_LIVE)
    WITH_EXTRACTS = True
    twb = build()
    OUT_TWB.write_text(twb, encoding="utf-8")
    package(twb, OUT_TWBX)


if __name__ == "__main__":
    main()
