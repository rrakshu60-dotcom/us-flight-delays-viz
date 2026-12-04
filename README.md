# Why Flights Run Late

A data story on 5.8 million US domestic flights from 2015, told three ways: an interactive web page, a Tableau dashboard and story, and a Power BI report.

**Tableau Public:** [dashboard](https://public.tableau.com/app/profile/rakshitha.s5514/viz/FlightDelays_17963782313730/Whyflightsrunlate) and [story](https://public.tableau.com/app/profile/rakshitha.s5514/viz/FlightDelays_17963782313730/Thestory)

![Tableau dashboard](screenshots/tableau_dashboard.jpg)

| | |
|---|---|
| ![Tableau story](screenshots/tableau_story.jpg) | ![Power BI overview](screenshots/powerbi_overview.jpg) |
| ![Power BI causes](screenshots/powerbi_causes.jpg) | ![Power BI airports](screenshots/powerbi_airports.jpg) |

## Business question

When and why are US flights late, and which airlines, airports and months are worst?

## Data

[2015 Flight Delays and Cancellations](https://www.kaggle.com/datasets/usdot/flight-delays) on Kaggle, from the US Department of Transportation (BTS). It covers 5,819,079 flights, 14 airlines and 322 airports, and is released as CC0. A flight counts as on time if it arrives less than 15 minutes late, which is the DOT definition.

## Key findings

All numbers come from [`reports/narrative.json`](reports/narrative.json), which the pipeline writes from the data.

| | Finding |
|---|---|
| When | 91% of 05:00 departures arrive on time, falling to 72% for 20:00 departures. |
| Why | Delays cascade. Late-arriving aircraft cause 4% of delay minutes early in the morning and 51% by 20:00. |
| Causes | Late aircraft (40%) and the airline itself (32%) cause most delay minutes. Extreme weather causes 5%. |
| Airlines | Hawaiian was on time 88.4% of the time and Spirit 69.0%, a 19-point gap. The 95% Wilson intervals do not overlap for the leaders. |
| Season | October is the best month (87% on time) and February the worst (73%). February cancellations reach 4.8% of flights, 75% of them because of weather. |
| Long tail | 61% of completed flights arrive early. The 5.7% that arrive 60 or more minutes late account for 58% of all late-arrival minutes. |

## How it was built

1. **ETL.** [`src/etl.py`](src/etl.py) reads the 565 MB file in chunks, checks the schema and adds derived fields. The result is a set of small extracts with counts and rates, committed in `data/processed/`, so the dashboards rebuild without the raw file.
2. **A data repair.** In the source file, October 2015 uses numeric airport IDs instead of IATA codes for all 486,165 of its flights. The ETL detects this and rebuilds the mapping from the data. It matches the same scheduled flights in the months before and after, and accepts a mapping only when at least 80% of matches agree. This maps 300 IDs and repairs 99.77% of October flights. The other 1,097 flights stay in the airline and time views and are left out of the airport views.
3. **Narrative.** [`src/narrative.py`](src/narrative.py) writes every sentence and headline from the data. If a pattern reverses, the wording changes with it.
4. **Web story.** [`story/index.html`](story/index.html) is a scrolling Plotly page with an airline filter, a data table for every chart, light and dark modes and a phone layout.
5. **Tableau.** [`tableau/FlightDelays.twbx`](tableau) has 13 sheets, a dashboard and a nine-point story, with the data packaged as Hyper extracts. `tableau/build_workbook.py` writes it from the extracts. See [`tableau/README.md`](tableau/README.md).
6. **Power BI.** [`powerbi/FlightDelays.pbip`](powerbi) has 4 pages and 18 DAX measures over the same extracts, written by `powerbi/build_pbip.py`. [`powerbi/FlightDelays.pbix`](powerbi/FlightDelays.pbix) is a single-file copy with the data loaded. See [`powerbi/README.md`](powerbi/README.md).
7. **Chart makeovers.** Three before-and-after redesigns, with the reasoning in [`docs/makeovers.md`](docs/makeovers.md).

Column names, the on-time threshold, labels, colours and ranking rules are in `config/settings.json`. The palette is checked for colour-blind safety in light and dark modes ([`docs/accessibility.md`](docs/accessibility.md)).

| Before | After |
|---|---|
| ![](reports/makeovers/makeover_1_before.png) | ![](reports/makeovers/makeover_1_after.png) |
| ![](reports/makeovers/makeover_2_before.png) | ![](reports/makeovers/makeover_2_after.png) |
| ![](reports/makeovers/makeover_3_before.png) | ![](reports/makeovers/makeover_3_after.png) |

## How to run

```bash
pip install -r requirements.txt
python run_pipeline.py --download        # download from Kaggle and build everything
python run_pipeline.py --from-processed  # rebuild from the committed extracts, no raw data needed
python -m pytest                         # 22 tests
```

Kaggle credentials go in `~/.kaggle/kaggle.json` or the `KAGGLE_USERNAME` and `KAGGLE_KEY` environment variables. Open `story/index.html` in a browser to read the story.

## Repository layout

```
config/          settings.json: columns, threshold, labels, colours, ranking rules
src/             etl, aggregate, narrative, story, makeovers
data/processed/  committed extracts
story/           the web story
tableau/         FlightDelays.twbx and the script that builds it
powerbi/         FlightDelays.pbip, FlightDelays.pbix and the script that builds them
reports/         narrative.json, figures, makeovers
docs/            makeovers, accessibility
tests/           pytest tests
screenshots/     Tableau and Power BI views
```

## Skills

Data storytelling, dashboard design, Tableau (LOD, parameters, story points), Power BI (DAX), chart makeovers, accessibility, Python ETL at 5.8 million rows, data-quality repair, Plotly.

## Licence

Code: MIT. Data: CC0 (US DOT via Kaggle).
