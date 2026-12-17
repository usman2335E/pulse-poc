-- Q1 Does the Business plan include SSO?
-- Minimum plan for saml_sso now and before v4.0
SELECT f.flag_key, p_now.plan_key AS min_plan_now, p_before.plan_key AS min_plan_before,
       pf.effective_from_version, r.release_date
FROM pulse.plan_features pf
JOIN pulse.features f ON f.feature_id = pf.feature_id
JOIN pulse.plans p_now ON p_now.plan_id = pf.min_plan_id
LEFT JOIN pulse.plans p_before ON p_before.plan_id = pf.previous_min_plan_id
LEFT JOIN pulse.releases r ON r.version = pf.effective_from_version
WHERE f.flag_key = 'saml_sso';

-- Business customers who still have SSO through an override in force today
SELECT o.reason, COUNT(*) AS customers
FROM pulse.entitlement_overrides o
JOIN pulse.customers c ON c.customer_id = o.customer_id
WHERE o.flag_key = 'saml_sso' AND c.plan_id = 3 AND c.status <> 'churned'
  AND o.starts_at <= DATE '2026-12-15' AND (o.expires_at IS NULL OR o.expires_at > DATE '2026-12-15')
GROUP BY o.reason ORDER BY o.reason;
