-- T1 SSO change: saml_sso moved from Business to Enterprise in v4.0.
-- ~30 Business customers who signed up before v4.0 keep it until their first renewal after v4.0,
-- plus 1 newer Business customer with a sales exception. Today = 2026-12-15.
-- Sources: Glue tables (database pulse) only.

-- 1a. The packaging change as recorded in the database
SELECT f.flag_key, f.display_name, p_now.plan_key AS min_plan_now, p_before.plan_key AS min_plan_before,
       pf.effective_from_version, r.release_date
FROM pulse.plan_features pf
JOIN pulse.features f       ON f.feature_id = pf.feature_id
JOIN pulse.plans p_now      ON p_now.plan_id = pf.min_plan_id
LEFT JOIN pulse.plans p_before ON p_before.plan_id = pf.previous_min_plan_id
LEFT JOIN pulse.releases r  ON r.version = pf.effective_from_version
WHERE f.flag_key = 'saml_sso';

-- 1b. Business customers (not churned) who have SSO today, by reason
SELECT o.reason,
       COUNT(*)                                             AS customers,
       SUM(CASE WHEN c.signup_date <  DATE '2026-06-03' THEN 1 ELSE 0 END) AS signed_up_before_v4,
       SUM(CASE WHEN c.signup_date >= DATE '2026-06-03' THEN 1 ELSE 0 END) AS signed_up_after_v4
FROM pulse.entitlement_overrides o
JOIN pulse.customers c ON c.customer_id = o.customer_id
WHERE o.flag_key = 'saml_sso' AND o.override_type = 'grant'
  AND c.plan_id = 3 AND c.status <> 'churned'
  AND o.starts_at <= DATE '2026-12-15'
  AND (o.expires_at IS NULL OR o.expires_at > DATE '2026-12-15')
GROUP BY o.reason
ORDER BY o.reason;

-- 1c. Why naive counts are wrong: every SSO override row, by whether it is still in force and the customer's status
SELECT o.reason,
       CASE WHEN o.expires_at > DATE '2026-12-15' THEN 'unexpired' ELSE 'expired' END AS override_state,
       c.status,
       COUNT(*) AS row_count
FROM pulse.entitlement_overrides o
JOIN pulse.customers c ON c.customer_id = o.customer_id
WHERE o.flag_key = 'saml_sso'
GROUP BY 1, 2, 3
ORDER BY 1, 2, 3;
