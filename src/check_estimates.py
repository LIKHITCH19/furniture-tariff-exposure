"""Checks on the two estimated outputs (Section 232 step, IEEPA refund).
Exits with an error if one fails."""

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output"

failed = []


def report(name, ok, detail):
    print(f"[{'PASS' if ok else 'FAIL'}] {name}\n        {detail}")
    if not ok:
        failed.append(name)


def main():
    step = pd.read_csv(OUT / "08_section232_step.csv", dtype={"hs6": str})
    est = pd.read_csv(OUT / "09_ieepa_refund_estimate.csv", dtype={"hs6": str}, parse_dates=["month"])
    imports = pd.read_csv(ROOT / "data" / "processed" / "furniture_imports.csv",
                          dtype={"hs6": str}, parse_dates=["month"])

    share = step["covered_share"]
    report("covered share is between 0 and 1", share.between(0, 1).all(),
           ", ".join(f"{h}: {v:.1%}" for h, v in zip(step["hs6"], share)))

    # a fully covered line should be paying close to 25% from uncapped suppliers
    full = step.loc[share.idxmax()]
    report("the most covered line is close to fully covered", full["covered_share"] > 0.9,
           f"{full['hs6']} at {full['covered_share']:.1%}")

    months = est["month"].nunique()
    report("refund window is Feb 2025 to Feb 2026", months == 13
           and est["month"].min() == pd.Timestamp("2025-02-01")
           and est["month"].max() == pd.Timestamp("2026-02-01"), f"{months} months")

    window = imports[imports["month"].between("2025-02-01", "2026-02-01")]
    gap = abs(est["duty_usd"].sum() - window["calculated_duty_usd"].sum())
    report("duty in the estimate matches the cleaned data", gap < 1, f"difference ${gap:,.2f}")

    parts = est[["base_duty_usd", "s232_duty_usd", "ieepa_duty_usd"]]
    over = (parts.sum(axis=1) - est["duty_usd"]).max()
    report("the three parts never add to more than the duty paid",
           (parts.min().min() >= 0) and over < 1, f"largest overshoot ${over:,.2f}")

    left = est["duty_usd"].sum() - parts.sum().sum()
    report("unexplained duty is small", 0 <= left < 0.02 * est["duty_usd"].sum(),
           f"${left / 1e6:,.1f}M of ${est['duty_usd'].sum() / 1e6:,.0f}M (Section 122 at the end of Feb 2026)")

    before = est[est["month"] < "2025-10-01"]["s232_duty_usd"].sum()
    report("no Section 232 duty before Oct 2025", before == 0, f"${before:,.0f}")

    print()
    if failed:
        sys.exit(f"{len(failed)} check(s) failed: {', '.join(failed)}")
    print("all checks passed")


if __name__ == "__main__":
    main()
