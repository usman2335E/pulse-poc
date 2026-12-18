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
| `scripts/setup_aws.py` | Creates the AWS resources, step by step |
| `scripts/cleanup_aws.py` | Deletes everything tagged `project=pulse-lab` (dry run by default) |
| `scripts/store_drive_connector_creds.py` | Stores the Google Drive OAuth credentials in Secrets Manager |
| `scripts/lab_aws.py` | Shared names, tags, Athena and Data API helpers |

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

The connector uses **OAuth with your own Google account** (Bedrock managed knowledge base, `authType` OAUTH2). We are testing how AWS Context builds and uses context from external connectors, not Drive permissions: OAuth doesn't support document-level access control, and the ACL setting can't be changed after the data source is created.

1. In **My Drive**, create a folder named `Pulse Product (lab)` and upload the *contents* of `drive/out/Pulse Product (lab)/`, keeping the `Release notes` and empty `Drafts` subfolders.
2. Don't convert the files to Google Docs format. `.docx` is a documented file type; native Google Docs aren't listed.
3. Note the folder IDs (the last part of each folder's URL) for `Pulse Product (lab)`, `Release notes` and `Drafts`. Scope the crawl with `inclusionFolderIds` (OAuth only) so it never reaches your other files. The docs don't say whether subfolders are included automatically, so list all three.
4. The **Roadmap is not access-restricted** under OAuth, so the agent can read it. Its tentative "Smart Routing GA Q2 2027" is fine in an answer if it's called tentative. Presenting it as an approved date is wrong.

**Google Cloud OAuth client** (per the Bedrock Google Drive OAuth setup page):

1. Create a Google Cloud project and enable the **Google Drive API**. If Emumba's Workspace blocks project creation or OAuth apps, ask it.ops@emumba.com.
2. Set up the OAuth consent screen. Choose **Internal** if the Workspace allows it. External apps in "Testing" status get refresh tokens that Google expires after 7 days (this is Google's behaviour; it isn't in the AWS docs). Add the scope `https://www.googleapis.com/auth/drive.readonly`.
3. Create an OAuth client of type **Web application**, with the redirect URI `https://developers.google.com/oauthplayground`.
4. In the OAuth 2.0 Playground, tick "Use your own OAuth credentials", authorise `drive.readonly` as yourself, exchange the code for tokens, and copy the **refresh token**.
5. Store `clientId`, `clientSecret` and `refreshToken` in Secrets Manager (`pulse-lab/google-drive`, us-east-1, tag `project=pulse-lab`). Never put them in a file or in this repo. Run `scripts/store_drive_connector_creds.py` yourself (after `aws sso login`): it asks for the three values with hidden input and prints only the ARN. Add `--dry-run` to check your input without contacting AWS. For a service account: `--mode service-account --key-file <path>`.

## Website

The pages are built with a placeholder base URL (`https://pulse-lab.invalid`). Once the CloudFront domain exists, rebuild with `python -m pulse_lab.site --base-url https://<domain>` so that `robots.txt`, `sitemap.xml` and the canonical links point to it. Every page's footer says Pulse is a fictional company used for an AWS test. To preview locally: `python -m http.server 8765 --directory website/out`.

## Notes and differences from the brief

- The brief says questions "1–12", but its table lists 1–11. Answers cover 1–11, C1 and C2.
- Usage rows for the Audit Log add-on use the add-on key `audit_log` as `flag_key`. It is not in `features`.
- Beta and retired features are not in `plan_features`. A beta feature's planned GA plan is recorded in its PRD only.
- AWS Context reaches Aurora through a Glue connection of type `POSTGRESQL` (not `JDBC`), and queries it through agentic retrieval. `ExecuteSql` covers only S3, S3 Tables and Hive. Cross-source traps (T3, T5, T6) join Aurora with S3 Tables, so on AWS the agent has to combine two sources.

## AWS setup (us-east-1, profile `usman-learning`)

The account is shared with other people, so every resource is tagged `project=pulse-lab` and cleanup only deletes tagged resources (or, for the few that can't be tagged, the exact names this lab uses). Resource IDs are kept in `.pulse-lab-state.json` (git-ignored, no credentials).

```powershell
aws sso login --profile usman-learning
$env:PYTHONUTF8 = "1"
.\.venv\Scripts\python.exe scripts\setup_aws.py plan       # every step, what it creates, what it costs
.\.venv\Scripts\python.exe scripts\setup_aws.py status     # what exists now
.\.venv\Scripts\python.exe scripts\setup_aws.py run all    # or one step at a time, in this order:
#   network, aurora, load-aurora, s3, s3tables-integration, s3tables, glue-connection, reader-access, website
.\.venv\Scripts\python.exe scripts\setup_aws.py verify     # Aurora and S3 Tables match the local copy, traps T1/T2/T4 on Aurora
```

| Step | Creates | Cost |
|---|---|---|
| `network` | VPC 10.42.0.0/16, 2 private subnets, no internet gateway or NAT, S3 gateway endpoint, 2 security groups | free |
| `aurora` | Aurora PostgreSQL 16 Serverless v2: min 0 ACU (auto-pause after 5 min), max 8 ACU (AWS Context schema collection needs the headroom), private, Data API on, password managed by RDS | ~0.12 USD per ACU-hour awake; ~0 paused; 0.40 USD/month for the managed password |
| `load-aurora` | Schema `pulse` with table comments, loaded through the Data API (no psql, no bastion) | cents |
| `s3` | Data bucket, Athena workgroup `pulse-lab`, temporary staging table | < 0.05 USD/month |
| `s3tables-integration` | **Account-wide**: `s3tablescatalog`, Lake Formation registration, IAM role. Skipped if it already exists | free |
| `s3tables` | Table bucket `pulse-lab-usage`, namespace `pulse_usage`, Iceberg table `feature_usage_daily`, Lake Formation grants to you, 162,210 rows loaded with Athena | < 0.10 USD/month |
| `glue-connection` | Glue connection `pulse-lab-aurora` (POSTGRESQL, BASIC auth with the RDS-managed secret) | free |
| `reader-access` | Read-only database role `pulse_reader` (SELECT on `pulse`, read-only sessions; only a SCRAM hash of its password is sent to the database), its login in `pulse-lab/aurora-reader`, and inline policy `pulse-lab-aurora-read` on the `kestrel-context-tester` role (Data API on this cluster only). Checks that kestrel-tester can read and can't write | 0.40 USD/month |
| `glue-tables` | Glue database `pulse` (tagged): the 8 tables as Parquet under `glue/pulse/` in the data bucket, with the table descriptions. **Replaced Aurora as AWS Context's source on 18 Dec 2026** (see docs/module3.md). Check with `setup_aws.py verify-glue` | < 0.01 USD/month |
| `website` | **Public** CloudFront site over a private S3 bucket; pages rebuilt with the CloudFront URL | ~0 |
| `sm-endpoint` (optional) | Secrets Manager interface endpoint, only if the Glue connection can't reach Secrets Manager | ~14.60 USD/month while it exists |

Steps that cost money, publish the website or change account-wide settings ask first (`--yes` skips the questions). Every step can be re-run; `--reload` replaces data that is already loaded.

Aurora wakes on any query (about 15 seconds, longer after a day paused) and pauses again after 5 idle minutes. Anything that keeps a connection open keeps it awake, so don't schedule crawlers or syncs.

## Cleanup

```powershell
.\.venv\Scripts\python.exe scripts\cleanup_aws.py            # dry run: lists what it would delete
.\.venv\Scripts\python.exe scripts\cleanup_aws.py --delete   # asks you to type: delete pulse-lab
```

- Also removes the inline policy `pulse-lab-aurora-read` from `kestrel-context-tester`; the role and its other policies stay.
- Deletes in dependency order: CloudFront → Glue connection → S3 Tables → Athena → S3 buckets → Aurora (no final snapshot) → secrets (7-day recovery window; `--force-delete-secrets` to skip it) → VPC → IAM roles.
- Removes the account-wide S3 Tables integration only if this lab created it and no other table buckets exist.
- Delete the AWS Context Agent Context, its connections and any knowledge bases it created in the console **first**. This lab doesn't tag them.
- Google side: delete the OAuth client and project in Google Cloud and the Drive folder yourself.

## Module 3: Agent Context and the baseline round

Step-by-step guide: [docs/module3.md](docs/module3.md).

| Script | Does |
|---|---|
| `scripts/setup_context.py` | Prerequisites for AWS Context: interface VPC endpoints (~0.05 USD/hour, ~36.50 USD/month; kept for the whole testing period, then removed with `run endpoints --remove` after the findings are written up), Glue connection switched to the read-only login, ingestion roles, Bedrock managed knowledge base with Google Drive and website data sources, and `kestrel-tester` access. `plan`, `status`, `run <step>|all`, `run kb-sync`. |
| `scripts/make_answer_kit.py` | Writes `../pulse-answering/` (outside this repo): questions, the agentic-retrieve runner, the Claude + MCP rules and deny list, and a score sheet. No answers. |

`cleanup_aws.py` also deletes the Agent Context, its connections and curation policies (by tag `project=pulse-lab` or by the exact names in the guide), the knowledge base, and the `pulse-lab-context-access` policy on `kestrel-context-tester`.

## How the questions are scored

Each round is scored twice, from a separate empty folder (never this repo) with the `kestrel-tester` profile and `--region us-east-1`:

1. **AWS Context agentic retrieval** (`aws context agentic-retrieve`): AWS Context's own agent finds the context, writes and runs the SQL.
2. **Claude with the AWS Context MCP tools, without agentic retrieval**: Claude gets context from `SearchAgentContext`, `TraverseAgentContext` and `RetrieveKnowledgeBase`, queries S3 Tables with `ExecuteSql`, and queries Aurora itself through the read-only Data API login (`ExecuteSql` doesn't cover Aurora). This shows how well an outside agent uses the context.
