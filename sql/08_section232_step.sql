-- What does the Section 232 increase scheduled for Jan 1, 2027 cost?
-- (upholstered wooden seating 25% -> 30%, cabinets and vanities 25% -> 50%)
--
-- Section 232 coverage is set at the 10-digit level, so first estimate how
-- much of each HS6 line is covered. Since March 2026 a covered good pays 25%
-- and nothing else, and an uncovered good pays the general surcharge (10%
-- under Section 122, then the country's 2026 Section 301 rate). The line's
-- effective rate sits between the two, which gives the covered share.
-- Estimated on five Asian suppliers with no Section 232 cap and no MFN duty
-- on furniture. July 2026 is treated as a Section 122 month.

WITH bounds AS (
    SELECT MAX(month) AS latest FROM imports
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

last_12 AS (
    SELECT
        i.hs6,
        SUM(i.consumption_imports_usd)                                         AS value_usd,
        SUM(i.consumption_imports_usd) FILTER (WHERE c.s232_cap IS NULL)       AS uncapped_value_usd,
        SUM(i.calculated_duty_usd)                                             AS duty_usd
    FROM imports i
    CROSS JOIN bounds b
    LEFT JOIN country_rates c ON i.country = c.country
    WHERE i.month > b.latest - INTERVAL 12 MONTH
    GROUP BY 1
)

SELECT
    s.hs6,
    s.covered_goods,
    c.covered_share,
    l.value_usd                                   AS last_12m_value_usd,
    l.uncapped_value_usd,
    l.duty_usd                                    AS last_12m_duty_usd,
    s.rate_2026,
    s.rate_2027,
    (s.rate_2027 - s.rate_2026) * 100             AS step_pts,
    -- capped suppliers (EU, UK, Japan, Korea, Taiwan) keep their agreed rate
    l.uncapped_value_usd * c.covered_share * (s.rate_2027 - s.rate_2026) AS added_duty_usd
FROM section232 s
JOIN coverage c USING (hs6)
JOIN last_12 l USING (hs6)
ORDER BY added_duty_usd DESC;
