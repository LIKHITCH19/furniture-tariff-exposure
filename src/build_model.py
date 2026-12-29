"""Excel landed-cost model (output/landed_cost_model.xlsx).

Duty rates come from the Census data. The company inputs (volumes, sourcing
mix, freight) are placeholders. Results are all Excel formulas so the
workbook keeps working when the inputs change.

Needs output/08 and output/09 (run src/run_analysis.py first) for the
Section 232 coverage and the IEEPA rates.
"""

from pathlib import Path

import duckdb
from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.workbook.properties import CalcProperties

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "processed" / "furniture_imports.csv"
STEP_FILE = ROOT / "output" / "08_section232_step.csv"
IEEPA_FILE = ROOT / "output" / "09_ieepa_refund_estimate.csv"
OUT_FILE = ROOT / "output" / "landed_cost_model.xlsx"

# ---------------------------------------------------------------------------
# What the model covers
# ---------------------------------------------------------------------------

LINES = [  # hs6, label, annual purchases at China FOB prices (illustrative)
    ("940161", "Upholstered wood-frame seating", 12_000_000),
    ("940350", "Wooden bedroom furniture", 8_000_000),
    ("940360", "Other wooden furniture", 7_000_000),
    ("940340", "Kitchen cabinets and vanities", 5_000_000),
    ("940171", "Upholstered metal-frame seating", 4_000_000),
    ("940320", "Other metal furniture", 4_000_000),
]
ORIGINS = ["China", "Vietnam", "Malaysia", "Indonesia", "Cambodia", "Mexico"]

# Illustrative cost assumptions by origin - replace with real quotes.
FREIGHT = [0.07, 0.075, 0.075, 0.08, 0.08, 0.035]   # % of FOB
MPF_APPLIES = [1, 1, 1, 1, 1, 0]   # USMCA-originating goods are exempt
HMF_APPLIES = [1, 1, 1, 1, 1, 0]   # ocean freight only; Mexico moves by truck/rail
MPF_RATE, HMF_RATE = 0.003464, 0.00125

# Today's sourcing mix (illustrative), same origin order as ORIGINS
CURRENT_MIX = {
    "940161": [0.45, 0.40, 0.10, 0.05, 0, 0],
    "940350": [0.30, 0.55, 0.10, 0.05, 0, 0],
    "940360": [0.40, 0.45, 0.10, 0.05, 0, 0],
    "940340": [0.50, 0.40, 0.10, 0, 0, 0],
    "940171": [0.65, 0.35, 0, 0, 0, 0],
    "940320": [0.70, 0.25, 0, 0, 0, 0.05],
}

# Rates computed off less than this much trade are too thin to trust; those
# cells fall back to the origin's rate across all furniture lines.
MIN_VALUE = 2_000_000
MIN_MONTH_VALUE = 500_000    # same idea for a single month (IEEPA rates)

# Illustrative finance assumptions
GROSS_MARGIN = 0.40          # gross margin before the 2025 tariffs
P_INCREASE = 0.50            # chance the Jan 1, 2027 increase takes effect
MOVE_MONTH = 4               # month the China volume moves in the "move" case
REFUND_RATE = 0.06           # CBP overpayment interest, corporations

# ---------------------------------------------------------------------------
# Styles (standard model conventions: blue = input, black = formula,
# green = link to another sheet, yellow fill = assumption to review)
# ---------------------------------------------------------------------------

FONT = "Arial"
F_BASE = Font(name=FONT, size=10)
F_INPUT = Font(name=FONT, size=10, color="0000FF")
F_LINK = Font(name=FONT, size=10, color="008000")
F_BOLD = Font(name=FONT, size=10, bold=True)
F_TITLE = Font(name=FONT, size=14, bold=True)
F_HEAD = Font(name=FONT, size=11, bold=True)
F_NOTE = Font(name=FONT, size=9, italic=True, color="595959")
F_WARN = Font(name=FONT, size=10, bold=True, color="C00000")
FILL_INPUT = PatternFill("solid", fgColor="FFFF00")
FILL_HEAD = PatternFill("solid", fgColor="D9E1F2")
FILL_TOTAL = PatternFill("solid", fgColor="F2F2F2")
THIN = Side(style="thin", color="BFBFBF")
BOX = Border(top=THIN, bottom=THIN, left=THIN, right=THIN)

USD = '$#,##0;($#,##0);"-"'
PCT = '0.0%;(0.0%);"-"'
PCT2 = '0.00%;(0.00%);"-"'
PTS = '+0.0;-0.0;"-"'
IDX = '0.00'
MON = 'mmm yyyy'

O_COLS = [get_column_letter(4 + i) for i in range(len(ORIGINS))]   # D..I
FIRST_O, LAST_O = O_COLS[0], O_COLS[-1]


def put(ws, ref, value, font=F_BASE, fmt=None, fill=None, border=False, align=None):
    cell = ws[ref]
    cell.value = value
    cell.font = font
    if fmt:
        cell.number_format = fmt
    if fill:
        cell.fill = fill
    if border:
        cell.border = BOX
    if align:
        cell.alignment = align
    return cell


def header_row(ws, row, labels, start_col=2):
    for i, label in enumerate(labels):
        c = ws.cell(row=row, column=start_col + i, value=label)
        c.font = F_BOLD
        c.fill = FILL_HEAD
        c.border = BOX
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)


def widths(ws, spec):
    for col, w in spec.items():
        ws.column_dimensions[col].width = w


# ---------------------------------------------------------------------------
# Real duty rates from the Census data
# ---------------------------------------------------------------------------

def observed_rates():
    con = duckdb.connect()
    con.execute(f"""
        CREATE TABLE imports AS
        SELECT * FROM read_csv_auto('{DATA}', types={{'hs6': 'VARCHAR', 'country_code': 'VARCHAR'}})
    """)
    latest = con.execute("SELECT MAX(month) FROM imports").fetchone()[0]

    def rates(where):
        rows = con.execute(f"""
            SELECT country, hs6,
                   SUM(consumption_imports_usd) AS value,
                   SUM(calculated_duty_usd)     AS duty
            FROM imports
            WHERE {where}
            GROUP BY GROUPING SETS ((country, hs6), (country))
        """).fetchall()
        out = {}
        for country, hs6, value, duty in rows:
            out[(country, hs6 or "ALL")] = (value, duty / value if value else None)
        return out

    window = (f"month > DATE '{latest}' - INTERVAL 3 MONTH "
              f"AND month <= DATE '{latest}'")
    current = rates(window)
    base = rates("year = 2024")
    start = con.execute(f"SELECT MIN(month) FROM imports WHERE {window}").fetchone()[0]
    return current, base, start, latest


def step_inputs():
    """Covered share and scheduled Section 232 rates per model line (0 if none)."""
    con = duckdb.connect()
    rows = con.execute(f"""
        SELECT hs6, covered_share, rate_2026, rate_2027
        FROM read_csv_auto('{STEP_FILE}', types={{'hs6': 'VARCHAR'}})
    """).fetchall()
    return {hs6: (share, r26, r27) for hs6, share, r26, r27 in rows}


def ieepa_rates():
    """IEEPA duty as a share of value, by month, model line and origin."""
    con = duckdb.connect()
    con.execute(f"""
        CREATE TABLE est AS
        SELECT * FROM read_csv_auto('{IEEPA_FILE}', types={{'hs6': 'VARCHAR'}})
    """)
    cell = {(m, h, o): (v, d) for m, h, o, v, d in con.execute(
        "SELECT month, hs6, supplier, consumption_usd, ieepa_duty_usd FROM est").fetchall()}
    whole = {(m, o): d / v for m, o, v, d in con.execute("""
        SELECT month, supplier, SUM(consumption_usd), SUM(ieepa_duty_usd)
        FROM est GROUP BY 1, 2 HAVING SUM(consumption_usd) > 0""").fetchall()}
    months = [r[0] for r in con.execute("SELECT DISTINCT month FROM est ORDER BY 1").fetchall()]

    def rate(month, hs6, origin):
        value, duty = cell.get((month, hs6, origin), (0, 0))
        if value >= MIN_MONTH_VALUE:
            return duty / value
        return whole.get((month, origin), 0)

    return months, rate


def seasonality():
    """Share of a year's furniture imports landing in each calendar month (2023-24)."""
    con = duckdb.connect()
    rows = con.execute(f"""
        SELECT month(month) AS m, SUM(general_imports_usd)
        FROM read_csv_auto('{DATA}')
        WHERE year IN (2023, 2024)
        GROUP BY 1 ORDER BY 1
    """).fetchall()
    total = sum(v for _, v in rows)
    return [v / total for _, v in rows]


def pick(table, origin, hs6):
    """Rate for one origin x line, falling back to the origin's all-line rate."""
    value, rate = table.get((origin, hs6), (0, None))
    if value and value >= MIN_VALUE and rate is not None:
        return rate, value, False
    _, all_rate = table.get((origin, "ALL"), (0, None))
    return all_rate, value or 0, True


# ---------------------------------------------------------------------------
# Sheets
# ---------------------------------------------------------------------------

def sheet_readme(wb, start, latest):
    ws = wb.active
    ws.title = "Read me"
    widths(ws, {"A": 2, "B": 110})
    put(ws, "B2", "Furniture landed-cost scenario model", F_TITLE)
    lines = [
        ("What this answers", F_HEAD),
        ("If a mid-size US furniture importer moves volume out of China, what happens to its total "
         "landed cost once duty, freight and fees are counted - and how much more can a new "
         "factory charge before the move stops saving money?", F_BASE),
        ("", F_BASE),
        ("What is real and what is assumed", F_HEAD),
        ("REAL: duty rates. 'Duty rates' holds the effective rate US importers actually paid "
         f"(calculated duty / customs value) by origin and product line, "
         f"{start:%b %Y}-{latest:%b %Y}, from the US Census Bureau international trade API.", F_BASE),
        ("ASSUMED: the company. Purchase volumes, today's sourcing mix, freight costs and factory "
         "prices are illustrative inputs for a $40M-a-year importer. Replace them with real "
         "numbers before using this for a decision.", F_BASE),
        ("", F_BASE),
        ("How to use it", F_HEAD),
        ("1. Inputs - change purchase volumes, factory prices, freight, and override any duty rate.", F_BASE),
        ("2. Scenarios - edit today's mix. Scenarios 2-4 move today's China volume elsewhere and "
         "update on their own; type over them to define a different scenario.", F_BASE),
        ("3. Results - landed cost for each scenario and the change against today.", F_BASE),
        ("4. Break-even - the highest factory price premium over China at which each origin is "
         "still cheaper landed.", F_BASE),
        ("5. Budget 2027 - duty and landed cost by month, with and without the Section 232 "
         "increase scheduled for Jan 1, 2027, and with the China volume moved.", F_BASE),
        ("6. Pricing - what the tariffs did to gross margin and the price increase that offsets "
         "them, plus a sensitivity table for the Vietnam move.", F_BASE),
        ("7. Refund - the IEEPA duty the importer could claim back from CBP, with interest.", F_BASE),
        ("", F_BASE),
        ("Cell colours", F_HEAD),
        ("Blue text = a typed-in number (input or data). Black = formula. Green = pulled from "
         "another sheet. Yellow fill = an assumption worth reviewing.", F_BASE),
        ("", F_BASE),
        ("Things to know before trusting a number", F_HEAD),
        ("- Duty is applied to the FOB value. US customs value is normally the transaction value, "
         "which excludes international freight, so this matches how duty is assessed.", F_BASE),
        ("- Observed rates are averages across everything shipped under that product code. A "
         "single SKU can sit above or below them (exclusions, USMCA qualification, Section 232 "
         "coverage at the 10-digit level).", F_BASE),
        ("- Mexico's rate is a blend: USMCA-qualifying goods enter duty-free, others do not. "
         "Whether your goods qualify changes the answer a lot.", F_BASE),
        (f"- The rate window ({start:%b}-{latest:%b %Y}) straddles a policy change: Section 301 "
         "tariffs replaced the 10% Section 122 tariff on Jul 24, 2026. Use the overrides on "
         "'Inputs' to test the newer statutory rates.", F_BASE),
        (f"- Cells with under ${MIN_VALUE/1e6:.0f}M of trade in the window use the origin's rate "
         "across all furniture lines instead (marked with a comment on 'Duty rates').", F_BASE),
        ("- Merchandise processing fee (0.3464%) and harbor maintenance fee (0.125%) are applied "
         "as flat percentages; the per-entry MPF minimum and maximum are ignored.", F_BASE),
    ]
    for i, (text, font) in enumerate(lines, start=4):
        put(ws, f"B{i}", text, font, align=Alignment(wrap_text=True, vertical="top"))


def sheet_rates(wb, current, base, start, latest):
    ws = wb.create_sheet("Duty rates")
    widths(ws, {"A": 2, "B": 9, "C": 32, **{c: 13 for c in O_COLS}})
    put(ws, "B1", "Observed effective duty rates", F_TITLE)
    put(ws, "B2", "Source: US Census Bureau international trade API, imports for consumption. "
                  "Rate = calculated duty / customs value.", F_NOTE)

    blocks = [
        (4, f"Effective duty rate, {start:%b}-{latest:%b %Y} (used by the model)", current, PCT),
        (13, "Effective duty rate, calendar 2024 (before the 2025 tariffs)", base, PCT),
    ]
    fallbacks = []
    for top, title, table, fmt in blocks:
        put(ws, f"B{top}", title, F_HEAD)
        header_row(ws, top + 1, ["HS6", "Product line", *ORIGINS])
        for i, (hs6, label, _) in enumerate(LINES):
            r = top + 2 + i
            put(ws, f"B{r}", hs6, border=True)
            put(ws, f"C{r}", label, border=True)
            for col, origin in zip(O_COLS, ORIGINS):
                rate, value, fell_back = pick(table, origin, hs6)
                cell = put(ws, f"{col}{r}", rate, F_INPUT, fmt, border=True)
                if fell_back:
                    cell.comment = Comment(
                        f"Only ${value:,.0f} of {origin} trade in this line - "
                        f"using {origin}'s rate across all furniture lines instead.", "Likhit Vardhan Chiliveri")
                    if top == 4:
                        fallbacks.append(f"{origin} / {label}")

    put(ws, "B22", "Change since 2024 (percentage points)", F_HEAD)
    header_row(ws, 23, ["HS6", "Product line", *ORIGINS])
    for i, (hs6, label, _) in enumerate(LINES):
        r = 24 + i
        put(ws, f"B{r}", hs6, border=True)
        put(ws, f"C{r}", label, border=True)
        for col in O_COLS:
            put(ws, f"{col}{r}", f"=({col}{6 + i}-{col}{15 + i})*100", fmt=PTS, border=True)

    put(ws, "B31", f"Goods value behind each rate above, {start:%b}-{latest:%b %Y} ($)", F_HEAD)
    header_row(ws, 32, ["HS6", "Product line", *ORIGINS])
    for i, (hs6, label, _) in enumerate(LINES):
        r = 33 + i
        put(ws, f"B{r}", hs6, border=True)
        put(ws, f"C{r}", label, border=True)
        for col, origin in zip(O_COLS, ORIGINS):
            value = current.get((origin, hs6), (0, None))[0] or 0
            put(ws, f"{col}{r}", value, F_INPUT, USD, border=True)

    note = ("Rates fell back to the origin's all-line rate for: " + "; ".join(fallbacks)
            if fallbacks else "No cells needed a fallback rate.")
    put(ws, "B40", note, F_NOTE)
    ws.freeze_panes = "D4"


def sheet_inputs(wb, step):
    ws = wb.create_sheet("Inputs", 1)
    widths(ws, {"A": 2, "B": 9, "C": 44, **{c: 13 for c in O_COLS}, "D": 17})
    put(ws, "B1", "Inputs", F_TITLE)
    put(ws, "B2", "Yellow cells are assumptions for an illustrative importer - replace with real figures.", F_NOTE)

    # 1. purchase volumes
    put(ws, "B4", "1. What the company buys each year", F_HEAD)
    header_row(ws, 5, ["HS6", "Product line", "Purchases at China FOB prices ($)"])
    for i, (hs6, label, volume) in enumerate(LINES):
        r = 6 + i
        put(ws, f"B{r}", hs6, border=True)
        put(ws, f"C{r}", label, border=True)
        put(ws, f"D{r}", volume, F_INPUT, USD, FILL_INPUT, border=True)
    put(ws, "C12", "Total", F_BOLD, fill=FILL_TOTAL, border=True)
    put(ws, "D12", "=SUM(D6:D11)", F_BOLD, USD, FILL_TOTAL, border=True)
    ws["D5"].alignment = Alignment(wrap_text=True, horizontal="center")
    ws.row_dimensions[5].height = 42

    # 2. cost assumptions by origin
    put(ws, "B14", "2. Cost assumptions by origin", F_HEAD)
    header_row(ws, 15, ["", "Assumption", *ORIGINS])
    rows = [
        (16, "Factory price vs China (1.00 = same price)", [1.0] * len(ORIGINS), IDX),
        (17, "Freight and insurance (% of FOB)", FREIGHT, PCT),
        (18, "Merchandise processing fee applies (1 = yes)", MPF_APPLIES, "0"),
        (19, "Harbor maintenance fee applies (1 = yes)", HMF_APPLIES, "0"),
    ]
    for r, label, values, fmt in rows:
        put(ws, f"C{r}", label, border=True)
        for col, v in zip(O_COLS, values):
            put(ws, f"{col}{r}", v, F_INPUT, fmt, FILL_INPUT, border=True)
    ws["D16"].comment = Comment("China is the reference price. Enter supplier quotes as a ratio "
                                "to the China price for the same goods, e.g. 1.06 = 6% dearer.", "Likhit Vardhan Chiliveri")
    ws["I18"].comment = Comment("USMCA-originating goods are exempt from the MPF. Set to 1 if "
                                "your Mexican goods do not qualify.", "Likhit Vardhan Chiliveri")

    put(ws, "B21", "3. Fee rates", F_HEAD)
    put(ws, "C22", "Merchandise processing fee (% of value)", border=True)
    put(ws, "D22", MPF_RATE, F_INPUT, "0.0000%", border=True)
    put(ws, "C23", "Harbor maintenance fee (% of value)", border=True)
    put(ws, "D23", HMF_RATE, F_INPUT, "0.000%", border=True)
    put(ws, "C24", "Fee rate applied, by origin", F_BOLD, border=True)
    for col in O_COLS:
        put(ws, f"{col}24", f"=$D$22*{col}18+$D$23*{col}19", fmt=PCT2, border=True)
    ws["D22"].comment = Comment("Source: 19 CFR 24.23 (MPF ad valorem rate 0.3464%).", "Likhit Vardhan Chiliveri")
    ws["D23"].comment = Comment("Source: 19 CFR 24.24 (HMF 0.125% of value, ocean cargo).", "Likhit Vardhan Chiliveri")

    # 4. overrides
    put(ws, "B26", "4. Duty rate overrides (leave blank to use the observed rate)", F_HEAD)
    header_row(ws, 27, ["HS6", "Product line", *ORIGINS])
    for i, (hs6, label, _) in enumerate(LINES):
        r = 28 + i
        put(ws, f"B{r}", hs6, border=True)
        put(ws, f"C{r}", label, border=True)
        for col in O_COLS:
            put(ws, f"{col}{r}", None, F_INPUT, PCT, FILL_INPUT, border=True)

    # 5. rate actually used
    put(ws, "B35", "5. Duty rate used in the model", F_HEAD)
    header_row(ws, 36, ["HS6", "Product line", *ORIGINS])
    for i, (hs6, label, _) in enumerate(LINES):
        r = 37 + i
        put(ws, f"B{r}", hs6, border=True)
        put(ws, f"C{r}", label, border=True)
        for col in O_COLS:
            formula = f"=IF({col}{28 + i}=\"\",'Duty rates'!{col}{6 + i},{col}{28 + i})"
            put(ws, f"{col}{r}", formula, F_LINK, PCT, border=True)

    # 6. the scheduled Section 232 increase
    put(ws, "B44", "6. Section 232 increase scheduled for Jan 1, 2027", F_HEAD)
    header_row(ws, 45, ["HS6", "Product line", "Share of line covered", "Rate now",
                        "Rate from Jan 1", "Added duty rate on the line"])
    for i, (hs6, label, _) in enumerate(LINES):
        r = 46 + i
        share, now, later = step.get(hs6, (0, 0, 0))
        put(ws, f"B{r}", hs6, border=True)
        put(ws, f"C{r}", label, border=True)
        put(ws, f"D{r}", share, F_INPUT, PCT, border=True)
        put(ws, f"E{r}", now, F_INPUT, PCT, border=True)
        put(ws, f"F{r}", later, F_INPUT, PCT, FILL_INPUT, border=True)
        put(ws, f"G{r}", f"=D{r}*(F{r}-E{r})", fmt=PCT2, border=True)
    ws.row_dimensions[45].height = 42
    ws["D45"].comment = Comment(
        "Estimated from the duty actually paid since March 2026 (sql/08_section232_step.sql). "
        "Coverage is set at the 10-digit level, so an HS6 line can be partly covered.",
        "Likhit Vardhan Chiliveri")
    ws["F45"].comment = Comment(
        "Proclamation of Dec 31, 2025: 30% on upholstered wooden furniture and 50% on kitchen "
        "cabinets and vanities from Jan 1, 2027. Set equal to 'Rate now' to switch the increase off.",
        "Likhit Vardhan Chiliveri")
    put(ws, "C52", "Assumes all six origins pay the full Section 232 rate (none has a negotiated cap).", F_NOTE)
    ws.freeze_panes = "D4"


SCENARIOS = [
    ("Today's sourcing", None),
    ("Move China volume to Vietnam", {"Vietnam": 1.0}),
    ("Spread China volume: Vietnam / Cambodia / Indonesia", {"Vietnam": 0.4, "Cambodia": 0.3, "Indonesia": 0.3}),
    ("Nearshore China volume to Mexico", {"Mexico": 1.0}),
]
SCEN_TOP = [4 + 11 * s for s in range(len(SCENARIOS))]   # first row of each block


def sheet_scenarios(wb):
    ws = wb.create_sheet("Scenarios", 2)
    widths(ws, {"A": 2, "B": 9, "C": 34, **{c: 12 for c in O_COLS}, "J": 10, "K": 24})
    put(ws, "B1", "Sourcing scenarios", F_TITLE)
    put(ws, "B2", "Share of each product line bought from each origin. Scenarios 2-4 move today's "
                  "China share elsewhere - type over them to build your own.", F_NOTE)

    china = O_COLS[ORIGINS.index("China")]
    for s, (name, moves) in enumerate(SCENARIOS):
        top = SCEN_TOP[s]
        put(ws, f"B{top}", f"Scenario {s + 1}", F_HEAD)
        put(ws, f"C{top}", name, F_INPUT if s == 0 else F_BOLD, fill=FILL_INPUT if s == 0 else None)
        header_row(ws, top + 1, ["HS6", "Product line", *ORIGINS, "Total", "Check"])
        for i, (hs6, label, _) in enumerate(LINES):
            r = top + 2 + i
            base_r = SCEN_TOP[0] + 2 + i
            put(ws, f"B{r}", hs6, border=True)
            put(ws, f"C{r}", label, border=True)
            for j, (col, origin) in enumerate(zip(O_COLS, ORIGINS)):
                if s == 0:
                    put(ws, f"{col}{r}", CURRENT_MIX[hs6][j], F_INPUT, PCT, FILL_INPUT, border=True)
                elif origin == "China":
                    put(ws, f"{col}{r}", 0, F_INPUT, PCT, border=True)
                else:
                    share = moves.get(origin, 0)
                    f = f"={col}{base_r}" + (f"+{share}*${china}{base_r}" if share else "")
                    put(ws, f"{col}{r}", f, fmt=PCT, border=True)
            put(ws, f"J{r}", f"=SUM({FIRST_O}{r}:{LAST_O}{r})", F_BOLD, PCT, FILL_TOTAL, border=True)
            put(ws, f"K{r}", f'=IF(ABS(J{r}-1)>0.0001,"Mix must add to 100%","OK")', F_WARN, border=True)
    ws.freeze_panes = "D4"


RES_TOP = [14 + 10 * s for s in range(len(SCENARIOS))]


def sheet_results(wb):
    ws = wb.create_sheet("Results", 3)
    widths(ws, {"A": 2, "B": 9, "C": 46, "D": 15, "E": 15, "F": 15, "G": 13, "H": 16, "I": 13})
    put(ws, "B1", "Landed cost by scenario", F_TITLE)
    put(ws, "B2", "Landed cost = factory price + freight + duty + customs fees. Annual, US$.", F_NOTE)

    # summary
    put(ws, "B4", "Summary", F_HEAD)
    header_row(ws, 5, ["#", "Scenario", "Landed cost ($)", "vs today ($)", "vs today (%)",
                       "Duty paid ($)", "Effective duty rate", "FOB cost ($)"])
    for s in range(len(SCENARIOS)):
        r = 6 + s
        tot = RES_TOP[s] + 8
        put(ws, f"B{r}", s + 1, border=True)
        put(ws, f"C{r}", f"=Scenarios!C{SCEN_TOP[s]}", F_LINK, border=True)
        put(ws, f"D{r}", f"=H{tot}", fmt=USD, border=True)
        put(ws, f"E{r}", f"=D{r}-$D$6", fmt=USD, border=True)
        put(ws, f"F{r}", f"=IF($D$6=0,0,D{r}/$D$6-1)", fmt=PCT, border=True)
        put(ws, f"G{r}", f"=F{tot}", fmt=USD, border=True)
        put(ws, f"H{r}", f"=IF(D{tot}=0,0,F{tot}/D{tot})", fmt=PCT, border=True)
        put(ws, f"I{r}", f"=D{tot}", fmt=USD, border=True)
    put(ws, "C11", "Negative 'vs today' = the scenario is cheaper than today's sourcing.", F_NOTE)

    for s, (name, _) in enumerate(SCENARIOS):
        top = RES_TOP[s]
        put(ws, f"B{top}", f"Scenario {s + 1}", F_HEAD)
        put(ws, f"C{top}", f"=Scenarios!C{SCEN_TOP[s]}", Font(name=FONT, size=11, bold=True, color="008000"))
        header_row(ws, top + 1, ["HS6", "Product line", "FOB cost ($)", "Freight ($)", "Duty ($)",
                                 "Fees ($)", "Landed cost ($)", "Duty rate"])
        for i, (hs6, label, _) in enumerate(LINES):
            r = top + 2 + i
            mix = f"Scenarios!$D${SCEN_TOP[s] + 2 + i}:$I${SCEN_TOP[s] + 2 + i}"
            vol = f"Inputs!$D${6 + i}"
            price = "Inputs!$D$16:$I$16"
            put(ws, f"B{r}", hs6, border=True)
            put(ws, f"C{r}", label, border=True)
            put(ws, f"D{r}", f"={vol}*SUMPRODUCT({mix},{price})", fmt=USD, border=True)
            put(ws, f"E{r}", f"={vol}*SUMPRODUCT({mix},{price},Inputs!$D$17:$I$17)", fmt=USD, border=True)
            put(ws, f"F{r}", f"={vol}*SUMPRODUCT({mix},{price},Inputs!$D${37 + i}:$I${37 + i})",
                fmt=USD, border=True)
            put(ws, f"G{r}", f"={vol}*SUMPRODUCT({mix},{price},Inputs!$D$24:$I$24)", fmt=USD, border=True)
            put(ws, f"H{r}", f"=SUM(D{r}:G{r})", F_BOLD, USD, border=True)
            put(ws, f"I{r}", f"=IF(D{r}=0,0,F{r}/D{r})", fmt=PCT, border=True)
        t = top + 8
        put(ws, f"C{t}", "Total", F_BOLD, fill=FILL_TOTAL, border=True)
        for col in "DEFGH":
            put(ws, f"{col}{t}", f"=SUM({col}{top + 2}:{col}{top + 7})", F_BOLD, USD, FILL_TOTAL, border=True)
        put(ws, f"I{t}", f"=IF(D{t}=0,0,F{t}/D{t})", F_BOLD, PCT, FILL_TOTAL, border=True)
    ws.freeze_panes = "D4"


def sheet_breakeven(wb):
    ws = wb.create_sheet("Break-even", 4)
    alts = ORIGINS[1:]
    widths(ws, {"A": 2, "B": 9, "C": 34, **{get_column_letter(4 + i): 13 for i in range(len(alts))}})
    put(ws, "B1", "How much more can a new factory charge?", F_TITLE)
    put(ws, "B2", "The highest price premium over China at which each origin is still cheaper "
                  "landed (duty, freight and fees included). Negative = more expensive than China "
                  "even at the same factory price.", F_NOTE)
    header_row(ws, 4, ["HS6", "Product line", *alts])
    cn = "$D"   # China is the first origin column on Inputs
    for i, (hs6, label, _) in enumerate(LINES):
        r = 5 + i
        ir = 37 + i   # duty-rate-used row on Inputs
        put(ws, f"B{r}", hs6, border=True)
        put(ws, f"C{r}", label, border=True)
        china_cost = f"(1+Inputs!{cn}$17+Inputs!{cn}${ir}+Inputs!{cn}$24)"
        for j, origin in enumerate(alts):
            src = O_COLS[j + 1]     # same origin's column on Inputs
            dst = get_column_letter(4 + j)
            alt_cost = f"(1+Inputs!{src}$17+Inputs!{src}${ir}+Inputs!{src}$24)"
            put(ws, f"{dst}{r}", f"={china_cost}/{alt_cost}-1", fmt=PCT, border=True)
    put(ws, "C12", "Example: 20% in the Vietnam column means a Vietnamese factory can quote up "
                   "to 20% above the China price for the same goods and still come out cheaper "
                   "once the goods reach the US.", F_NOTE)
    ws["C12"].alignment = Alignment(wrap_text=True, vertical="top")
    ws.merge_cells("C12:H14")


def sheet_budget(wb, weights):
    """2027 duty and landed cost by month under three cases."""
    ws = wb.create_sheet("Budget 2027")
    widths(ws, {"A": 2, "B": 14, "C": 16, "D": 16, "E": 16, "F": 16, "G": 16, "H": 16, "I": 16, "J": 16})
    put(ws, "B1", "2027 duty budget", F_TITLE)
    put(ws, "B2", "Monthly duty and landed cost for the year ahead. Case A: no increase. Case B: the "
                  "Section 232 increase takes effect Jan 1. Case C: it takes effect and the China "
                  "volume moves to Vietnam part way through the year.", F_NOTE)

    put(ws, "B4", "Chance the increase takes effect", border=True)
    ws.merge_cells("B4:D4")
    put(ws, "E4", P_INCREASE, F_INPUT, "0%", FILL_INPUT, border=True)
    put(ws, "B5", "Month the China volume moves in case C (1-12)", border=True)
    ws.merge_cells("B5:D5")
    put(ws, "E5", MOVE_MONTH, F_INPUT, "0", FILL_INPUT, border=True)
    ws["E4"].comment = Comment("A judgment call. The same increase was scheduled for Jan 1, 2026 and "
                               "was delayed the day before.", "Likhit Vardhan Chiliveri")

    # annual building blocks, scenario 1 (today) and 2 (China -> Vietnam)
    put(ws, "B7", "Annual figures the months are built from", F_HEAD)
    header_row(ws, 8, ["", "", "FOB cost ($)", "Duty at today's rates ($)",
                       "Added duty from the increase ($)", "Other landed cost ($)"])
    for k, s in enumerate((0, 1)):
        r = 9 + k
        tot = RES_TOP[s] + 8
        put(ws, f"B{r}", f"=Scenarios!C{SCEN_TOP[s]}", F_LINK, border=True)
        ws.merge_cells(f"B{r}:C{r}")
        put(ws, f"D{r}", f"=Results!D{tot}", F_LINK, USD, border=True)
        put(ws, f"E{r}", f"=Results!F{tot}", F_LINK, USD, border=True)
        terms = "+".join(
            f"Inputs!$D${6 + i}*Inputs!$G${46 + i}*SUMPRODUCT(Scenarios!$D${SCEN_TOP[s] + 2 + i}:"
            f"$I${SCEN_TOP[s] + 2 + i},Inputs!$D$16:$I$16)"
            for i in range(len(LINES)))
        put(ws, f"F{r}", f"={terms}", fmt=USD, border=True)
        put(ws, f"G{r}", f"=Results!E{tot}+Results!G{tot}", F_LINK, USD, border=True)
    ws.row_dimensions[8].height = 42

    put(ws, "B12", "Month by month", F_HEAD)
    header_row(ws, 13, ["Month", "Share of year", "FOB purchases ($)",
                        "A: duty, no increase ($)", "B: duty, increase ($)",
                        "C: duty, increase + move ($)", "A: landed cost ($)",
                        "B: landed cost ($)", "C: landed cost ($)"])
    ws.row_dimensions[13].height = 42
    first, last = 14, 25
    for m in range(12):
        r = first + m
        moved = f"{m + 1}>=$E$5"
        put(ws, f"B{r}", f"=DATE(2027,{m + 1},1)", fmt=MON, border=True)
        put(ws, f"C{r}", weights[m], F_INPUT, PCT, border=True)
        put(ws, f"D{r}", f"=C{r}*$D$9", fmt=USD, border=True)
        put(ws, f"E{r}", f"=C{r}*$E$9", fmt=USD, border=True)
        put(ws, f"F{r}", f"=C{r}*($E$9+$F$9)", fmt=USD, border=True)
        put(ws, f"G{r}", f"=C{r}*IF({moved},$E$10+$F$10,$E$9+$F$9)", fmt=USD, border=True)
        put(ws, f"H{r}", f"=C{r}*($D$9+$G$9)+E{r}", fmt=USD, border=True)
        put(ws, f"I{r}", f"=C{r}*($D$9+$G$9)+F{r}", fmt=USD, border=True)
        put(ws, f"J{r}", f"=C{r}*IF({moved},$D$10+$G$10,$D$9+$G$9)+G{r}", fmt=USD, border=True)
    put(ws, "B26", "2027", F_BOLD, fill=FILL_TOTAL, border=True)
    put(ws, "C26", f"=SUM(C{first}:C{last})", F_BOLD, PCT, FILL_TOTAL, border=True)
    for col in "DEFGHIJ":
        put(ws, f"{col}26", f"=SUM({col}{first}:{col}{last})", F_BOLD, USD, FILL_TOTAL, border=True)
    ws["C13"].comment = Comment("Share of a year's US furniture imports landing in each month, "
                                "2023-24 average (Census).", "Likhit Vardhan Chiliveri")

    put(ws, "B28", "What to budget", F_HEAD)
    rows = [
        ("Duty if nothing changes (case A)", "=E26", USD),
        ("Duty if the increase takes effect (case B)", "=F26", USD),
        ("Cost of the increase (B - A)", "=F26-E26", USD),
        ("Probability-weighted duty budget", "=E4*F26+(1-E4)*E26", USD),
        ("Duty in case C (increase + move)", "=G26", USD),
        ("Landed cost saved by moving, in a year with the increase (B - C)", "=I26-J26", USD),
        ("Increase as a share of today's landed cost", "=IF(H26=0,0,(F26-E26)/H26)", PCT2),
    ]
    for k, (label, formula, fmt) in enumerate(rows):
        r = 29 + k
        put(ws, f"B{r}", label, border=True)
        ws.merge_cells(f"B{r}:F{r}")
        put(ws, f"G{r}", formula, F_BOLD if k == 3 else F_BASE, fmt, border=True)
    put(ws, "B37", "Volumes are held flat. A 25-point jump on cabinets would cut demand, so case B is "
                   "an upper bound on the duty and a lower bound on the hit to the business.", F_NOTE)
    ws.freeze_panes = "B14"


def sheet_pricing(wb):
    """What the tariffs do to gross margin, and the price increase that offsets them."""
    ws = wb.create_sheet("Pricing")
    widths(ws, {"A": 2, "B": 9, "C": 34, "D": 16, "E": 16, "F": 16, "G": 14, "H": 14, "I": 14, "J": 14})
    put(ws, "B1", "Margin and pricing", F_TITLE)
    put(ws, "B2", "Landed cost at 2024 duty rates, at today's rates and after the Jan 1 increase, all at "
                  "today's sourcing mix, and the price increase needed to keep gross margin where it was.", F_NOTE)
    put(ws, "B4", "Gross margin before the tariffs", border=True)
    ws.merge_cells("B4:C4")
    put(ws, "D4", GROSS_MARGIN, F_INPUT, "0%", FILL_INPUT, border=True)

    header_row(ws, 6, ["HS6", "Product line", "Landed cost at 2024 rates ($)",
                       "Landed cost today ($)", "Landed cost after Jan 1 ($)",
                       "Price rise to hold margin %, today", "Price rise to hold margin %, after Jan 1",
                       "Margin today if prices never moved", "Margin after Jan 1 if prices never moved"])
    ws.row_dimensions[6].height = 56
    top = SCEN_TOP[0]
    for i, (hs6, label, _) in enumerate(LINES):
        r = 7 + i
        mix = f"Scenarios!$D${top + 2 + i}:$I${top + 2 + i}"
        cost24 = (f"Inputs!$D$16:$I$16*(1+Inputs!$D$17:$I$17+'Duty rates'!$D${15 + i}:$I${15 + i}"
                  f"+Inputs!$D$24:$I$24)")
        put(ws, f"B{r}", hs6, border=True)
        put(ws, f"C{r}", label, border=True)
        put(ws, f"D{r}", f"=Inputs!$D${6 + i}*SUMPRODUCT({mix},{cost24})", fmt=USD, border=True)
        put(ws, f"E{r}", f"=Results!H{RES_TOP[0] + 2 + i}", F_LINK, USD, border=True)
        put(ws, f"F{r}", f"=E{r}+Inputs!$D${6 + i}*Inputs!$G${46 + i}*SUMPRODUCT({mix},Inputs!$D$16:$I$16)",
            fmt=USD, border=True)
    t = 7 + len(LINES)
    put(ws, f"C{t}", "Total", F_BOLD, fill=FILL_TOTAL, border=True)
    for col in "DEF":
        put(ws, f"{col}{t}", f"=SUM({col}7:{col}{t - 1})", F_BOLD, USD, FILL_TOTAL, border=True)
    for r in range(7, t + 1):
        font = F_BOLD if r == t else F_BASE
        fill = FILL_TOTAL if r == t else None
        put(ws, f"G{r}", f"=IF(D{r}=0,0,E{r}/D{r}-1)", font, PCT, fill, border=True)
        put(ws, f"H{r}", f"=IF(D{r}=0,0,F{r}/D{r}-1)", font, PCT, fill, border=True)
        put(ws, f"I{r}", f"=IF(D{r}=0,0,1-E{r}*(1-$D$4)/D{r})", font, PCT, fill, border=True)
        put(ws, f"J{r}", f"=IF(D{r}=0,0,1-F{r}*(1-$D$4)/D{r})", font, PCT, fill, border=True)
    put(ws, f"C{t + 1}", "Revenue is set so each line earned the margin above at 2024 landed cost. "
                         "Holding the margin percentage means prices rise by the same share as landed cost.", F_NOTE)
    ws[f"C{t + 1}"].alignment = Alignment(wrap_text=True, vertical="top")
    ws.merge_cells(f"C{t + 1}:J{t + 2}")

    # sensitivity: is the Vietnam move still worth it?
    g = t + 5
    put(ws, f"B{g - 1}", "Annual saving from moving the China volume to Vietnam ($)", F_HEAD)
    put(ws, f"B{g}", "Rows: change in China's duty rate (points). Columns: Vietnam factory price "
                     "above China. Negative = the move costs money.", F_NOTE)
    premiums = [0, 0.05, 0.10, 0.15, 0.20, 0.25]
    shocks = [-0.10, -0.05, 0, 0.05, 0.10]
    put(ws, f"C{g + 1}", "China duty change \\ Vietnam premium", F_BOLD, fill=FILL_HEAD, border=True)
    for j, prem in enumerate(premiums):
        put(ws, f"{get_column_letter(4 + j)}{g + 1}", prem, F_INPUT, "0%", FILL_HEAD, border=True)
    vol = "Inputs!$D$6:$D$11"
    china_mix = f"Scenarios!$D${top + 2}:$D${top + 7}"
    for k, shock in enumerate(shocks):
        r = g + 2 + k
        put(ws, f"C{r}", shock, F_INPUT, '+0%;-0%;0%', FILL_HEAD, border=True)
        for j in range(len(premiums)):
            col = get_column_letter(4 + j)
            china = f"Inputs!$D$16*(1+Inputs!$D$17+Inputs!$D$37:$D$42+$C{r}+Inputs!$D$24)"
            viet = f"Inputs!$E$16*(1+{col}${g + 1})*(1+Inputs!$E$17+Inputs!$E$37:$E$42+Inputs!$E$24)"
            put(ws, f"{col}{r}", f"=SUMPRODUCT({vol},{china_mix},{china}-{viet})", fmt=USD, border=True)
    put(ws, f"C{g + 8}", "The 0% / 0-point cell equals the Vietnam scenario on 'Results'.", F_NOTE)
    ws.freeze_panes = "D7"


def sheet_refund(wb, months):
    """IEEPA duty the importer could claim back, with interest."""
    ws = wb.create_sheet("Refund")
    widths(ws, {"A": 2, "B": 12, "C": 18, "D": 18, "E": 14, "F": 16, "G": 18})
    put(ws, "B1", "IEEPA refund estimate", F_TITLE)
    put(ws, "B2", "Duty paid under IEEPA from Feb 2025 to Feb 2026 is being refunded by CBP with "
                  "interest. This sizes the claim for the modeled importer.", F_NOTE)
    put(ws, "B4", "Interest rate on refunds", border=True)
    ws.merge_cells("B4:C4")
    put(ws, "D4", REFUND_RATE, F_INPUT, "0.0%", border=True)
    put(ws, "B5", "Date the refund is expected", border=True)
    ws.merge_cells("B5:C5")
    put(ws, "D5", "=DATE(2027,3,31)", F_INPUT, "d mmm yyyy", FILL_INPUT, border=True)
    put(ws, "B6", "Share entered as importer of record", border=True)
    ws.merge_cells("B6:C6")
    put(ws, "D6", 1.0, F_INPUT, "0%", FILL_INPUT, border=True)
    ws["D4"].comment = Comment("IRS overpayment rate for corporations, compounded daily "
                               "(19 U.S.C. 1505(c), 19 CFR 24.36). 6% through 2026.", "Likhit Vardhan Chiliveri")
    ws["D6"].comment = Comment("Refunds go to the importer of record. Goods bought duty-paid from a "
                               "wholesaler are refunded to the wholesaler.", "Likhit Vardhan Chiliveri")

    header_row(ws, 8, ["Month", "FOB purchases ($)", "IEEPA duty paid ($)", "Days to refund",
                       "Interest ($)", "Refund with interest ($)"])
    top = SCEN_TOP[0]
    n = len(LINES)
    for k, month in enumerate(months):
        r = 9 + k
        base = 5 + k * n          # first row of this month on 'IEEPA rates'
        terms = "+".join(
            f"Inputs!$D${6 + i}/12*SUMPRODUCT(Scenarios!$D${top + 2 + i}:$I${top + 2 + i},"
            f"Inputs!$D$16:$I$16,'IEEPA rates'!$E${base + i}:$J${base + i})"
            for i in range(n))
        put(ws, f"B{r}", f"=DATE({month.year},{month.month},15)", fmt=MON, border=True)
        put(ws, f"C{r}", f"=Results!$D${RES_TOP[0] + 8}/12", fmt=USD, border=True)
        put(ws, f"D{r}", f"=$D$6*({terms})", fmt=USD, border=True)
        put(ws, f"E{r}", f"=MAX(0,$D$5-B{r})", fmt="0", border=True)
        put(ws, f"F{r}", f"=D{r}*((1+$D$4/365)^E{r}-1)", fmt=USD, border=True)
        put(ws, f"G{r}", f"=D{r}+F{r}", fmt=USD, border=True)
    t = 9 + len(months)
    put(ws, f"B{t}", "Total", F_BOLD, fill=FILL_TOTAL, border=True)
    for col in "CDFG":
        put(ws, f"{col}{t}", f"=SUM({col}9:{col}{t - 1})", F_BOLD, USD, FILL_TOTAL, border=True)
    put(ws, f"E{t}", None, fill=FILL_TOTAL, border=True)
    put(ws, f"B{t + 2}", "Refund as a share of one year's duty at today's rates", border=True)
    ws.merge_cells(f"B{t + 2}:E{t + 2}")
    put(ws, f"G{t + 2}", f"=IF(Results!$F${RES_TOP[0] + 8}=0,0,G{t}/Results!$F${RES_TOP[0] + 8})", fmt=PCT, border=True)
    notes = [
        "Purchases are spread evenly over the months and use today's sourcing mix. A company that "
        "bought more from China in 2025 paid more IEEPA duty than this.",
        "IEEPA rates are backed out of Census duty (sql/09_ieepa_refund_estimate.sql), not read "
        "from entry summaries. Treat the result as a size estimate; the claim itself is filed "
        "entry by entry through CBP's CAPE system.",
        "Section 232 and the older China Section 301 duties are not refundable.",
    ]
    for k, text in enumerate(notes):
        put(ws, f"B{t + 4 + k}", text, F_NOTE)


def sheet_ieepa_rates(wb, months, rate):
    ws = wb.create_sheet("IEEPA rates")
    widths(ws, {"A": 2, "B": 11, "C": 9, "D": 32, **{get_column_letter(5 + j): 12 for j in range(len(ORIGINS))}})
    put(ws, "B1", "Estimated IEEPA duty rate by month", F_TITLE)
    put(ws, "B2", "IEEPA duty as a share of customs value, from sql/09_ieepa_refund_estimate.sql. "
                  f"Cells with under ${MIN_MONTH_VALUE / 1e6:.1f}M of trade in the month use the "
                  "origin's rate across all lines.", F_NOTE)
    header_row(ws, 4, ["Month", "HS6", "Product line", *ORIGINS])
    r = 5
    for month in months:
        for hs6, label, _ in LINES:
            put(ws, f"B{r}", month, fmt=MON, border=True)
            put(ws, f"C{r}", hs6, border=True)
            put(ws, f"D{r}", label, border=True)
            for j, origin in enumerate(ORIGINS):
                put(ws, f"{get_column_letter(5 + j)}{r}", rate(month, hs6, origin), F_INPUT, PCT, border=True)
            r += 1
    ws.freeze_panes = "E5"


def main():
    current, base, start, latest = observed_rates()
    wb = Workbook()
    sheet_readme(wb, start, latest)
    months, ieepa_rate = ieepa_rates()
    sheet_inputs(wb, step_inputs())
    sheet_scenarios(wb)
    sheet_results(wb)
    sheet_breakeven(wb)
    sheet_budget(wb, seasonality())
    sheet_pricing(wb)
    sheet_refund(wb, months)
    sheet_rates(wb, current, base, start, latest)
    sheet_ieepa_rates(wb, months, ieepa_rate)
    wb.calculation = CalcProperties(fullCalcOnLoad=True)
    wb.properties.creator = "Likhit Vardhan Chiliveri"
    wb.properties.title = "Furniture landed-cost scenario model"

    # print each sheet landscape, one page wide
    for ws in wb.worksheets:
        ws.page_setup.orientation = "landscape"
        ws.page_setup.fitToWidth = 1
        ws.page_setup.fitToHeight = 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.sheet_view.showGridLines = False

    OUT_FILE.parent.mkdir(exist_ok=True)
    wb.save(OUT_FILE)
    print(f"wrote {OUT_FILE.relative_to(ROOT)}  (rates from {start:%b %Y} to {latest:%b %Y})")


if __name__ == "__main__":
    main()
