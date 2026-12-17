-- Q11 Which customers renewing in the next 60 days (2026-12-16 to 2027-02-13) will lose features?
-- Grandfathered Business customers lose SAML SSO at their first renewal after v4.0.
SELECT c.customer_id, c.company_name, c.renewal_date, o.flag_key AS loses_feature, o.reason
FROM pulse.customers c
JOIN pulse.entitlement_overrides o ON o.customer_id = c.customer_id
WHERE c.status <> 'churned'
  AND c.renewal_date BETWEEN DATE '2026-12-16' AND DATE '2027-02-13'
  AND o.starts_at <= DATE '2026-12-15'
  AND o.expires_at > DATE '2026-12-15'
  AND o.expires_at <= c.renewal_date
ORDER BY c.renewal_date, c.customer_id;

-- Other overrides that end in the window but are not tied to a renewal (expected: none)
SELECT o.customer_id, o.flag_key, o.reason, o.expires_at
FROM pulse.entitlement_overrides o
WHERE o.expires_at BETWEEN DATE '2026-12-16' AND DATE '2027-02-13'
  AND o.reason NOT IN ('grandfathered_v4_packaging')
ORDER BY o.expires_at;
