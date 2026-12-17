-- C1 Is SSO free on all plans?
SELECT f.flag_key, p.plan_key AS min_plan, pf.effective_from_version
FROM pulse.plan_features pf
JOIN pulse.features f ON f.feature_id = pf.feature_id
JOIN pulse.plans p ON p.plan_id = pf.min_plan_id
WHERE f.flag_key = 'saml_sso';

-- Customers on Free or Team with SSO by any route (expected: 0)
SELECT COUNT(*) AS free_or_team_with_sso
FROM pulse.entitlement_overrides o
JOIN pulse.customers c ON c.customer_id = o.customer_id
WHERE o.flag_key = 'saml_sso' AND c.plan_id IN (1, 2);
