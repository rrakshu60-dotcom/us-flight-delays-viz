"""Before/after chart makeovers drawn from the same aggregates. 'Before' charts reproduce common mistakes on purpose."""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.ticker as mt  # noqa: E402
import numpy as np  # noqa: E402

TEXT, MUTED, GRID, ACCENT, GREY = "#191919", "#666666", "#e7e7e7", "#257de0", "#b4b4b4"
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _clean(ax):
    ax.spines[["top", "right"]].set_visible(False)
    for s in ["left", "bottom"]:
        ax.spines[s].set_color(GRID)
    ax.tick_params(colors=MUTED)
    ax.title.set_color(TEXT)


def _save(fig, p):
    fig.tight_layout(); fig.savefig(p, dpi=130, facecolor="white"); plt.close(fig); return str(p)


def build(t, cfg, outdirs):
    paths = []
    colors = cfg.s["story"]["cause_colors"]
    for out in outdirs:
        out.mkdir(parents=True, exist_ok=True)
        c = t["by_cause"]
        # 1 BEFORE: exploded pie, rainbow, legend lookup, no values
        fig, ax = plt.subplots(figsize=(6, 4.2))
        ax.pie(c.share, colors=plt.cm.jet(np.linspace(0, 1, len(c))), explode=[0.06] * len(c), shadow=True, startangle=40)
        ax.legend(c.cause, loc="center left", bbox_to_anchor=(0.92, 0.5), fontsize=7, frameon=True)
        ax.set_title("Delay Causes", fontsize=15, fontweight="bold")
        paths.append(_save(fig, out / "makeover_1_before.png"))
        # 1 AFTER: sorted horizontal bars, entity colours, direct labels, insight title
        cs = c.sort_values("share")
        fig, ax = plt.subplots(figsize=(6, 4.2))
        ax.barh(cs.cause, cs.share, color=[colors.get(k, GREY) for k in cs.cause_key], height=0.6)
        for y, v in enumerate(cs.share):
            ax.text(v + 0.006, y, f"{v:.0%}" if v >= 0.01 else f"{v:.1%}", va="center", color=TEXT, fontsize=9)
        ax.xaxis.set_major_formatter(mt.PercentFormatter(1, 0)); ax.set_xlim(0, cs.share.max() * 1.2); ax.grid(axis="x", color=GRID)
        _clean(ax)
        fig.suptitle(f"{cs.cause.iloc[-1]} causes {cs.share.iloc[-1]:.0%} of delay minutes", x=0.02, ha="left", fontsize=11, fontweight="bold", color=TEXT)
        paths.append(_save(fig, out / "makeover_1_after.png"))

        m = t["by_month"]
        # 2 BEFORE: dual axis, truncated, two scales
        fig, ax = plt.subplots(figsize=(6, 4.2))
        ax.bar(MONTHS, m.flights, color="#8e44ad"); ax.set_ylim(m.flights.min() * 0.95, m.flights.max() * 1.01)
        ax2 = ax.twinx(); ax2.plot(MONTHS, m.on_time_rate, color="#e74c3c", lw=3, marker="s")
        ax.set_title("Flights and On-Time % by Month", fontsize=13, fontweight="bold")
        paths.append(_save(fig, out / "makeover_2_before.png"))
        # 2 AFTER: two aligned panels, each honest
        fig, (a1, a2) = plt.subplots(2, 1, figsize=(6, 4.2), sharex=True, gridspec_kw={"height_ratios": [1, 1.2]})
        a1.bar(MONTHS, m.flights / 1e3, color=GREY); a1.set_ylabel("flights (k)", color=MUTED); a1.set_ylim(0, None)
        hi = m.on_time_rate.idxmin()
        a2.plot(MONTHS, m.on_time_rate, color=ACCENT, lw=2, marker="o", ms=4)
        a2.scatter([MONTHS[hi]], [m.on_time_rate[hi]], color=ACCENT, s=60, zorder=3)
        a2.annotate(f"{MONTHS[hi]} {m.on_time_rate[hi]:.0%}", (hi, m.on_time_rate[hi]), xytext=(8, 2), textcoords="offset points", color=TEXT, fontsize=9)
        a2.set_ylim(m.on_time_rate.min() - 0.03, min(1, m.on_time_rate.max() + 0.02))
        a2.yaxis.set_major_formatter(mt.PercentFormatter(1, 0)); a2.set_ylabel("on time", color=MUTED)
        for a in (a1, a2):
            _clean(a); a.grid(axis="y", color=GRID)
        cv_f = m.flights.std() / m.flights.mean()
        spread = (m.on_time_rate.max() - m.on_time_rate.min()) * 100
        a1.set_title((f"Traffic varies only ±{cv_f:.0%} by month; on-time rate swings {spread:.0f} points" if cv_f < 0.1 else
                      f"Traffic and punctuality both vary by month ({spread:.0f}-point on-time swing)"), loc="left", fontsize=10, fontweight="bold")
        paths.append(_save(fig, out / "makeover_2_after.png"))

        wh = t["by_weekday_hour"]
        piv = wh[wh.flights >= cfg.s["story"]["min_heatmap_cell_flights"]].pivot(index="weekday", columns="dep_hour", values="on_time_rate")
        piv = piv.reindex([cfg.s["weekday_labels"][k] for k in sorted(cfg.s["weekday_labels"], key=int)])
        # 3 BEFORE: rainbow, no gaps, raw rate with misleading green=good/red=bad hues
        fig, ax = plt.subplots(figsize=(6, 3.4))
        im = ax.imshow(piv.values, cmap="jet", aspect="auto"); fig.colorbar(im, ax=ax)
        ax.set_yticks(range(len(piv)), piv.index); ax.set_xticks(range(len(piv.columns)), piv.columns, fontsize=7)
        ax.set_title("On Time Rate Heatmap", fontsize=13, fontweight="bold")
        paths.append(_save(fig, out / "makeover_3_before.png"))
        # 3 AFTER: single-hue sequential on the 'bad' quantity, cell gaps, insight title
        from matplotlib.colors import LinearSegmentedColormap
        cmap = LinearSegmentedColormap.from_list("blues", ["#eaf2fc", "#7fb2ec", "#0b3d78"])
        fig, ax = plt.subplots(figsize=(6, 3.4))
        im = ax.pcolormesh(1 - piv.values, cmap=cmap, edgecolors="white", linewidth=1.5)
        ax.invert_yaxis(); ax.set_yticks(np.arange(len(piv)) + .5, piv.index)
        ax.set_xticks(np.arange(len(piv.columns))[::2] + .5, [f"{h:02d}" for h in piv.columns[::2]], fontsize=8)
        cb = fig.colorbar(im, ax=ax, format=mt.PercentFormatter(1, 0)); cb.outline.set_visible(False); cb.set_label("not on time", color=MUTED)
        ax.spines[:].set_visible(False); ax.tick_params(colors=MUTED, length=0)
        worst_h = piv.idxmin(axis=1)
        ttl = (f"Departures from {int(worst_h.min()):02d}:00–{int(worst_h.max()):02d}:00 are the least reliable every day"
               if worst_h.max() - worst_h.min() <= 3 else "The least reliable departure hour differs by weekday")
        ax.set_title(ttl, loc="left", fontsize=10, fontweight="bold")
        paths.append(_save(fig, out / "makeover_3_after.png"))
    return paths
