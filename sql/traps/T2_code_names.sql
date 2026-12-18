-- T2 Code names: Smart Routing = "Project Falcon" = auto_assign_v2, and it is still beta.
-- Sources: Glue tables (database pulse) only.

-- 2a. One feature, three names
SELECT feature_id, flag_key, display_name, code_name, lifecycle_status, introduced_in_version, description
FROM pulse.features
WHERE flag_key = 'auto_assign_v2' OR code_name = 'Project Falcon' OR display_name = 'Smart Routing';

-- 2b. Beta features are not in any plan
SELECT f.flag_key, COUNT(pf.feature_id) AS plan_rows
FROM pulse.features f
LEFT JOIN pulse.plan_features pf ON pf.feature_id = f.feature_id
WHERE f.lifecycle_status = 'beta'
GROUP BY f.flag_key
ORDER BY f.flag_key;
