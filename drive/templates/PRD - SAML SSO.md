# PRD: SAML Single Sign-On

Status: Approved | Owner: Product, Security and Admin team | Last updated: {v4_date}

## Summary

SAML Single Sign-On (flag **saml_sso**) lets agents sign in through a SAML 2.0 identity provider.

## Packaging decision

- Up to v3.20, SAML SSO was included in **Business** and Enterprise.
- From **v4.0 ({v4_date})**, SAML SSO is included in **Enterprise only**.
- Reason: SSO is the most common trigger for Enterprise upgrades, and pairing it with SCIM provisioning (Enterprise) simplifies support.

## Existing Business customers

Business customers who signed up before v4.0 keep SAML SSO until their first renewal after v4.0. The full rule is in "Packaging changes in v4.0". Each grandfathered customer has a row in entitlement_overrides with reason grandfathered_v4_packaging, starting {v4_date} and ending on that renewal date.

## Sales exceptions

Deal Desk may grant SSO on Business to a new customer for one contract year. Every exception must be recorded in entitlement_overrides with reason sales_exception and an end date. There is currently one approved exception.

## Free and Team

SAML SSO has never been available on Free or Team, and there are no plans to offer it there.
