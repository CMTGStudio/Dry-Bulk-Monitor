# Dry Cargo Ledger - Step 3: the chart
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

exports = pd.read_csv("weekly_exports.csv", index_col=0, parse_dates=True)

avg = exports.rolling(4).mean()                 # 4-week average smooths out ship timing
last_year = avg.shift(52)                       # same weeks a year earlier
recent = avg.tail(26)                           # last 6 months
recent_ly = last_year.loc[recent.index]
latest = exports.index[-1]

fig, axes = plt.subplots(1, 2, figsize=(12, 6.75), dpi=100)
colours = {"Pilbara": "#C8102E", "Brazil": "#00843D"}

for ax, g in zip(axes, ["Pilbara", "Brazil"]):
    ax.bar(exports.tail(26).index, exports[g].tail(26), width=5, color=colours[g], alpha=0.18,
           label="Weekly")
    ax.plot(recent.index, recent[g], color=colours[g], linewidth=2.5, label="4-week average, 2026")
    ax.plot(recent.index, recent_ly[g], color="#555555", linewidth=1.5, linestyle="--",
            label="4-week average, a year earlier")
    yoy = (recent[g].iloc[-1] / recent_ly[g].iloc[-1] - 1) * 100
    ax.set_title(f"{g}: {recent[g].iloc[-1]:.1f}Mt a week, {yoy:+.0f}% on last year",
                 loc="left", fontsize=13, fontweight="bold")
    ax.set_ylabel("Million tonnes per week")
    ax.set_ylim(0, exports[g].tail(26).max() * 1.15)
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="y", alpha=0.3)
    ax.xaxis.set_major_formatter(matplotlib.dates.DateFormatter("%b"))
    ax.legend(frameon=False, fontsize=9, loc="upper center", bbox_to_anchor=(0.5, -0.08), ncol=3)

fig.suptitle(f"Pilbara iron ore exports slip in November (week to {latest:%d %b %Y})", x=0.01, ha="left",
             fontsize=16, fontweight="bold")
fig.text(0.01, 0.01, "Source: IMF PortWatch, UN Global Platform (estimated dry bulk exports). "
         "Pilbara: Port Hedland, Dampier, Port Walcott. Brazil: Tubarao, Itaqui, Itaguai. "
         "Market intel: Adam Gormley", fontsize=8.5, color="#555555")
fig.tight_layout(rect=[0, 0.04, 1, 0.95])
fig.savefig("chart.png")
print("Saved chart.png")