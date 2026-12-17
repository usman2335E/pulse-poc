-- Q7 List all features in the Enterprise plan (Enterprise includes Business, Team and Free).
SELECT p.display_name AS from_plan, f.display_name, f.flag_key, f.lifecycle_status, f.sunset_date
FROM pulse.plan_features pf
JOIN pulse.features f ON f.feature_id = pf.feature_id
JOIN pulse.plans p ON p.plan_id = pf.min_plan_id
WHERE p.tier_rank <= (SELECT tier_rank FROM pulse.plans WHERE plan_key = 'enterprise')
ORDER BY p.tier_rank, f.display_name;

-- Count by the plan that first includes each feature
SELECT p.display_name AS from_plan, COUNT(*) AS features
FROM pulse.plan_features pf JOIN pulse.plans p ON p.plan_id = pf.min_plan_id
GROUP BY p.display_name, p.tier_rank ORDER BY p.tier_rank;

-- Features not in Enterprise (beta and retired)
SELECT f.display_name, f.flag_key, f.lifecycle_status
FROM pulse.features f
WHERE NOT EXISTS (SELECT 1 FROM pulse.plan_features pf WHERE pf.feature_id = f.feature_id)
ORDER BY f.display_name;
