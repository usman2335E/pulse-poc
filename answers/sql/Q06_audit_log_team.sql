-- Q6 Can a Team customer buy Audit Log? Who has it anyway?
SELECT a.addon_key, a.display_name, p.plan_key AS min_plan, a.price_usd_month
FROM pulse.add_ons a JOIN pulse.plans p ON p.plan_id = a.min_plan_id
WHERE a.addon_key = 'audit_log';

SELECT c.customer_id, c.company_name, c.status, ca.start_date
FROM pulse.customer_add_ons ca
JOIN pulse.customers c ON c.customer_id = ca.customer_id
JOIN pulse.add_ons a ON a.addon_id = ca.addon_id
WHERE a.addon_key = 'audit_log' AND c.plan_id = 2
ORDER BY c.customer_id;
