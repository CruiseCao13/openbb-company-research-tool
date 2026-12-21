"""Render README figures with matplotlib using the original private EXP-001 directory."""
import json
import sys
from hashlib import sha256
from pathlib import Path

import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(OUT.parents[1] / "scripts"))
from research_math import drawdown_path

PAPER, INK, GREY, RULE, RED = "#faf9f4", "#192b30", "#516267", "#d6d9d3", "#ba431d"
NAMES = ["AAPL", "MSFT", "NVDA"]


def page(height, title, subtitle):
    fig = plt.figure(figsize=(10, height), facecolor=PAPER, dpi=165)
    fig.text(.045, 1-.23/height, title, va="top", color=INK, family="DejaVu Serif", size=21)
    fig.text(.046, 1-.68/height, subtitle, va="top", color=GREY, size=11)
    return fig


def save(fig, filename):
    fig.savefig(OUT / filename, facecolor=PAPER)
    plt.close(fig)


def render(folder):
    raw = (folder / "manifest.json").read_bytes()
    if sha256(raw).hexdigest() != "6162b042cf27843370d80a8e05ce84ebe22293bf355431098337ccbc52874d57":
        raise ValueError("Expected the original EXP-001 manifest")

    def read(name):
        data = (folder / name).read_bytes()
        if sha256(data).hexdigest() != json.loads(raw)["sources"][name]["sha256"]:
            raise ValueError(name)
        return json.loads(data)

    fig = page(5.3, "How far did prices fall from their peaks?",
               "Daily close relative to the highest close so far in the sample, excluding dividends")
    for i, symbol in enumerate(NAMES):
        frame = pd.DataFrame(read(symbol + "_sdk.json"))
        frame.index = pd.to_datetime(frame.date)
        dd = drawdown_path(frame.close) * 100
        trough = dd.idxmin()
        y = .63 - .218*i
        ax = fig.add_axes([.165, y, .64, .194], facecolor=PAPER)
        ax.set(xlim=(pd.Timestamp("2020-01-01"), pd.Timestamp("2025-01-01")), ylim=(-72, 0))
        ax.axis("off")
        for year in range(2020, 2026):
            ax.axvline(pd.Timestamp(year, 1, 1), color=RULE, lw=.65)
        ax.axhline(0, color=GREY, lw=.9)
        ax.axhline(-50, color=RULE, lw=.6, ls="--")
        ax.fill_between(dd.index, dd.to_numpy(), 0, color="#bed5d2")
        ax.plot(dd.index, dd, lw=.85, color="#18565d")
        ax.scatter(trough, dd.min(), color=RED, edgecolor=PAPER, s=46, zorder=5)
        fig.text(.045, y+.145, symbol, weight="bold", color=INK, size=13)
        fig.text(.15, y+.05, "−50%", ha="right", color=GREY, size=9)
        fig.text(.956, y+.10, f"−{abs(dd.min()):.1f}%", ha="right", color=RED, size=17)
        fig.text(.956, y+.047, trough.strftime("%d %b %Y"), ha="right", color=GREY, size=10)
    for i in range(5):
        fig.text(.229+i*.128, .15, str(2020+i), ha="center", color=GREY, size=11)
    fig.text(.045, .047, "Source: Yahoo Finance via yfinance, EXP-001.  Dots mark the deepest drawdown in each series.", size=10, color=GREY)
    save(fig, "experiment-001.png")

    fig = page(3.6, "When did the annual report reach the SEC?",
               "Calendar days from fiscal year end to 10-K acceptance in New York, 2024 filings")
    for i, symbol in enumerate(NAMES):
        r = read(symbol + "_sec_submissions.json")["filings"]["recent"]
        [(end, accepted)] = [(pd.Timestamp(d), pd.Timestamp(t).tz_convert("America/New_York"))
                             for d, t, form in zip(r["reportDate"], r["acceptanceDateTime"], r["form"])
                             if form == "10-K" and t.startswith("2024")]
        days = (accepted.date()-end.date()).days
        y = .62-.175*i
        fig.text(.045, y, symbol, weight="bold", color=INK, va="center", size=13)
        fig.text(.15, y, end.strftime("%d %b"), va="center", color=GREY, size=11)
        x = .26 + days*.014
        fig.add_artist(mpl.lines.Line2D([.26, x], [y, y], transform=fig.transFigure,
                       color="#18565d", lw=2, marker="o", markersize=6))
        fig.text(x+.02, y, accepted.strftime("%d %b"), va="center", color=INK, size=11)
        fig.text(.95, y, f"{days} days", color=RED, va="center", ha="right", size=13)
    fig.text(.045, .07, "Source: SEC submissions. Earlier earnings announcements may contain some of the same information.", size=10, color=GREY)
    save(fig, "research-architecture.png")

    fig = page(3.6, "Microsoft dividends: two dates to track",
               "Days from the vendor event date to the shareholder record date")
    sdk = read("MSFT_sdk.json")
    events = [pd.Timestamp(row["date"]) for row in sdk if row["dividend"] and "2022-11" <= row["date"] < "2024-09"]
    records = pd.to_datetime(["2022-11-17", "2023-02-16", "2023-05-18", "2023-08-17",
                              "2023-11-16", "2024-02-15", "2024-05-16", "2024-08-15"])
    ax = fig.add_axes([.15,.31,.80,.34], facecolor=PAPER)
    gaps = (records - pd.DatetimeIndex(events)).days
    ax.set(ylim=(-.2,1.25), xlim=(-.45,7.45))
    ax.set_yticks([0,1], ["Same day", "1 day"])
    ax.set_xticks(range(8), [d.strftime("%b ’%y") for d in records])
    ax.tick_params(length=0, colors=GREY, labelsize=10, pad=8)
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.grid(axis="y", color=RULE)
    ax.vlines(range(8),0,gaps,color="#18565d",lw=2)
    ax.scatter(range(8),gaps,s=80,color=[RED if g==0 else "#18565d" for g in gaps],zorder=4)
    fig.text(.045,.07,"Source: Microsoft FY2024 10-K, Note 16, and yfinance. These offsets cannot establish an ex-dividend rule.",size=10,color=GREY)
    save(fig,"risk-preflight.png")


if __name__ == "__main__":
    render(Path(sys.argv[1]))
