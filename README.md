# Why Flights Run Late: Interactive Data Story · Tableau · Power BI

A data-visualisation and storytelling project on **5,819,079 US domestic flights (2015)** from the Kaggle dataset
[2015 Flight Delays and Cancellations](https://www.kaggle.com/datasets/usdot/flight-delays) (US DOT BTS, CC0).

**Deliverables**
- [`story/index.html`](story/index.html): an interactive, accessible scrolling story (Plotly) with an airline filter, hover tooltips, data tables, light/dark mode and a phone layout.
- **Chart makeovers**: three before/after redesigns with written rationale ([`docs/makeovers.md`](docs/makeovers.md)).
- **Tableau package**: tidy extracts, calculated fields (LOD, table calcs, parameters, Wilson CIs), a validated palette (`Preferences.tps`), and a sheet-by-sheet dashboard and story build guide ([`tableau/`](tableau)).
- **Power BI**: report theme plus DAX measures over the same extracts ([`powerbi/`](powerbi)).

**Nothing is typed in by hand.** Every number and sentence in the story, including the section headlines, is generated
from the data by [`src/narrative.py`](src/narrative.py). The wording changes direction if the data does: for example,
"Delays snowball through the day" becomes "Punctuality improves through the day" if the pattern reverses.
Column names, the on-time threshold, labels, colours and ranking thresholds live in `config/settings.json`, so any
year of BTS on-time data, or any file mapped to the same logical fields, regenerates the whole story.

![Story](reports/figures/story_top.png)

## What the data says
| | Finding |
|---|---|
| **When** | On-time performance falls from **91%** for 05:00 departures to **72%** at 20:00. |
| **Why** | A **delay cascade**: late-arriving aircraft cause 4% of delay minutes in the early morning and 51% by 20:00. |
| **Causes** | Late aircraft (40%) and the airline itself (32%) cause most delay minutes; extreme weather causes only **5%**. |
| **Airlines** | Hawaiian 88.4% on time vs Spirit 69.0%, a 19-point spread. Wilson 95% CIs separate the leaders. Spirit also accumulates 4× Hawaiian's delay minutes per scheduled flight. |
| **Season** | October is the best month (87%) and February the worst (73%). February cancellations peak at 4.8% of flights, 75% of them weather-related. |
| **Airports** | Busier airports have more delayed departures (Spearman ρ = 0.57 across the 80 airports with 10k+ departures). |
| **Long tail** | 61% of flights arrive early, but the 5.7% that arrive 60+ minutes late account for 58% of all late-arrival minutes. |

## Data engineering worth noting
**October 2015 uses numeric airport IDs instead of IATA codes** for all 486,165 of its flights. A common workaround is to
drop the month. Instead, `src/etl.py` **detects affected months automatically** and **rebuilds a crosswalk from the data**:
1. Match the same scheduled flight (carrier + flight number + scheduled time) in the adjacent valid months.
2. Accept an ID → IATA mapping only when at least 80% of the matched flights agree.
3. Allow one IATA code per ID.

The result: **300 IDs mapped, 99.77% of October flights repaired.** The remaining 1,097 flights are kept for airline
and time views and excluded from airport views. A test plants a known mapping and checks that every recovered pair is correct.

The full 565 MB file is read in chunks and typed to about 2.8 GB in memory, then reduced to small tidy extracts (<1 MB)
that are committed, so the story and dashboards rebuild without the raw file.

## Visual design and accessibility
- Colour-blind-safe categorical palette, validated for light and dark modes ([`docs/accessibility.md`](docs/accessibility.md)). Colour follows the entity across all charts.
- No dual axes; zero baselines for bars; highlight-and-grey for filtering; insight titles.
- Every chart has a computed text summary and a data table. Controls are keyboard-accessible. The layout works at 390 px.

| Before | After |
|---|---|
| ![](reports/makeovers/makeover_1_before.png) | ![](reports/makeovers/makeover_1_after.png) |
| ![](reports/makeovers/makeover_2_before.png) | ![](reports/makeovers/makeover_2_after.png) |
| ![](reports/makeovers/makeover_3_before.png) | ![](reports/makeovers/makeover_3_after.png) |

## Run it
```bash
pip install -r requirements.txt
python run_pipeline.py --download        # Kaggle token in KAGGLE_API_TOKEN / KAGGLE_USERNAME+KAGGLE_KEY / ~/.kaggle/kaggle.json (~1 min)
python run_pipeline.py --from-processed  # rebuild story + makeovers from the committed extracts (no raw data needed)
python -m pytest                          # 11 tests on a real 0.5% sample (data/sample)
open story/index.html                     # or serve the folder; Plotly loads from cdnjs
```

```
config/settings.json   columns, threshold, labels, colours, crosswalk + ranking rules
src/etl.py             chunked extract, schema check, airport-ID crosswalk, derived fields
src/aggregate.py       tidy extracts with counts + rates (+ Wilson CIs)
src/narrative.py       data-driven sentences and headlines
src/story.py           injects data + narrative into story_template.html
src/makeovers.py       before/after charts
data/processed/        committed extracts (also copied to tableau/data/ with a 1% flight-level sample)
tableau/  powerbi/     BI packages
```

## Skills demonstrated
**Data storytelling** · **dashboard design** · **chart selection and makeovers** · **accessibility** · **Tableau** (LOD,
table calculations, parameters, actions, story points) · **Power BI** (theme, DAX) · **Python ETL at 5.8M rows** ·
data-quality repair · Plotly / JavaScript.

Code: MIT. Data: CC0 (US DOT via Kaggle).
