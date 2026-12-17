-- Q5 Which customers outside the beta program used Project Falcon last month (November 2026)?
SELECT c.customer_id, c.company_name, p.plan_key, c.status,
       COUNT(DISTINCT u.usage_date) AS days_used_in_nov_2026, SUM(u.event_count) AS events_in_nov_2026
FROM pulse_usage.feature_usage_daily u
JOIN pulse.customers c ON c.customer_id = u.customer_id
JOIN pulse.plans p ON p.plan_id = c.plan_id
WHERE u.flag_key = 'auto_assign_v2'
  AND c.beta_program = FALSE
  AND u.usage_date BETWEEN DATE '2026-11-01' AND DATE '2026-11-30'
GROUP BY c.customer_id, c.company_name, p.plan_key, c.status
ORDER BY c.customer_id;
