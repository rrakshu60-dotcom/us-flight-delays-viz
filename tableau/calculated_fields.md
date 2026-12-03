# Tableau calculated fields

Data sources (all produced by `run_pipeline.py`, nothing typed in):

| File (tableau/data) | Grain | Use |
|---|---|---|
| `flights_sample.csv` | one row per flight (1% random sample, cleaned) | exploration sheets, parameters, LOD demos |
| `by_carrier.csv`, `by_carrier_month.csv`, `by_carrier_hour.csv`, `by_carrier_cause.csv` | airline × … | dashboard sheets at full-population accuracy |
| `by_weekday_hour.csv`, `by_hour.csv`, `by_month.csv`, `by_date.csv` | time | heatmap, cascade, seasonality, calendar |
| `by_airport.csv`, `by_route.csv` | airport / route | map, route ranking |
| `by_cause.csv`, `by_month_cause.csv`, `cancellations_by_month_reason.csv` | cause / reason | why-charts |
| `arrival_delay_distribution.csv` | delay bucket | long-tail chart |

Aggregate files carry **counts** (`flights`, `on_time`, `delayed`, `cancelled`) as well as rates, so every rate below is
re-computed as `SUM(numerator) / SUM(denominator)` and stays correct at any level of aggregation. Averaging pre-computed
rates would give wrong answers.

## Parameters
| Parameter | Type | Default | Purpose |
|---|---|---|---|
| `[p Delay Threshold]` | integer 5–60 step 5 | 15 | on-time definition on the flight-level sample (DOT uses 15) |
| `[p Min Flights]` | integer | 10000 | minimum departures before an airport is ranked |
| `[p Highlight Airline]` | string, list from `carrier_name` | (all) | highlight-and-grey on every sheet |
| `[p Measure]` | string list: On-time rate · Cancel rate · Avg delay | On-time rate | measure switcher |

## Aggregate-source fields
```
// On-time rate (re-aggregatable)
[On-time rate] = SUM([On Time]) / SUM([Flights])

// Cancel rate
[Cancel rate] = SUM([Cancelled]) / SUM([Flights])

// Delayed rate
[Delayed rate] = SUM([Delayed]) / SUM([Flights])

// Wilson 95% interval for the on-time rate (used as reference band / error bar)
[Wilson centre] = (([On-time rate]) + 1.96^2/(2*SUM([Flights]))) / (1 + 1.96^2/SUM([Flights]))
[Wilson half-width] = 1.96 * SQRT( [On-time rate]*(1-[On-time rate])/SUM([Flights]) + 1.96^2/(4*SUM([Flights])^2) )
                      / (1 + 1.96^2/SUM([Flights]))
[CI low]  = [Wilson centre] - [Wilson half-width]
[CI high] = [Wilson centre] + [Wilson half-width]

// Gap to network average — LOD so it ignores the airline on the row
[Network on-time rate] = { FIXED : SUM([On Time]) } / { FIXED : SUM([Flights]) }
[Gap vs network (pp)]  = ([On-time rate] - [Network on-time rate]) * 100

// Highlight-and-grey colour driver
[Highlight] = IF [p Highlight Airline] = "(all)" OR [Carrier Name] = [p Highlight Airline] THEN "focus" ELSE "context" END

// Measure switcher (field-parameter equivalent)
[Selected measure] = CASE [p Measure]
    WHEN "On-time rate" THEN [On-time rate]
    WHEN "Cancel rate"  THEN [Cancel rate]
    WHEN "Avg delay"    THEN SUM([Arr Delay Mean] * [Flights]) / SUM([Flights])   // flight-weighted mean
END

// Ranked airport flag
[Ranked airport] = SUM([Flights]) >= [p Min Flights]

// Month label for axis (month is numeric in the extract)
[Month name] = DATENAME('month', MAKEDATE(2000, [Month], 1))

// Not on time (heatmap encodes the 'bad' quantity so darker = worse)
[Not on time] = 1 - [On-time rate]
```

## Flight-level sample fields
```
[On time (param)] = IF [Cancelled] = 0 AND [Diverted] = 0 AND [Arr Delay] < [p Delay Threshold] THEN 1 ELSE 0 END
[On-time rate (param)] = AVG([On time (param)])

// Share of each flight's delay minutes caused by late aircraft — table calc for the cascade chart
[Late-aircraft share] = SUM([delay_late_aircraft]) /
    (SUM([delay_late_aircraft]) + SUM([delay_carrier]) + SUM([delay_air_system]) + SUM([delay_weather]) + SUM([delay_security]))

// Rolling 7-day on-time rate (table calculation, compute along Date)
[On-time 7d rolling] = WINDOW_SUM(SUM([On Time])) / WINDOW_SUM(COUNT([Carrier]))   // window: -6 .. 0

// Rank of airlines within the view (table calculation)
[Airline rank] = RANK_UNIQUE([On-time rate], 'desc')
```
