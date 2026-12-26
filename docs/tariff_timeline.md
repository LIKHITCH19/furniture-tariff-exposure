# Tariff timeline (furniture, 2025-2027)

The rules changed so often that the trade data doesn't make sense without a
calendar next to it. This is the one I used. Dates are when the change hit
goods entering the US, which is what the Census data records.

`data/reference/policy_phases.csv` turns this into five phases for the
analysis. Phases are set at the month level, so a change that landed mid-month
(Oct 14, Feb 24, Jul 24) splits that month; I put each one in the phase that
covers most of it.

## Before 2025

- Furniture from most countries entered at low MFN rates, often 0%.
- Most Chinese furniture already carried the 2018-19 Section 301 tariffs, which is why
  China's baseline effective rate in the data is about 20% while everyone else
  is near zero.

## 2025

| Date | Change |
|---|---|
| Feb 4 | 10% IEEPA "fentanyl" tariff on China |
| Mar 4 | China fentanyl tariff raised to 20% |
| Apr 5 | 10% reciprocal baseline tariff on most countries |
| Apr 9 | China reciprocal rate raised in steps, reaching 125% |
| May 14 | China reciprocal rate cut back to 10% for 90 days |
| Aug 7 | Country-specific reciprocal rates start: Vietnam 20%; Malaysia, Indonesia, Thailand and Cambodia 19% |
| Oct 14 | Section 232: 25% on certain upholstered wooden furniture and on kitchen cabinets and vanities |
| Nov 10 | China fentanyl tariff cut from 20% to 10% |

## 2026

| Date | Change |
|---|---|
| Jan 1 | Scheduled Section 232 increase pushed back to Jan 1, 2027 (proclamation of Dec 31, 2025) |
| Feb 20 | Supreme Court rules IEEPA does not authorize these tariffs |
| Feb 24 | CBP stops collecting IEEPA tariffs; a flat 10% Section 122 tariff starts the same day |
| Apr 20 | CBP starts refunding IEEPA duties, with interest, through its CAPE system |
| Jul 24 | Section 122 expires (150-day limit). New Section 301 tariffs replace it: 12.5% for China, Vietnam and Thailand; 10% for Cambodia, Indonesia, Malaysia, Mexico, Canada, India and others |
| Dec 18 | Court of International Trade class order extends refunds to importers that never filed suit |

The 25% Section 232 duty on upholstered wooden furniture, cabinets and vanities stays
in place through all of 2026.

## 2027

| Date | Change |
|---|---|
| Jan 1 | Section 232 scheduled to rise to 30% on upholstered wooden furniture and 50% on kitchen cabinets and vanities |

As of late December 2026 this is the law on the books. Home builders and
other trade groups asked on Dec 18 for another delay. Last year's delay was
signed on Dec 31, so the model treats the increase as a scenario with a
probability, not as a given.

## Rates that depend on the country

`data/reference/country_rates.csv` holds these.

- **Section 232 caps.** Covered goods from the UK pay 10%; from the EU, Japan,
  Korea and Taiwan, 15%. Everyone else pays 25%. I left capped countries out of
  the Jan 1 estimate because their rate is set by agreement.
- **Section 301 (Jul 2026).** 12.5% for Vietnam and Thailand, 10% for
  Malaysia, Indonesia and Cambodia. China has it too, on top of the 2018-19
  Section 301 tariffs.
- **Goods under Section 232 don't pay Section 122 or the 2026 Section 301.**
  So since March 2026 a covered product pays 25% and an uncovered one pays the
  surcharge. That difference is what `sql/08_section232_step.sql` uses to work
  out how much of each 6-digit line is covered.

## Things that affect how to read the data

- **IEEPA refunds.** CBP refunds IEEPA duties to the importer of record, with
  interest at the IRS overpayment rate (6% a year for corporations, compounded
  daily). The importer has to file for it; it isn't automatic. Census
  "calculated duty" is recorded at entry, so for Feb 2025 to Feb 2026 it shows
  what importers were charged, not what they end up keeping out of pocket.
  Section 232 and the 2018-19 Section 301 duties are not part of the refund.
- **Section 232 coverage is set at the 10-digit level.** At HS6, a line like
  940161 mixes covered and uncovered goods, so its effective rate sits below 25%
  plus everything else.
- **Stacking.** Not every tariff adds on top of every other one, so effective
  rates in the data are lower than adding the headline rates together. That is
  the reason to measure the rate from duty actually calculated instead of
  rebuilding it from the rules.

## Sources

- [Cozen O'Connor: Supreme Court rules President lacks IEEPA tariff authority; Section 122 tariffs imposed](https://www.cozen.com/news-resources/publications/2026/supreme-court-rules-president-lacks-ieepa-tariff-authority-president-imposes-section-122-tariffs)
- [RVIA: Section 122 tariffs replaced by new Section 301 forced labor tariffs](https://www.rvia.org/news-insights/section-122-tariffs-replaced-new-section-301-forced-labor-tariffs)
- [Z2Data: How the termination of Section 122 tariffs impacts your supply chain](https://www.z2data.com/insights/how-the-termination-of-section-122-tariffs-impacts-your-supply-chain)
- [GHY: US tariffs on lumber, upholstered furniture, cabinets and vanities](https://www.ghy.com/trade-compliance/us-tariffs-lumber-upholstered-furniture-cabinets-vanities/)
- [Mohawk Global: Section 232 tariff increase on furniture and cabinets delayed to 2027](https://mohawkglobal.com/word-from-the-white-house/furniture-and-cabinet-imports-section-232-tariff-increase-delayed-to-2027/)
- [Thompson Hine: President delays Section 232 increase on wood furniture, cabinets and vanities](https://www.thompsonhinesmartrade.com/2026/01/president-trump-delays-section-232-tariff-increase-on-wood-furniture-cabinets-and-vanities/)
- [Thompson Coburn: Reducing the 20% IEEPA fentanyl tariffs on China to 10%](https://www.thompsoncoburn.com/insights/58-november-4-2025-reducing-the-20-ieepa-fentanyl-tariffs-on-china-to-10-reciprocal-tariffs-on-china-remain-at-10-until-november-2026/)
- [Mondaq: US reduces 125% reciprocal tariffs on China to 10%](https://www.mondaq.com/china/international-trade-investment/1624812/may-13-2025-%7c-us-reduces-125-reciprocal-tariffs-against-china-to-10-for-90-days-china-reduces-its-retaliatory-tariffs-to-10-for-90-days)
- [Norton Rose Fulbright: CBP issues tariff refund instructions](https://www.nortonrosefulbright.com/en/insights/publications/2026/04/cbp-issues-tariff-refund-instructions)
- [Holland & Knight: CAPE has arrived, a guide to IEEPA duty refunds](https://www.hklaw.com/en/insights/publications/2026/04/cape-has-arrived-navigating-the-next-phase-of-ieepa-duty-refunds)
- [NAHB: coalition urges administration to delay Jan. 1 tariff hikes](https://www.nahb.org/blog/2026/12/tariff-hikes)
- Interest on refunds: 19 U.S.C. 1505(c) and 19 CFR 24.36
- [St. Louis Fed: The shifting U.S. import landscape](https://www.stlouisfed.org/on-the-economy/2026/jan/shifting-us-import-landscape-recent-changes-tariffs-trade)
