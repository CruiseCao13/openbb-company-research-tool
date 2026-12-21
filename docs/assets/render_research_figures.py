"""Render documentation graphics from the public EXP-001 aggregate counts.

No raw market data or estimated investing performance is embedded.
Run: python docs/assets/render_research_figures.py
"""
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch
import numpy as np

OUT = Path(__file__).resolve().parent
BG, PANEL, WHITE, MUTED, TEAL, BLUE, AMBER, RED = "#0B1421", "#142436", "#E9F1FA", "#A2B3C8", "#50D8C5", "#7FAEFF", "#F1B95D", "#FF888B"
plt.rcParams.update({"font.family": "DejaVu Sans", "text.color": WHITE, "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED, "font.size": 12})
def board(title, subtitle, height=5.1):
    fig, ax = plt.subplots(figsize=(12, height), facecolor=BG)
    ax.set(xlim=(0, 12), ylim=(0, height))
    ax.set_axis_off()
    fig.subplots_adjust(left=0, right=1, top=1, bottom=0)
    ax.text(.48, height-.44, title, fontsize=22, weight="bold", va="top")
    ax.text(.5, height-1.02, subtitle, fontsize=10.5, color=MUTED, va="top")
    return fig, ax
def box(ax,x,y,w,h,heading,body,c=TEAL):
    ax.add_patch(FancyBboxPatch((x,y),w,h,boxstyle="round,pad=0.025,rounding_size=.12",facecolor=PANEL,edgecolor=c,linewidth=1.25))
    ax.text(x+.17,y+h-.25,heading,fontsize=13,weight="bold",color=c,va="top")
    ax.text(x+.17,y+h-.65,body,fontsize=9.5,color=WHITE,va="top",linespacing=1.45)
def arrow(ax,x1,y1,x2,y2,c=MUTED):
    ax.add_patch(FancyArrowPatch((x1,y1),(x2,y2),arrowstyle="-|>",mutation_scale=15,color=c,linewidth=1.25))
def save(fig,name):
    fig.savefig(OUT/name,dpi=120,facecolor=BG,pad_inches=0)
    plt.close(fig)

fig,ax=board("Financial research, built on evidence","System architecture  /  solid teal: implemented or partial  ·  amber: planned")
box(ax,.5,2.26,2.45,1.48,"Data & provenance","Yahoo / SEC snapshots\nCalendar · Parquet")
box(ax,3.28,2.26,2.45,1.48,"Python research","Canonical math\nStatistical models*",TEAL)
box(ax,6.06,2.26,2.45,1.48,"Risk preflight","Evidence checks\nDefault: NO_ACTION",TEAL)
box(ax,8.84,2.26,2.66,1.48,"Simulated decision*","Valuation · strategy\nPaper ledger",AMBER)
for x in (2.95,5.73,8.51): arrow(ax,x,3,x+.32,3)
box(ax,.5,.46,5.6,1.18,"Rust · engineering","CLI / orchestration / contracts / audit")
box(ax,6.45,.46,5.05,1.18,"R · independent verification*","Separate statistical reference implementations",AMBER)
ax.text(11.5,4.04,"* Planned, not validated",ha="right",color=AMBER,fontsize=9)
save(fig,"research-architecture.png")

fig,ax=board("EXP-001  |  US market snapshot","Actual capture · 2020–2024 fixed interval · three listed companies",5.5)
for x,n,label in [(0.55,"3,774","Daily market rows"),(4.42,"780","Selected SEC fact rows"),(8.29,"0","Missing library sessions")]:
    ax.add_patch(FancyBboxPatch((x,3.3),3.15,.95,boxstyle="round,pad=.03,rounding_size=.1",facecolor=PANEL,edgecolor="none"))
    ax.text(x+.18,3.94,n,fontsize=23,color=TEAL,weight="bold",va="center")
    ax.text(x+.18,3.49,label,fontsize=10,color=MUTED,va="center")
ax.text(.55,2.96,"Eligible SEC fact rows by issuer",fontsize=13,weight="bold")
for i,(symbol,n) in enumerate([("AAPL",417),("MSFT",188),("NVDA",175)]):
    y=2.39-i*.61
    ax.text(.55,y,symbol,weight="bold",va="center")
    ax.barh(y,n/417*6.3,left=2.0,height=.32,color=[TEAL,BLUE,"#9C99F2"][i])
    ax.text(2.14+n/417*6.3,y,str(n),va="center",fontsize=12)
ax.text(.55,.40,"Coverage: 1,258 sessions each against Exchange Calendars 4.11.1 (XNAS alias XNYS).\nIndependent quote verification and full historical PIT remain unresolved.",color=MUTED,fontsize=10,linespacing=1.4)
save(fig,"experiment-001.png")

fig,ax=board("Risk preflight  |  fail closed","EXP-001 evidence is inspectable; incomplete prerequisites cannot unlock a decision.",5.0)
box(ax,.5,1.15,3.25,2.45,"Observed evidence","✓  Structure and calendar\n✓  Same-upstream consistency\n✓  Selected issuer events\n✓  Selected SEC facts",TEAL)
box(ax,4.36,1.15,3.25,2.45,"Unresolved prerequisites","•  Independent quote feed\n•  Total return and full PIT\n•  Out-of-sample validation\n•  Portfolio / execution limits",AMBER)
box(ax,8.22,1.15,3.28,2.45,"NO_ACTION","BLOCKED\nResearch ready: false\nExecution allowed: false\nLive trading: disabled",RED)
arrow(ax,3.75,2.40,4.35,2.40)
arrow(ax,7.61,2.40,8.21,2.40)
ax.text(.5,.55,"Current implementation: standalone deterministic preflight only; no broker, strategy or risk execution interface.",fontsize=10,color=MUTED)
save(fig,"risk-preflight.png")
