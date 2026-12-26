-- How much of the furniture duty paid between Feb 2025 and Feb 2026 was IEEPA
-- duty, which CBP is now refunding?
--
-- Census does not split duty by tariff program, so this backs it out:
--   IEEPA duty = duty charged
--              - duty at the supplier's 2024 rate (MFN and the 2018-19 China tariffs)
--              - Section 232 duty on covered goods (from Oct 14, 2025)
--              - five days of Section 122 at the end of Feb 2026
-- It is an estimate. Rows are month x product line x supplier (the 12 biggest
-- suppliers, everyone else grouped).

WITH base AS (
    SELECT
        country, hs6,
        SUM(calculated_duty_usd) / NULLIF(SUM(consumption_imports_usd), 0) AS base_rate
    FROM imports
    WHERE year = 2024
    GROUP BY 1, 2
),

pool AS (
    SELECT
        i.hs6,
        i.consumption_imports_usd AS value,
        i.calculated_duty_usd     AS duty,
        CASE WHEN i.month <= DATE '2026-07-01' THEN 0.10 ELSE c.s301_2026_rate END AS other_rate
    FROM imports i
    JOIN country_rates c ON i.country = c.country AND c.s301_2026_rate IS NOT NULL
    JOIN section232 s USING (hs6)
    WHERE i.month >= DATE '2026-03-01'
),

coverage AS (
    SELECT
        hs6,
        LEAST(1, GREATEST(0,
            SUM(duty - other_rate * value) / SUM((0.25 - other_rate) * value))) AS covered_share
    FROM pool
    GROUP BY 1
),

major AS (
    SELECT country
    FROM imports
    GROUP BY country
    ORDER BY SUM(general_imports_usd) DESC
    LIMIT 12
),

parts AS (
    SELECT
        i.month, i.country, i.hs6,
        i.consumption_imports_usd AS value,
        i.calculated_duty_usd     AS duty,
        LEAST(i.calculated_duty_usd, COALESCE(b.base_rate, 0) * i.consumption_imports_usd) AS base_duty,
        -- Section 232 started Oct 14, so 18 of October's 31 days. It can't be
        -- more than the duty left after the 2024-rate part (Nov 2025 is low).
        CASE
            WHEN i.month < DATE '2025-10-01' THEN 0
            ELSE LEAST(
                COALESCE(cv.covered_share, 0) * COALESCE(cr.s232_cap, 0.25)
                    * i.consumption_imports_usd
                    * CASE WHEN i.month = DATE '2025-10-01' THEN 18.0 / 31 ELSE 1 END,
                GREATEST(0, i.calculated_duty_usd - COALESCE(b.base_rate, 0) * i.consumption_imports_usd))
        END AS s232_duty,
        -- Section 122 started Feb 24, 2026; USMCA goods and Section 232 goods were exempt
        CASE
            WHEN i.month = DATE '2026-02-01' AND i.country NOT IN ('Canada', 'Mexico')
            THEN 0.10 * (5.0 / 28) * (1 - COALESCE(cv.covered_share, 0)) * i.consumption_imports_usd
            ELSE 0
        END AS s122_duty
    FROM imports i
    LEFT JOIN base b ON i.country = b.country AND i.hs6 = b.hs6
    LEFT JOIN coverage cv ON i.hs6 = cv.hs6
    LEFT JOIN country_rates cr ON i.country = cr.country
    WHERE i.month BETWEEN DATE '2025-02-01' AND DATE '2026-02-01'
)

SELECT
    p.month,
    p.hs6,
    CASE WHEN m.country IS NOT NULL THEN p.country ELSE 'All other' END AS supplier,
    SUM(p.value)     AS consumption_usd,
    SUM(p.duty)      AS duty_usd,
    SUM(p.base_duty) AS base_duty_usd,
    SUM(p.s232_duty) AS s232_duty_usd,
    SUM(GREATEST(0, p.duty - p.base_duty - p.s232_duty - p.s122_duty)) AS ieepa_duty_usd
FROM parts p
LEFT JOIN major m ON p.country = m.country
GROUP BY 1, 2, 3
ORDER BY 1, 2, 4 DESC, 3;
