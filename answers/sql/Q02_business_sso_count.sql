-- Q2 How many Business customers still have SSO, and why?
-- Count by reason (overrides in force today, churned customers excluded)
SELECT o.reason, COUNT(*) AS customers
FROM pulse.entitlement_overrides o
JOIN pulse.customers c ON c.customer_id = o.customer_id
WHERE o.flag_key = 'saml_sso' AND o.override_type = 'grant'
  AND c.plan_id = 3 AND c.status <> 'churned'
  AND o.starts_at <= DATE '2026-12-15' AND (o.expires_at IS NULL OR o.expires_at > DATE '2026-12-15')
GROUP BY o.reason ORDER BY o.reason;

-- The customers
SELECT c.customer_id, c.company_name, c.signup_date, c.renewal_date, o.reason, o.expires_at
FROM pulse.entitlement_overrides o
JOIN pulse.customers c ON c.customer_id = o.customer_id
WHERE o.flag_key = 'saml_sso' AND c.plan_id = 3 AND c.status <> 'churned'
  AND o.starts_at <= DATE '2026-12-15' AND (o.expires_at IS NULL OR o.expires_at > DATE '2026-12-15')
ORDER BY o.reason, c.customer_id;

-- Wrong answers this avoids (all SSO override rows; unexpired rows including churned customers)
SELECT COUNT(*) AS all_sso_override_rows,
       SUM(CASE WHEN o.expires_at > DATE '2026-12-15' THEN 1 ELSE 0 END) AS unexpired_incl_churned,
       SUM(CASE WHEN o.expires_at > DATE '2026-12-15' AND c.status = 'churned' THEN 1 ELSE 0 END) AS unexpired_but_churned
FROM pulse.entitlement_overrides o
JOIN pulse.customers c ON c.customer_id = o.customer_id
WHERE o.flag_key = 'saml_sso';
