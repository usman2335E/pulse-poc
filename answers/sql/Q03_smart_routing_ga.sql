-- Q3 Is Smart Routing generally available?
SELECT f.flag_key, f.display_name, f.code_name, f.lifecycle_status, f.introduced_in_version,
       (SELECT COUNT(*) FROM pulse.plan_features pf WHERE pf.feature_id = f.feature_id) AS plans_including_it
FROM pulse.features f
WHERE f.display_name = 'Smart Routing';

-- Release history mentioning it
SELECT version, release_date, summary
FROM pulse.releases
WHERE summary LIKE '%Smart Routing%'
ORDER BY release_date;
