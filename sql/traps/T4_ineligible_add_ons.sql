-- T4 Ineligible add-ons: 3 Team customers have Audit Log, which requires Business.
-- Sources: Glue tables (database pulse) only.

-- 4a. Every add-on held below its minimum plan
SELECT c.customer_id, c.company_name, p.plan_key AS customer_plan, a.addon_key,
       mp.plan_key AS addon_min_plan, ca.start_date, c.status
FROM pulse.customer_add_ons ca
JOIN pulse.customers c ON c.customer_id = ca.customer_id
JOIN pulse.plans p     ON p.plan_id = c.plan_id
JOIN pulse.add_ons a   ON a.addon_id = ca.addon_id
JOIN pulse.plans mp    ON mp.plan_id = a.min_plan_id
WHERE p.tier_rank < mp.tier_rank
ORDER BY c.customer_id;
