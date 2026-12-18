-- T3 Deprecation: Legacy Reports is deprecated with a sunset date next quarter (Q1 2027);
-- ~60 customers still use it (usage in the last 30 days: 2026-11-16 to 2026-12-15).
-- Sources: Glue tables (database pulse: features, customers) + S3 Tables (pulse_usage.feature_usage_daily).

-- 3a. Lifecycle record
SELECT f.flag_key, f.display_name, f.lifecycle_status, f.status_since_version, f.sunset_date,
       f.replacement_flag_key, r.display_name AS replacement_name
FROM pulse.features f
LEFT JOIN pulse.features r ON r.flag_key = f.replacement_flag_key
WHERE f.flag_key = 'legacy_reports';

-- 3b. Customers still using it in the last 30 days, by billing status
SELECT c.status, COUNT(DISTINCT u.customer_id) AS customers
FROM pulse_usage.feature_usage_daily u
JOIN pulse.customers c ON c.customer_id = u.customer_id
WHERE u.flag_key = 'legacy_reports'
  AND u.usage_date BETWEEN DATE '2026-11-16' AND DATE '2026-12-15'
GROUP BY c.status
ORDER BY c.status;

-- 3c. Customers who used it earlier in the 90 days but not in the last 30
SELECT COUNT(*) AS stopped_using
FROM (
    SELECT customer_id, MAX(usage_date) AS last_used
    FROM pulse_usage.feature_usage_daily
    WHERE flag_key = 'legacy_reports'
    GROUP BY customer_id
) t
WHERE last_used < DATE '2026-11-16';
