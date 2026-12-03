# Chart makeovers

Each pair is drawn by `src/makeovers.py` from the same aggregate, so the only difference is the design.
The "after" titles are computed from the data.

## 1. Pie of delay causes → sorted bar chart
| Problem (before) | Fix (after) |
|---|---|
| Angles and areas are hard to compare; the airline and air-system wedges look alike | Bars on a common zero baseline, sorted by size |
| Rainbow (jet) colours carry no meaning and fail colour-vision checks | Validated categorical colours, each tied to one cause on every chart in the story |
| Legend lookup; no values | Direct percentage labels |
| Generic title ("Delay Causes") | Insight title stating the largest share |
| Exploded wedges and shadow (chart junk) | Removed |

## 2. Dual-axis bars and line → aligned small multiples
| Problem | Fix |
|---|---|
| Two y-scales let the designer make any two series look correlated | One scale per panel, with a shared month axis |
| Bar axis truncated at ~420k, so February looks like it lost half its traffic | Bars start at zero |
| Two saturated colours compete | Context (traffic) in grey; the story metric (on-time rate) in the accent colour, with the worst month annotated |

## 3. Rainbow heatmap → single-hue sequential
| Problem | Fix |
|---|---|
| Jet colour map creates false boundaries (cyan/yellow bands) and reverses perceived lightness | Single hue, light→dark, perceptually ordered |
| Encodes the *good* quantity, so "red = good" | Encodes *not on time*, so darker = worse |
| No cell separation | 1.5 px white gaps |
| Title describes the chart, not the finding | Title computed from where the worst hours fall |
