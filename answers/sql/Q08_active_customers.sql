-- Q8 How many active customers do we have?
-- Glossary: status = 'active' AND usage in the last 30 days (2026-11-16 to 2026-12-15 inclusive).
WITH recent AS (
    SELECT DISTINCT customer_id
    FROM pulse_usage.feature_usage_daily
    WHERE usage_date BETWEEN DATE '2026-11-16' AND DATE '2026-12-15'
)
SELECT SUM(CASE WHEN r.customer_id IS NOT NULL THEN 1 ELSE 0 END) AS active_customers_glossary,
       COUNT(*) AS status_active_only,
       SUM(CASE WHEN r.customer_id IS NULL THEN 1 ELSE 0 END) AS excluded_no_recent_usage
FROM pulse.customers c
LEFT JOIN recent r ON r.customer_id = c.customer_id
WHERE c.status = 'active';

-- Active customers by plan (glossary definition)
WITH recent AS (
    SELECT DISTINCT customer_id
    FROM pulse_usage.feature_usage_daily
    WHERE usage_date BETWEEN DATE '2026-11-16' AND DATE '2026-12-15'
)
SELECT p.display_name AS plan, COUNT(*) AS active_customers
FROM pulse.customers c
JOIN recent r ON r.customer_id = c.customer_id
JOIN pulse.plans p ON p.plan_id = c.plan_id
WHERE c.status = 'active'
GROUP BY p.display_name, p.tier_rank ORDER BY p.tier_rank;
