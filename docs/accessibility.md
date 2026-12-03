# Accessibility and design-system notes

**Palette validation**: run with the dataviz palette validator (OKLab ΔE under protan/deutan/tritan simulation):

| Mode | Colours | Lightness band | CVD separation (worst adjacent) | Normal-vision floor | Contrast vs surface |
|---|---|---|---|---|---|
| Light (#ffffff) | #257de0 #f47230 #00b894 #f2a600 | PASS | PASS (ΔE 11.8) | PASS (ΔE 23.8) | WARN: orange, aqua and yellow are below 3:1 → relieved by visible legends, direct labels and data tables on every chart |
| Dark (#191919) | #338ced #e76624 #00a888 #d28e05 | PASS | PASS (ΔE 11.1) | PASS (ΔE 21.1) | PASS |

**Rules applied in `story/index.html`**
- Colour follows the entity: each delay cause and cancellation reason keeps one hue on every chart. The airline filter never repaints other series; it switches them to grey (highlight-and-grey).
- One y-axis per chart; never a dual axis.
- Bars use zero baselines. Rate lines zoom to the data range, and their captions say so.
- Every chart has a computed text summary (`figcaption`, linked through `aria-labelledby`) and a collapsible data table.
- Controls are native `<select>`/`<details>` elements, keyboard-reachable, with visible focus rings.
- The page follows the OS light/dark setting, using separately validated dark-mode steps rather than an automatic inversion.
- Layout works at phone width (tested at 390 px, with no horizontal scroll).
- Text uses the text colour tokens (#191919 / #666666 on light), never a series colour.
