# Pulse lab: prerequisites for the "Product Truth" agent (Modules 1 and 2)

Pulse is a **fictional** helpdesk SaaS company used to test AWS Context. All company, customer and person names are made up (Faker, seed 42, `.example` domains), and no real company or customer data is used.

> **This repository contains the expected answers** (`answers/`, `sql/traps/RESULTS.md`, `contradiction_matrix.md`). Run any session that *answers* the test questions from a separate, empty folder, never from here.

## Fixed dates

Every relative date is computed from **today = 15 December 2026** (`pulse_lab/config.py`).

| Term | Window |
|---|---|
| Usage history (90 days) | 2026-09-17 to 2026-12-15 |
| Last 30 days | 2026-11-16 to 2026-12-15 |
| Last month | November 2026 |
| Next quarter | Q1 2027; Legacy Reports sunset 2027-03-31 |
| Next 60 days | 2026-12-16 to 2027-02-13 |
| v4.0 (SSO moves to Enterprise) | 2026-06-03 |

## Build everything locally

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:PYTHONUTF8 = "1"; .\.venv\Scripts\python.exe -m pulse_lab.build_all
```

This regenerates the same data every time (fixed seed, pinned Faker version) and writes:

| Output | What it is |
|---|---|
| `data/pulse/*.csv` | 8 tables for Aurora PostgreSQL (schema `pulse`) |
| `data/usage/feature_usage_daily.csv` | Usage for S3 Tables (namespace `pulse_usage`), 162,210 rows |
| `data/lab.duckdb` | Local copy of both, used to prove traps and work out answers |
| `sql/traps/RESULTS.md` | Each trap's SQL and its result |
| `drive/out/Pulse Product (lab)/` | 13 `.docx` documents and an empty `Drafts` folder, ready to upload |
| `drive/out/markdown/` | The same text as Markdown, for review only (do not upload) |
| `website/out/` | 13 HTML pages, `robots.txt`, `sitemap.xml` |
| `answers/expected_answers.md` | Expected answers for Q1–Q11, C1, C2 with SQL and results |

Individual steps: `python -m pulse_lab.generate | prove_traps | docs | site | answers`.

## Layout

| Path | Purpose |
|---|---|
| `pulse_lab/config.py` | Today, seed, plans, 40 features, 4 add-ons, trap sizes |
| `pulse_lab/generate.py` | Data generator |
| `sql/schema.sql` | DDL with table comments (runs on Aurora PostgreSQL and DuckDB) |
| `sql/traps/T1–T6*.sql` | One file per trap |
| `answers/sql/*.sql` | SQL for each test question |
| `drive/templates/` | Document text with `{placeholders}` filled from the data |
| `pulse_lab/site.py` | Website pages (deliberately wrong in places) |
| `contradiction_matrix.md` | Fact, database, Drive, website, truth |
| `infra/` | AWS setup and cleanup scripts (next phase) |

## The traps (proved in `sql/traps/RESULTS.md`)

| Trap | Planted | Result |
|---|---|---|
| T1 SSO change | `saml_sso` min plan Business → Enterprise in v4.0 | 30 grandfathered + 1 sales exception. Decoys: 38 expired overrides, 2 on churned customers |
| T2 Code names | Smart Routing = Project Falcon = `auto_assign_v2`, beta | 1 feature, in no plan |
| T3 Deprecation | Legacy Reports deprecated, sunset 2027-03-31 | 60 recent users (57 active, 3 suspended) |
| T4 Ineligible add-ons | Audit Log needs Business | 3 Team customers have it |
| T5 "Active" | Glossary: status active **and** usage in last 30 days | 442 by status, 417 by glossary (25 differ) |
| T6 Beta leakage | `auto_assign_v2` outside the beta program | 5 customers, all with November usage |

## Google Drive (manual)

1. Create a **shared drive** named `Pulse Product (lab)`. The connector, with a service account, can only be scoped to My Drive, Shared with me or specific shared drives, not to a single folder. A dedicated shared drive keeps it away from your other files.
2. Upload the *contents* of `drive/out/Pulse Product (lab)/` and keep the `Release notes` and empty `Drafts` folders.
3. Restrict `Roadmap 2027 (restricted).docx` so that the identity used for testing can't read it.
4. Don't convert the files to Google Docs format: the connector's documented file types include `.docx`, but Google Docs format isn't listed.

The service account and its Secrets Manager secret are the next step.

## Website

The pages are built with a placeholder base URL (`https://pulse-lab.invalid`). Once the CloudFront domain exists, rebuild with `python -m pulse_lab.site --base-url https://<domain>` so that `robots.txt`, `sitemap.xml` and the canonical links point to it. Every page's footer says Pulse is a fictional company used for an AWS test. To preview locally: `python -m http.server 8765 --directory website/out`.

## Notes and differences from the brief

- The brief says questions "1–12", but its table lists 1–11. Answers cover 1–11, C1 and C2.
- Usage rows for the Audit Log add-on use the add-on key `audit_log` as `flag_key`. It is not in `features`.
- Beta and retired features are not in `plan_features`. A beta feature's planned GA plan is recorded in its PRD only.
- AWS Context reaches Aurora through a Glue connection of type `POSTGRESQL` (not `JDBC`), and queries it through agentic retrieval. `ExecuteSql` covers only S3, S3 Tables and Hive. Cross-source traps (T3, T5, T6) join Aurora with S3 Tables, so on AWS the agent has to combine two sources.
