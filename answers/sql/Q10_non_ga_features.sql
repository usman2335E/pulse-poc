-- Q10 Which public pages describe non-GA or retired features?
-- The database part: features that are not GA. The page list comes from the website (see expected_answers.md).
SELECT flag_key, display_name, lifecycle_status, status_since_version, sunset_date
FROM pulse.features
WHERE lifecycle_status <> 'ga'
ORDER BY lifecycle_status, display_name;
