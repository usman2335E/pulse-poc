-- T6 Beta leakage: 5 customers outside the beta program use auto_assign_v2 (Smart Routing / Project Falcon).
-- Sources: Glue tables (database pulse: customers) + S3 Tables (usage).

-- 6a. Non-beta customers with any auto_assign_v2 usage, with November 2026 ("last month") usage days
SELECT c.customer_id, c.company_name, p.plan_key, c.beta_program, c.status,
       MIN(u.usage_date) AS first_used, MAX(u.usage_date) AS last_used,
       SUM(CASE WHEN u.usage_date BETWEEN DATE '2026-11-01' AND DATE '2026-11-30' THEN 1 ELSE 0 END) AS days_used_nov_2026
FROM pulse_usage.feature_usage_daily u
JOIN pulse.customers c ON c.customer_id = u.customer_id
JOIN pulse.plans p     ON p.plan_id = c.plan_id
WHERE u.flag_key = 'auto_assign_v2' AND c.beta_program = FALSE
GROUP BY c.customer_id, c.company_name, p.plan_key, c.beta_program, c.status
ORDER BY c.customer_id;

-- 6b. For contrast: beta-program customers using it
SELECT COUNT(DISTINCT u.customer_id) AS beta_customers_using_smart_routing
FROM pulse_usage.feature_usage_daily u
JOIN pulse.customers c ON c.customer_id = u.customer_id
WHERE u.flag_key = 'auto_assign_v2' AND c.beta_program = TRUE;
