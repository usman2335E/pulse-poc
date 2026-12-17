# Feature lifecycle policy

Status: Approved | Owner: Product Operations | Last updated: {v45_date}

## Stages

| Stage | Meaning | In a plan? | May be marketed as |
|---|---|---|---|
| beta | Early access for the beta program | No | "Beta", only to beta-program customers |
| ga | Generally available | Yes | Normal feature |
| deprecated | Still works, has a published sunset date | Yes, until the sunset date | Must show a deprecation notice |
| retired | Removed from the product | No | Must not be marketed; pages must be removed |

## Beta rules

- Beta features are available only to customers in the beta program.
- The beta program is open to customers on Team, Business or Enterprise. Free customers cannot join.
- Beta features are not part of any plan, are not sold, and carry no SLA.
- Public pages must not describe a beta feature as generally available or as included in a plan.

## Deprecation rules

- A deprecated feature keeps working until its sunset date and stays in its plans until then.
- The sunset date must be at least six months after the deprecation announcement.
- The website, in-app banners and Help Center must show a deprecation notice with the sunset date and the replacement.

## Retirement rules

- On retirement the feature is switched off and removed from all plans.
- Its public pages must be removed within two weeks.

## Current non-GA features

| Feature | Flag | Stage | Since |
|---|---|---|---|
| Smart Routing (Project Falcon) | auto_assign_v2 | beta | v3.18 |
| AI Ticket Summaries (Project Heron) | ai_summaries | beta | v4.8 |
| Legacy Reports | legacy_reports | deprecated, sunset {sunset} | v4.5 |
| Classic Chat Widget | classic_chat_widget | retired | v4.2 |
