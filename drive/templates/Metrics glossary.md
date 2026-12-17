# Metrics glossary

Status: Approved | Owner: Data team | Last updated: {v49_date}

These definitions apply to every report, dashboard and answer about Pulse customers.

## Customers

- **Active customer**: a customer whose status is "active" **and** who has at least one row of feature usage in the last 30 days (today and the 29 days before it). A status of "active" alone is a billing status, not activity.
- **Suspended customer**: billing suspended (for example unpaid invoices). Not active, even with recent usage.
- **Churned customer**: status "churned". Has no entitlements after churned_at.
- **Beta-program customer**: customers.beta_program = true.

## Features and entitlements

- **Uses a feature / still uses a feature**: at least one usage row for that feature in the last 30 days.
- **Plan includes a feature**: the feature's minimum plan (plan_features) is at or below the customer's plan. Each plan includes everything in the plans below it.
- **Has a feature**: the plan includes it, or an entitlement override is in force, or (for beta features) the customer is in the beta program.
- **Override in force**: starts_at is on or before today and expires_at is after today (or empty).
- **Grandfathered**: keeps a feature that has moved to a higher plan, until a stated renewal (see Packaging changes in v4.0).

## Dates

- **Last 30 days**: today and the 29 days before it.
- **Last month**: the previous calendar month.
- **Next quarter**: the next calendar quarter (calendar year = fiscal year).
- **Renewing in the next N days**: renewal_date from tomorrow up to and including today + N days.
