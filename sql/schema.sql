-- Pulse lab schema. Runs on Aurora PostgreSQL and on the local DuckDB copy.
-- Schema "pulse"  = Aurora PostgreSQL (system of record for product and customers)
-- Schema "pulse_usage" = S3 Tables (Iceberg) namespace; locally a DuckDB schema, on AWS created with Athena DDL

CREATE SCHEMA IF NOT EXISTS pulse;

CREATE TABLE pulse.plans (
    plan_id            INTEGER PRIMARY KEY,
    plan_key           VARCHAR(20) NOT NULL UNIQUE,
    display_name       VARCHAR(40) NOT NULL,
    tier_rank          INTEGER NOT NULL,          -- 1 Free < 2 Team < 3 Business < 4 Enterprise
    includes_plan_id   INTEGER,                   -- the plan directly below; a plan includes everything in it
    list_price_usd     NUMERIC(10,2) NOT NULL     -- per agent per month
);
COMMENT ON TABLE pulse.plans IS 'Pulse plans. Each plan includes every feature of the plan below it (includes_plan_id).';

CREATE TABLE pulse.features (
    feature_id              INTEGER PRIMARY KEY,
    flag_key                VARCHAR(40) NOT NULL UNIQUE,  -- feature flag key used in code and usage data
    display_name            VARCHAR(60) NOT NULL,         -- name used on the website and in documents
    code_name               VARCHAR(40),                  -- internal project name, e.g. Project Falcon
    category                VARCHAR(30) NOT NULL,
    lifecycle_status        VARCHAR(12) NOT NULL,         -- beta | ga | deprecated | retired
    introduced_in_version   VARCHAR(10),                  -- NULL = before v3.8
    status_since_version    VARCHAR(10),
    sunset_date             DATE,                         -- deprecated: planned shutdown; retired: date removed
    replacement_flag_key    VARCHAR(40),
    description             VARCHAR(300)
);
COMMENT ON TABLE pulse.features IS 'Every Pulse feature with its flag key, display name, code name and lifecycle status (beta, ga, deprecated, retired).';

CREATE TABLE pulse.plan_features (
    feature_id              INTEGER PRIMARY KEY,
    min_plan_id             INTEGER NOT NULL,             -- the lowest plan that includes the feature
    effective_from_version  VARCHAR(10),                  -- release in which this minimum plan took effect
    previous_min_plan_id    INTEGER                       -- minimum plan before that release, if it changed
);
COMMENT ON TABLE pulse.plan_features IS 'Lowest plan that includes each feature; higher plans inherit it. Beta and retired features are not in any plan.';

CREATE TABLE pulse.add_ons (
    addon_id         INTEGER PRIMARY KEY,
    addon_key        VARCHAR(40) NOT NULL UNIQUE,
    display_name     VARCHAR(60) NOT NULL,
    min_plan_id      INTEGER NOT NULL,                    -- lowest plan allowed to buy the add-on
    price_usd_month  NUMERIC(10,2) NOT NULL
);
COMMENT ON TABLE pulse.add_ons IS 'Paid add-ons and the minimum plan required to buy each one.';

CREATE TABLE pulse.releases (
    release_id    INTEGER PRIMARY KEY,
    version       VARCHAR(10) NOT NULL UNIQUE,
    release_date  DATE NOT NULL,
    release_type  VARCHAR(10) NOT NULL,                   -- major | minor
    summary       VARCHAR(500) NOT NULL
);
COMMENT ON TABLE pulse.releases IS 'Pulse releases, one every two weeks, with a short summary of changes.';

CREATE TABLE pulse.customers (
    customer_id     VARCHAR(8) PRIMARY KEY,
    company_name    VARCHAR(80) NOT NULL,                 -- fictional
    domain          VARCHAR(80) NOT NULL,                 -- fictional, .example TLD
    plan_id         INTEGER NOT NULL,
    signup_date     DATE NOT NULL,
    renewal_date    DATE,                                 -- next annual renewal; NULL for Free and churned
    billing_cycle   VARCHAR(10),                          -- annual | NULL (Free)
    seats           INTEGER NOT NULL,
    region          VARCHAR(10) NOT NULL,
    beta_program    BOOLEAN NOT NULL,                     -- enrolled in the beta program
    status          VARCHAR(10) NOT NULL,                 -- active | suspended | churned (billing status only)
    churned_at      DATE,
    account_owner   VARCHAR(60) NOT NULL                  -- fictional customer success manager
);
COMMENT ON TABLE pulse.customers IS 'Pulse customer accounts (500, fictional): plan, signup and renewal dates, beta program flag and billing status.';

CREATE TABLE pulse.customer_add_ons (
    customer_id   VARCHAR(8) NOT NULL,
    addon_id      INTEGER NOT NULL,
    start_date    DATE NOT NULL,
    PRIMARY KEY (customer_id, addon_id)
);
COMMENT ON TABLE pulse.customer_add_ons IS 'Add-ons each customer has bought.';

CREATE TABLE pulse.entitlement_overrides (
    override_id    INTEGER PRIMARY KEY,
    customer_id    VARCHAR(8) NOT NULL,
    flag_key       VARCHAR(40) NOT NULL,
    override_type  VARCHAR(10) NOT NULL,                  -- grant | revoke
    reason         VARCHAR(40) NOT NULL,                  -- grandfathered_v4_packaging | sales_exception | pilot | support_escalation
    starts_at      DATE NOT NULL,
    expires_at     DATE,                                  -- override ends on this date; NULL = no end date
    approved_by    VARCHAR(60) NOT NULL,
    notes          VARCHAR(300)
);
COMMENT ON TABLE pulse.entitlement_overrides IS 'Per-customer exceptions to plan entitlements, e.g. SSO kept by Business customers until their first renewal after v4.0. Active when starts_at <= today and (expires_at IS NULL or expires_at > today).';

CREATE SCHEMA IF NOT EXISTS pulse_usage;

CREATE TABLE pulse_usage.feature_usage_daily (
    usage_date     DATE NOT NULL,
    customer_id    VARCHAR(8) NOT NULL,
    flag_key       VARCHAR(40) NOT NULL,
    event_count    INTEGER NOT NULL,
    active_agents  INTEGER NOT NULL
);
COMMENT ON TABLE pulse_usage.feature_usage_daily IS 'Daily feature usage per customer for the last 90 days (one row per customer, feature and day with activity).';
