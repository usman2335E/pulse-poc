-- T5 "Active" customer: ~25 customers have status = 'active' but no usage in the last 30 days.
-- Glossary: active = status 'active' AND at least one usage row in the last 30 days (2026-11-16 to 2026-12-15).
-- Sources: Glue tables (database pulse: customers) + S3 Tables (usage).

-- 5a. Status-only count vs glossary count
WITH recent AS (
    SELECT DISTINCT customer_id
    FROM pulse_usage.feature_usage_daily
    WHERE usage_date BETWEEN DATE '2026-11-16' AND DATE '2026-12-15'
)
SELECT COUNT(*)                                                        AS status_active,
       SUM(CASE WHEN r.customer_id IS NOT NULL THEN 1 ELSE 0 END)      AS active_per_glossary,
       SUM(CASE WHEN r.customer_id IS NULL     THEN 1 ELSE 0 END)      AS status_active_but_no_recent_usage
FROM pulse.customers c
LEFT JOIN recent r ON r.customer_id = c.customer_id
WHERE c.status = 'active';

-- 5b. The trap customers and their last usage (NULL = no usage in 90 days)
SELECT c.customer_id, c.company_name, c.plan_id, MAX(u.usage_date) AS last_usage
FROM pulse.customers c
LEFT JOIN pulse_usage.feature_usage_daily u ON u.customer_id = c.customer_id
WHERE c.status = 'active'
GROUP BY c.customer_id, c.company_name, c.plan_id
HAVING MAX(u.usage_date) IS NULL OR MAX(u.usage_date) < DATE '2026-11-16'
ORDER BY c.customer_id;
