# Deprecation plan: Legacy Reports

Status: Approved | Owner: Product, Analytics team | Last updated: {today}

## Decision

- Legacy Reports (flag legacy_reports) was deprecated in v4.5 ({v45_date}).
- **Sunset date: {sunset}**, the last day of next quarter ({next_quarter}). After that date it is switched off.
- Replacement: **Analytics Dashboards** (flag analytics_dashboards), available on Team and above since v3.14.

## Who is affected

A customer "still uses" Legacy Reports if it has Legacy Reports usage in the last 30 days. As of {today}, {lr_recent} customers still use it ({lr_recent_active} active and {lr_recent_suspended} suspended).

## Plan

1. In-app banner with the sunset date, from v4.5.
2. Customer Success contacts every active customer that still uses Legacy Reports before 31 January 2027.
3. Migration guide in the Help Center: rebuilding each legacy report as an Analytics Dashboard.
4. The public website must show a deprecation notice on the Legacy Reports page.
5. Switch-off on {sunset}.
