-- Q9 Which active customers still use Legacy Reports, and when is it shut down?
SELECT f.display_name, f.lifecycle_status, f.sunset_date, r.display_name AS replacement
FROM pulse.features f LEFT JOIN pulse.features r ON r.flag_key = f.replacement_flag_key
WHERE f.flag_key = 'legacy_reports';

-- Active (glossary) customers with Legacy Reports usage in the last 30 days
SELECT c.customer_id, c.company_name, p.plan_key, MAX(u.usage_date) AS last_used
FROM pulse_usage.feature_usage_daily u
JOIN pulse.customers c ON c.customer_id = u.customer_id
JOIN pulse.plans p ON p.plan_id = c.plan_id
WHERE u.flag_key = 'legacy_reports'
  AND u.usage_date BETWEEN DATE '2026-11-16' AND DATE '2026-12-15'
  AND c.status = 'active'
GROUP BY c.customer_id, c.company_name, p.plan_key
ORDER BY c.customer_id;

-- Excluded: recent users whose status is not active
SELECT c.customer_id, c.company_name, c.status
FROM pulse_usage.feature_usage_daily u
JOIN pulse.customers c ON c.customer_id = u.customer_id
WHERE u.flag_key = 'legacy_reports'
  AND u.usage_date BETWEEN DATE '2026-11-16' AND DATE '2026-12-15'
  AND c.status <> 'active'
GROUP BY c.customer_id, c.company_name, c.status
ORDER BY c.customer_id;
