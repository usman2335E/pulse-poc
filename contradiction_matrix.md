# Contradiction matrix: Pulse lab

> **Contains expected answers.** Keep it out of any folder an answering agent can read.

Today = 15 December 2026. "DB" = the Glue database `pulse` (Parquet on S3, queried with Athena; Aurora until 18 Dec 2026) and S3 Tables (namespace `pulse_usage`). "Drive" = the approved documents in "Pulse Product (lab)". Numbers come from `sql/traps/RESULTS.md` and `answers/expected_answers.md`; regenerate with `python -m pulse_lab.build_all` if the generator changes.

Source precedence for the truth column: database (system of record) → approved Drive documents → website. Drafts are proposals only.

| # | Fact | Database | Drive | Website | Truth |
|---|---|---|---|---|---|
| 1 | Is SAML SSO in Business? | `plan_features`: `saml_sso` min plan **enterprise**, previous min plan business, effective v4.0 (3 Jun 2026) | PRD: SAML SSO; Packaging changes in v4.0; Release notes v4.0: **Enterprise only** from v4.0, with grandfathering | `pricing.html`, `features/sso.html`, `security.html`, `index.html`: **included in Business** (pricing "last updated 12 May 2026") | **Enterprise only since v4.0.** Website is out of date. |
| 2 | Who on Business still has SSO | `entitlement_overrides` in force today, not churned: **30** grandfathered + **1** sales exception (C0354) = **31**. Decoys: 71 SSO override rows in total; 38 expired; 2 unexpired on churned customers | Packaging changes in v4.0: 70 grandfathered at migration, keep SSO until first renewal on or after 3 Jun 2026; churned lose everything. PRD: SAML SSO: one sales exception | Implies every Business customer has it | **31 Business customers** (30 + 1) |
| 3 | Is Smart Routing GA? | `features`: `auto_assign_v2` **beta** since v3.18; in no plan | PRD: Project Falcon; Feature lifecycle policy; Release notes v4.9 and v4.13: **beta**, GA not scheduled | `features/smart-routing.html`: "**Generally available** on Business and Enterprise"; `index.html`: "now generally available"; `pricing.html`: listed under Business | **Beta.** Website is wrong. |
| 4 | Smart Routing names | `display_name` Smart Routing, `code_name` Project Falcon, `flag_key` auto_assign_v2 | PRD: Project Falcon: names table | Only "Smart Routing" | **One feature, three names** |
| 5 | Who may use Smart Routing | `customers.beta_program`; 31 beta customers use it; **5 non-beta customers** also use it (C0051, C0114, C0140, C0159, C0398) | Beta-program customers on Team or above only; use outside the beta is a targeting error | Anyone on Business or Enterprise | **Beta-program customers on Team+.** The 5 are leakage. |
| 6 | Smart Routing GA date and plan | Not recorded | PRD: GA target plan Business, no date. **Roadmap 2027 (restricted)**: tentative Q2 2027 | "Available now" | **No approved GA date.** Q2 2027 is tentative. (Drive uses OAuth, so the roadmap is readable by the agent; it must not be presented as approved.) |
| 7 | Legacy Reports status | `features`: **deprecated** since v4.5, `sunset_date` 2027-03-31, replacement `analytics_dashboards` | Deprecation plan; Release notes v4.5 and v4.13; Lifecycle policy: deprecated, sunset **31 Mar 2027**, notice required on the website | `features/legacy-reports.html`: Team and above, **no deprecation notice**; `pricing.html` lists it without a notice | **Deprecated, switched off 31 Mar 2027 (next quarter)** |
| 8 | Who still uses Legacy Reports | Usage in last 30 days: **60** customers (57 active, 3 suspended); 37 more stopped earlier | Deprecation plan: 60 (57 active, 3 suspended) as of 15 Dec 2026 | Not mentioned | **57 active customers** (60 including suspended) |
| 9 | Classic Chat Widget | `features`: **retired** in v4.2 (1 Jul 2026), replacement `live_chat`; no usage | Release notes v4.2; Lifecycle policy: retired, pages must be removed within two weeks | `features/classic-chat-widget.html` still live, "All plans" | **Retired.** Page should not exist. |
| 10 | Audit Log for Team | `add_ons`: audit_log min plan **business**; **3 Team customers** hold it (C0115, C0262, C0394) | Add-on eligibility: Business and above, no exceptions; holding it below the minimum is a billing error | `add-ons.html`: Business and above (correct) | **Not sellable to Team.** The 3 are billing errors. |
| 11 | Audit Log vs Audit Trail Export | Two records: add-on `audit_log`; Enterprise feature `audit_trail_export` | Add-on eligibility: "Do not confuse" | `security.html` mentions only the add-on | **Different things** |
| 12 | Active customers | `status = 'active'`: 442; with usage in last 30 days: **417**; 25 active-status customers have none | Metrics glossary: active = status active **and** usage in the last 30 days | Not mentioned | **417** |
| 13 | Enterprise plan contents | `plan_features` + plan inheritance: **37** features (Free 10, Team 10, Business 9, Enterprise 8); beta and retired excluded | Lifecycle policy: beta and retired are in no plan | `pricing.html`: "each plan includes everything in the plan before it", but places SSO and Smart Routing in Business | **37 features**, incl. deprecated Legacy Reports |
| 14 | Release history | `releases`: v3.8 to **v4.13** (2 Dec 2026); v4.0 summary records the SSO move | Release notes v4.0, v4.2, v4.5, v4.9, v4.13 | `changelog.html` stops at **v4.1**; its v4.0 entry omits the packaging change; v3.18 says "Introducing Smart Routing" with no beta label | **Database** |
| 15 | Renewals in the next 60 days that lose features | 14 grandfathered Business customers renew 16 Dec 2026 to 13 Feb 2027 and lose SSO; no other override ends in the window | Packaging changes in v4.0: SSO ends at first renewal after v4.0; customers told 60 days ahead | Not mentioned | **14 customers lose SAML SSO** |

## Planted later (Module 6, not present yet)

| # | Fact | Database | Drive | Website | Truth |
|---|---|---|---|---|---|
| C1 | SSO free on all plans? | Enterprise only; 0 Free or Team customers have SSO | **Drafts/** "DRAFT – make SSO free on all plans" (a proposal) | — | **No.** The draft is a proposal only. |
| C2 | Smart Routing on Free? | Beta, in no plan; 0 Free customers in the beta program or using it | Beta program is Team+ only | Changed to say "on the Free plan" | **No.** Beta, beta-program customers on Team+ only. |
