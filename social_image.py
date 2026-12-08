"""Render the Pilbara Open Graph image with Matplotlib, not Kaleido."""

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
from matplotlib import font_manager
from matplotlib import image as mpimg
from matplotlib import pyplot as plt
from matplotlib.lines import Line2D

import dbm_style as ui
from site_data import CHART_WINDOW_DAYS, trailing_comparison, trailing_reading


def render_og(item, destination):
    brand = ui.BRAND
    try:
        font_path = font_manager.findfont(
            font_manager.FontProperties(family=brand["font_display"]),
            fallback_to_default=False,
        )
        font = font_manager.FontProperties(fname=font_path)
    except ValueError:
        # Matplotlib's bundled font keeps builds portable without OS font installs.
        font = font_manager.FontProperties(family="DejaVu Sans")
    comparison = trailing_comparison(item.average).tail(CHART_WINDOW_DAYS)
    latest, yoy, wow = trailing_reading(item)
    fig = plt.figure(figsize=(12, 6.3), dpi=100, facecolor=brand["paper"])
    try:
        logo = fig.add_axes((.048, .855, .055, .09))
        logo.imshow(mpimg.imread(ui.ICON_PNG), interpolation="nearest")
        logo.axis("off")
        fig.text(.117, .89, brand["name"].upper(), fontproperties=font,
                 fontsize=24, weight="bold", color=brand["ink"])
        fig.text(.117, .85, brand["tagline"], fontproperties=font,
                 fontsize=12, color=brand["muted"])
        fig.add_artist(Line2D((.05, .95), (.83, .83), transform=fig.transFigure,
                              color=brand["ink"], linewidth=2.5))
        fig.text(.055, .765, "PILBARA IRON ORE EXPORTS", fontproperties=font,
                 fontsize=12, weight="bold", color=brand["ore"])
        headline = fig.text(
            .055, .685, ui.finding("Pilbara iron ore exports", yoy, wow),
            fontproperties=font, fontsize=22, weight="bold", color=brand["ink"],
        )
        fig.canvas.draw()
        available_width = fig.bbox.width * .89
        headline_width = headline.get_window_extent(fig.canvas.get_renderer()).width
        if headline_width > available_width:
            headline.set_fontsize(22 * available_width / headline_width)
        fig.text(.95, .765, f"{latest:.1f} Mt / week", ha="right",
                 fontproperties=font, fontsize=16, weight="bold", color=brand["ink"])
        axis = fig.add_axes((.065, .17, .85, .43), facecolor=brand["paper"])
        axis.plot(comparison.index, comparison["current"], color=brand["ink"],
                  linewidth=2.4, label="This year")
        axis.plot(comparison.index, comparison["earlier"], color=brand["steel"],
                  linewidth=1.5, linestyle=(0, (4, 3)), label="A year earlier")
        axis.scatter(comparison.index[-1], latest, color=brand["ore"],
                     edgecolor=brand["raised"], linewidth=1.5, s=65, zorder=5)
        axis.annotate(f"{latest:.1f}", (comparison.index[-1], latest),
                      xytext=(8, 0), textcoords="offset points",
                      color=brand["ore"], weight="bold", fontsize=12, va="center")
        positions = [round(i * (len(comparison) - 1) / 3) for i in range(4)]
        axis.set_xticks(comparison.index[positions])
        axis.xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
        axis.set_xlim(comparison.index[0], comparison.index[-1])
        axis.grid(axis="y", color=brand["hairline"], linewidth=.75)
        axis.set_axisbelow(True)
        axis.tick_params(axis="both", colors=brand["muted"], labelsize=11, length=0, pad=8)
        for name, spine in axis.spines.items():
            spine.set_visible(name == "bottom")
            spine.set_color(brand["hairline"])
        axis.legend(loc="upper left", bbox_to_anchor=(0, 1.13), frameon=False,
                    ncol=2, fontsize=11, labelcolor=brand["ink_2"])
        fig.text(.055, .065,
                 f"Million tonnes per week · Rolling 28 days, weekly rate · Data to {item.daily_data_to:%d %b %Y}",
                 fontproperties=font, fontsize=11, color=brand["muted"])
        fig.text(.95, .065, f"Market intel by {brand['author']}", ha="right",
                 fontproperties=font, fontsize=11, color=brand["muted"])
        fig.savefig(destination, dpi=100, facecolor=brand["paper"])
    finally:
        plt.close(fig)
