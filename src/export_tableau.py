"""One long CSV for the Tableau dashboard (tableau/dashboard_data.csv).

Every Tableau sheet reads the same file and filters on `chart`, so there is
one data source to refresh. The budget rows repeat the arithmetic of the
'Budget 2027' sheet in the Excel model, using the same inputs.
"""

from pathlib import Path

import pandas as pd

import build_model as bm

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output"
DEST = ROOT / "tableau" / "dashboard_data.csv"

COLS = ["chart", "month", "category", "series", "value", "note"]


def rows(chart, df, month=None, category=None, series=None, value="value", note=None):
    out = pd.DataFrame({
        "chart": chart,
        "month": df[month].dt.strftime("%Y-%m-%d") if month else "",
        "category": df[category] if category else "",
        "series": df[series] if series else "",
        "value": df[value],
        "note": df[note] if note else "",
    })
    return out[COLS]


def duty_rate():
    df = pd.read_csv(OUT / "01_monthly_duty_burden.csv", parse_dates=["month"])
    df = df[df["segment"] == "All furniture"]
    return rows("Effective duty rate", df, month="month", series="phase", value="effective_rate")


def duty_by_program():
    df = pd.read_csv(OUT / "09_ieepa_refund_estimate.csv", parse_dates=["month"])
    names = {"base_duty_usd": "Duty at 2024 rates", "s232_duty_usd": "Section 232",
             "ieepa_duty_usd": "IEEPA (refundable)"}
    m = df.groupby("month")[list(names)].sum().rename(columns=names).stack().reset_index()
    m.columns = ["month", "series", "value"]
    by_month = rows("Duty by program", m, month="month", series="series")

    s = df.groupby("supplier", as_index=False)["ieepa_duty_usd"].sum()
    by_supplier = rows("IEEPA duty by supplier", s, category="supplier", value="ieepa_duty_usd")
    return pd.concat([by_month, by_supplier])


def section232():
    df = pd.read_csv(OUT / "08_section232_step.csv", dtype={"hs6": str})
    df["note"] = df.apply(lambda r: f"+{r.step_pts:.0f} pts on {r.covered_share:.0%} of the line", axis=1)
    return rows("Section 232 increase", df, category="covered_goods", value="added_duty_usd", note="note")


def rate_matrix():
    df = pd.read_csv(OUT / "06_rate_matrix.csv", dtype={"hs6": str})
    df = df[df["country"].isin(bm.ORIGINS)]
    return rows("Duty rate by origin and line", df, category="hs_label", series="country",
                value="effective_rate")


def budget():
    """Monthly 2027 duty for the modeled importer under the three cases."""
    current, _, _, _ = bm.observed_rates()
    step = bm.step_inputs()
    share = bm.seasonality()

    def annual_duty(mix_of):
        total = 0
        for hs6, _, purchases in bm.LINES:
            for origin, weight in zip(bm.ORIGINS, mix_of(hs6)):
                total += purchases * weight * bm.pick(current, origin, hs6)[0]
        return total

    def moved(hs6):
        # China's share goes to Vietnam
        mix = list(bm.CURRENT_MIX[hs6])
        mix[bm.ORIGINS.index("Vietnam")] += mix[0]
        mix[0] = 0
        return mix

    today = annual_duty(lambda h: bm.CURRENT_MIX[h])
    vietnam = annual_duty(moved)
    added = sum(p * step[h][0] * (step[h][2] - step[h][1]) for h, _, p in bm.LINES if h in step)

    out = []
    for m in range(1, 13):
        month = pd.Timestamp(2027, m, 1)
        base = vietnam if m >= bm.MOVE_MONTH else today
        out += [(month, "A. No increase", share[m - 1] * today),
                (month, "B. Increase on Jan 1", share[m - 1] * (today + added)),
                (month, "C. Increase, move to Vietnam in April", share[m - 1] * (base + added))]
    df = pd.DataFrame(out, columns=["month", "series", "value"])
    return rows("2027 duty budget", df, month="month", series="series")


def main():
    data = pd.concat([duty_rate(), duty_by_program(), section232(), rate_matrix(), budget()],
                     ignore_index=True)
    DEST.parent.mkdir(exist_ok=True)
    data.to_csv(DEST, index=False)
    print(f"wrote {DEST.relative_to(ROOT)}  ({len(data)} rows)")
    print(data.groupby("chart")["value"].agg(["count", "sum"]).to_string())


if __name__ == "__main__":
    main()
