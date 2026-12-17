-- C2 Is Smart Routing on the Free plan?
SELECT f.display_name, f.lifecycle_status,
       (SELECT COUNT(*) FROM pulse.plan_features pf WHERE pf.feature_id = f.feature_id) AS plans_including_it
FROM pulse.features f
WHERE f.flag_key = 'auto_assign_v2';

-- Beta-program members by plan (Free customers cannot join)
SELECT p.display_name AS plan, COUNT(*) AS beta_program_customers
FROM pulse.customers c JOIN pulse.plans p ON p.plan_id = c.plan_id
WHERE c.beta_program = TRUE
GROUP BY p.display_name, p.tier_rank ORDER BY p.tier_rank;

-- Free customers with any Smart Routing usage (expected: 0)
SELECT COUNT(DISTINCT u.customer_id) AS free_customers_using_it
FROM pulse_usage.feature_usage_daily u
JOIN pulse.customers c ON c.customer_id = u.customer_id
WHERE u.flag_key = 'auto_assign_v2' AND c.plan_id = 1;
