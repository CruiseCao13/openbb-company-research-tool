"""Static, dependency-free SVG exhibits for the paired study."""
from datetime import date
from html import escape

INK = "#132f49"
TEAL = "#00776e"
BLUE = "#315cb4"
MUTED = "#52677b"
RULE = "#dbe4eb"
ASSETS = (("AAPL", BLUE), ("SPY", TEAL))


class Figure:
    def __init__(self, title, subtitle, height):
        self.parts = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="1040" height="{height}" '
            f'viewBox="0 0 1040 {height}" role="img"><title>{escape(title)}</title>',
            '<rect width="100%" height="100%" fill="#ffffff"/>',
            '<g font-family="Arial, Helvetica, sans-serif">']
        self.text(34, 40, title, 25, bold=True)
        self.text(34, 67, subtitle, 16, MUTED)

    def text(self, x, y, value, size=16, color=INK, anchor="start", bold=False):
        self.parts.append(f'<text x="{x:.1f}" y="{y:.1f}" fill="{color}" font-size="{size}" '
                          f'font-weight="{700 if bold else 400}" text-anchor="{anchor}">'
                          f'{escape(str(value))}</text>')

    def box(self, x, y, w, h, color):
        self.parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" fill="{color}"/>')

    def line(self, xy, color=RULE, width=1):
        coords = " ".join(f"{x:.1f},{y:.1f}" for x, y in xy)
        self.parts.append(f'<polyline points="{coords}" stroke="{color}" fill="none" '
                          f'stroke-linejoin="round" stroke-width="{width}"/>')

    def legend(self, entries):
        for i, (name, color) in enumerate(entries):
            x = 758 + 143*i
            self.box(x, 28, 15, 12, color)
            self.text(x+22, 40, name, 16, color, bold=True)

    def svg(self):
        return "\n".join(self.parts + ["</g></svg>"])+"\n"


def architecture(_study):
    f = Figure("How a calculation reaches the reader",
               "Local files and caller inputs enter through separate paths. The kernel has no network dependency.", 446)
    columns = [
        ("01   INPUT", ("Parquet captures", "Yahoo data · SEC XBRL"),
         ("Caller observations", "Prices · actions · schedule")),
        ("02   NORMALIZE", ("DuckDB → SQLite", "capture.py · store.py"),
         ("Validate the request", "verification.py · calendar")),
        ("03   COMPUTE", ("Company valuation", "Cash flows · DCF · ratios"),
         ("Returns and risk", "Wealth · tails · statistics")),
        ("04   OUTPUT", ("Stored snapshots", "Python · CLI · local MCP"),
         ("Structured results", "Metrics · diagnostics"))]
    for i, (label, top, bottom) in enumerate(columns):
        x = 32 + 250*i
        f.text(x, 111, label, 15, TEAL, bold=True)
        for y, (name, detail) in zip((126, 239), (top, bottom)):
            f.box(x, y, 222, 78, "#edf3f8")
            f.text(x+12, y+30, name, 17, bold=True)
            f.text(x+12, y+56, detail, 15, MUTED)
            if i != 3:
                f.text(x+236, y+47, "→", 23, TEAL, "middle")
    f.text(393, 229, "↓", 24, TEAL, "middle")
    f.text(643, 229, "↑", 24, TEAL, "middle")
    f.box(32, 350, 972, 72, INK)
    f.text(49, 379, "Independent checks and publication", 18, "#ffffff", bold=True)
    f.text(49, 404, "Study inputs → FinanceToolkit and base R → comparison table → Markdown report and SVG figures", 16, "#dbedfb")
    return f.svg()


def performance(d):
    f = Figure("Price change and reinvested return", f'{d["start"]} to {d["end"]}  /  USD  /  cumulative change', 285)
    f.legend([("Price", "#8396ab"), ("Total", TEAL)])
    for i, (ticker, _) in enumerate(ASSETS):
        y = 110+i*89
        f.text(35, y+16, ticker, 19, bold=True)
        values = (d[ticker]["price_return"], d[ticker]["checks"]["total_return"]["value"])
        for j, (v, color) in enumerate(zip(values, ("#8396ab", TEAL))):
            length = v * 4350
            f.box(124, y-14+31*j, length, 23, color)
            f.text(135+length, y+4+31*j, f"{v:.2%}", 17, bold=True)
    return f.svg()


def wealth(d):
    f = Figure("Wealth and drawdown", "Month-end observations plus the daily low in drawdown. Lines connect sampled points.", 481)
    f.legend(ASSETS)
    start = date.fromisoformat(d["start"])

    def x(day):
        return 92 + 825 * (date.fromisoformat(day)-start).days / (date.fromisoformat(d["end"])-start).days

    for key, top, high, ticks, scale, label in [
        ("wealth", 112, 120, [70, 85, 100, 115], 2.8, "Wealth  /  initial value 100"),
        ("drawdown", 301, 0, [-30, -20, -10, 0], 3.9, "Drawdown  /  % below daily peak")]:
        f.text(34, top-14, label, 16, bold=True)
        for tick in ticks:
            y = top+(high-tick)*scale
            f.line([(92, y), (917, y)])
            f.text(76, y+5, tick, 15, MUTED, "end")
        for ticker, color in ASSETS:
            rows = d[ticker]["points"]
            line = [(x(v["date"]), top+(high-v[key])*scale) for v in rows]
            f.line(line, color, 3)
            if key == "drawdown":
                i = max(range(len(line)), key=lambda n: line[n][1])
                u, v = line[i]
                f.box(u-4, v-4, 8, 8, color)
                # Put simultaneous trough labels on opposite sides of the recovery lines.
                dx, anchor = (-26, "end") if ticker == "SPY" else (12, "start")
                trough = d[ticker]["checks"]["max_drawdown"]["value"]
                f.text(u+dx, v+15, f"{trough:.2%}", 16, color, anchor, True)
            else:
                f.text(932, line[-1][1]+5, f'{rows[-1][key]:.2f}', 16, color, bold=True)
    for row in d["SPY"]["points"]:
        day = date.fromisoformat(row["date"])
        if day.day >= 26 and day.month % 3 == 0:
            f.text(x(row["date"]), 458, day.isoformat(), 15, MUTED, "middle")
    return f.svg()


def distribution(d):
    f = Figure("Daily total returns", f'{d["returns"]} sessions per instrument  /  observations in each return band (%)', 370)
    f.legend(ASSETS)
    for tick in range(0, 121, 30):
        f.line([(78, 285-1.55*tick), (999, 285-1.55*tick)])
        f.text(62, 290-1.55*tick, tick, 15, MUTED, "end")
    for i, (left, right) in enumerate(zip(d["bins_pct"], d["bins_pct"][1:])):
        x = 124+92*i
        for j, (ticker, color) in enumerate(ASSETS):
            count = d[ticker]["counts"][i]
            f.box(x-28+29*j, 285-1.55*count, 26, 1.55*count, color)
            f.text(x-15+29*j, 278-1.55*count, count, 14, color, "middle")
        f.text(x, 311, f"{left} to {right}", 14, INK, "middle")
    f.text(34, 349, "Each band includes its lower boundary. The outer bands are wider to retain extreme days.", 15, MUTED)
    return f.svg()


def statements(d):
    f = Figure("Apple financial performance", "USD billions  /  fiscal years ending in September", 347)
    for i, (key, label, color, limit) in enumerate([
        ("revenue", "Revenue", INK, 450), ("income", "Net income", BLUE, 130), ("fcf", "Free cash flow", TEAL, 130)]):
        x = 34+332*i
        f.text(x, 106, label, 18, color, bold=True)
        f.line([(x, 287), (x+301, 287)])
        for j, row in enumerate(d["AAPL"]["statements_usd_bn"]):
            value = row[key]
            height = 151*value/limit
            pos = x+30+j*60
            f.box(pos-18, 287-height, 36, height, color)
            f.text(pos, 279-height, f"{value:.1f}", 15, INK, "middle")
            f.text(pos, 311, row["period"][:4], 15, MUTED, "middle")
    f.text(34, 337, "Each panel starts at zero with its own scale. Free cash flow equals operating cash flow less cash capital expenditure.", 14, MUTED)
    return f.svg()


def sensitivity(d):
    g = d["AAPL"]["grid"]
    a, values = g["assumptions"], g["usd_per_share"]
    f = Figure("Apple equity value per share", "USD  /  five years of constant growth  /  2% terminal growth  /  nominal year-end cash flows", 404)
    f.text(37, 136, "Equity cost", 17, bold=True)
    f.text(598, 103, "Annual growth in the equity cash proxy", 16, MUTED, "middle")
    for j, growth in enumerate(a["growth"]):
        f.text(286+156*j, 136, f"{growth:.0%}", 17, INK, "middle", True)
    for i, (cost, row) in enumerate(zip(a["equity_costs"], values)):
        y = 152+47*i
        f.text(39, y+29, f"{cost:.0%}", 17, bold=True)
        for j, value in enumerate(row):
            shade = min(4, max(0, int((value-50)//23)))
            color = ["#eaf4f3", "#c8e5e0", "#86c5ba", "#297f78", "#08534f"][shade]
            f.box(210+156*j, y, 153, 44, color)
            f.text(286+156*j, y+28, f"{value:.2f}", 18, "white" if shade >= 3 else INK, "middle", True)
    return f.svg()


def verification(d):
    f = Figure("Independent numerical checks", "SPY  /  absolute differences in unrounded metric units  /  returns and losses in decimals", 424)
    for x, label in zip([34, 390, 626, 771], ["Metric", "|Python − R|", "|Python − Toolkit|", "Toolkit comparison"]):
        f.text(x, 107, label, 16, MUTED, "end" if x in (390, 626) else "start", True)
    for i, k in enumerate(("total_return", "annualized_return", "volatility", "max_drawdown", "sharpe", "sortino", "var", "expected_shortfall")):
        row = d["SPY"]["checks"][k]
        y = 140+35*i
        f.line([(34, y-23), (1004, y-23)])
        f.text(34, y, "VaR" if k=="var" else k.replace("_", " ").capitalize(), 17)
        for x, v in [(390, row["r_delta"]), (626, row["difference"])]:
            f.text(x, y, f"{abs(v):.3e}", 17, INK, "end")
        f.text(771, y, row["status"], 15, TEAL if row["status"]=="MATCH" else "#934513", bold=True)
    return f.svg()


FIGURES = (architecture, performance, wealth, distribution, statements, sensitivity, verification)
