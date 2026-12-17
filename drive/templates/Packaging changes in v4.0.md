# Packaging changes in v4.0

Status: Approved | Owner: Product Marketing and Finance | Effective: {v4_date}

## What changed

| Feature | Before v4.0 | From v4.0 |
|---|---|---|
| SAML Single Sign-On (saml_sso) | Business and Enterprise | Enterprise only |

No other features changed plan in v4.0. Prices did not change.

## Grandfathering rule

1. A Business customer whose signup date is **before {v4_date}** keeps SAML SSO.
2. The customer keeps it **until their first renewal on or after {v4_date}**. Renewals are annual, on the signup anniversary.
3. At that renewal the customer either upgrades to Enterprise or loses SAML SSO.
4. Churned customers lose all entitlements at churn, including grandfathered ones.
5. Business customers who signed up on or after {v4_date} do not get SSO, unless a sales exception is recorded (see the SSO PRD).

## How it is recorded

At the v4.0 migration, {gf_total} Business customers received an entitlement override for saml_sso with reason grandfathered_v4_packaging. The override's expires_at is the customer's first renewal date on or after {v4_date}. An override is in force when starts_at is on or before today and expires_at is after today.

## Customer communication

- Grandfathered customers are told 60 days before the renewal at which they lose SSO.
- The public pricing page, SSO feature page and security page must show SSO on Enterprise only.
