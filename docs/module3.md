# Module 3: build the Agent Context and run the baseline round

Region **us-east-1** throughout. Create resources with your SSO profile (`usman-learning`); ask questions only as `kestrel-tester`.
Tag everything you create in the console with **`project` = `pulse-lab`**, so `cleanup_aws.py` finds it.

Where this guide names a console field, the name comes from the AWS Context User Guide. Screens may differ slightly. Note any difference in the round notes, because it's part of what we're evaluating.

## Step 1: prerequisites (scripts, about 20 minutes)

```powershell
$env:PYTHONUTF8 = "1"
.\.venv\Scripts\python.exe scripts\setup_context.py plan
.\.venv\Scripts\python.exe scripts\setup_context.py run all
.\.venv\Scripts\python.exe scripts\setup_context.py status
```

| Step | Why | Cost |
|---|---|---|
| `endpoints` | Aurora is in a private subnet with no NAT. The AWS Context guide (Aurora, Redshift and RDS sources, step 2) lists the endpoints needed: kms, sts, glue, logs and secretsmanager (Interface), plus s3 (Gateway, already there). They go in the Glue connection's subnet only. | ~0.05 USD/hour (~36.50 USD/month). Asks first. **Decided: they stay on for the whole testing period (Modules 3–6) and are removed with `run endpoints --remove` once the findings document is written.** |
| `readonly-connection` | Switches Glue connection `pulse-lab-aurora` to the read-only login `pulse_reader`, so any SQL AWS Context runs on Aurora can't change data. Callers then need only the reader secret, not the admin one. | free |
| `ingestion-roles` | `pulse-lab-context-glue-ingest` (trusts Glue: `context:IngestAgentContext`, `glue:SendMetadata`) and `pulse-lab-context-kb-ingest` (trusts Bedrock: `context:IngestAgentContext`, `bedrock:SendKnowledgeBaseEntities`). | free |
| `knowledge-base` | AWS Context connects to documents only through a Bedrock **managed knowledge base**, which must exist first. Creates `pulse-lab-kb` with two data sources: Google Drive (OAuth, your 3 folder IDs, no ACLs) and the website (Web Crawler from the sitemap, depth 1, 10 pages a minute). Then syncs both. | index storage 5 USD/GB-month of raw data (this lab: < 0.01 USD); Retrieve 1 USD per 1,000 calls |
| `tester-access` | Adds `pulse-lab-context-access` to `kestrel-context-tester`: Glue connection use, S3 Tables reads, knowledge base retrieval, and a Lake Formation SELECT grant on the usage table. Its existing `context:*` policy already covers the Agent Context. | free |

What to check in the output:
- `knowledge-base` prints the sync result for each source. Expect about **13 documents** from Drive (7 docs, 5 release notes and the roadmap) and **13 pages** from the website. A different count is a finding to record, not something to fix silently.
- Two request formats in `knowledge-base` are assembled from the Bedrock docs rather than copied from an example: the Google Drive OAuth settings and the crawler's sitemap. If AWS rejects one, the step prints the error and carries on. Then add that data source by hand in the Bedrock console (**Amazon Bedrock AgentCore > Built-in tools > Knowledge Base >** `pulse-lab-kb` **> Add data source**) with the same values, and run `setup_context.py run kb-sync`.
  - **Google Drive:** OAuth 2.0, secret `pulse-lab/google-drive`, ACLs off, the three folder IDs from `pulse_lab/config.py`.
  - **Web Crawler:** sitemap `https://d2a9wb372xu3uj.cloudfront.net/sitemap.xml`, depth 1.

## Step 2: connections (AWS Context console)

**Connections > Create connection.** Create three connections. For each, choose the role from Step 1 as the **ingestion role**, and set **Data access** to **Use caller credentials (recommended)**. With caller credentials, `kestrel-tester`'s own permissions decide what the agent can read at question time. The data access role can't be changed after the connection is created.

| Name | Type | Data | Ingestion role |
|---|---|---|---|
| `pulse-lab-aurora-catalog` | AWS Glue | Data scope "This AWS account". Under **Available data**, select **only** the Aurora cluster `pulse-lab-aurora` > database `pulse`, and map it to the Glue connection `pulse-lab-aurora`. **Don't select the whole catalog**: the account is shared, and the other Glue databases belong to other people. | `pulse-lab-context-glue-ingest` |
| `pulse-lab-usage-tables` | AWS Glue | The S3 Tables catalog `s3tablescatalog/pulse-lab-usage` (namespace `pulse_usage`). No Glue connection needed. | `pulse-lab-context-glue-ingest` |
| `pulse-lab-docs` | Amazon Bedrock knowledge base | `pulse-lab-kb` | `pulse-lab-context-kb-ingest` |

Without a Glue connection mapping, an Aurora database is ingested **as metadata only**, and agentic retrieval then can't query it. If the console doesn't offer the mapping, stop and tell me rather than continuing.

Wait until all three connections are **Active**. A **Failed** status with `GLUE_CONNECTION_UNAVAILABLE` usually means the endpoints aren't available yet or the security group is wrong: check `setup_context.py status`.

## Step 3: the Agent Context

Create an Agent Context:
- **Name:** `pulse-product-truth`
- **Description:** "Pulse (fictional SaaS company, AWS test): plans, features, entitlements, usage, product docs and the public website."
- **Connection mappings** (ontology IDs from the "Built-in ontologies" page):
  - `pulse-lab-aurora-catalog` → **Data**
  - `pulse-lab-usage-tables` → **Data**
  - `pulse-lab-docs` → **Enterprise** and **Business Process**
  - Extraction depth **Standard** (the only option). No data filters.
- **Curation:** the brief asks for curation changes to be applied automatically in this round. Pick the auto-apply option if the console has one, and write down exactly which options it offered. The user guide doesn't document the policy format.
- **Tag:** `project` = `pulse-lab`

Record these, for the round notes:
- the time you clicked Create, and the time the status reached **Active** (the build time);
- the Agent Context ID (`ac-…`);
- the number of nodes and edges, if the console shows them;
- what the **Curation** tab lists under **Changes** (auto-applied versus "Changes to review").

## Step 4: check that the graph has the right things

As `kestrel-tester`, from any folder:

```powershell
aws context search-agent-context --agent-context-id ac-XXXX --query "Smart Routing" --search-type AUTO --max-results 10 --profile kestrel-tester --region us-east-1
```

```powershell
aws context search-agent-context --agent-context-id ac-XXXX --query "customer entitlement overrides" --search-type AUTO --max-results 10 --profile kestrel-tester --region us-east-1
```

Record whether the first search returns the Smart Routing website page and the beta docs, and whether the second returns the `entitlement_overrides` table with its columns. If the tables are missing, stop: either ingestion failed or `kestrel-tester` lacks a permission.

## Step 5: make the answering kit

```powershell
.\.venv\Scripts\python.exe scripts\make_answer_kit.py --agent-context-id ac-XXXX
```

This writes `..\pulse-answering\`, a folder **outside this repo**. It has the 11 questions, the agentic-retrieve runner, the Claude + MCP setup and a score sheet, and no answers. Follow its README for both modes. Score the results against `answers/expected_answers.md` here, after the round.

## Costs while the round runs

- Interface endpoints: ~0.05 USD/hour (~1.20 USD/day) from the moment they're created until you remove them at the end of testing. This is the largest cost in the lab.
- Aurora: ~0.12 USD per ACU-hour while awake. It wakes on queries and pauses after 5 idle minutes.
- AWS Context: agent units (0.04 USD each, per the kestrel-scale notes; check current pricing). `AgenticRetrieve` uses more units than search and traverse. Usage appears in Billing about a day later.
- Bedrock knowledge base: Retrieve 1 USD per 1,000 calls, plus storage under 0.01 USD.

## Change on 18 December 2026: Aurora replaced by Glue tables on S3

**Why.** AWS Context reads Aurora's tables only after RDS "schema collection" (a preview feature) reports them. On 17 December RDS skipped collection ("insufficient available resources": the check is maximum capacity minus *current* capacity ≥ 4 ACU, which a max of 4 never passes while awake). After raising the maximum to 8 ACU, collection ran on 18 December at about 09:30 but reported only the database and its schemas, **no tables**: AWS Resource Explorer listed 3 `rds:schema` and 0 `rds:table`. There is no documented way to start collection on demand, and attempts are at least 8 hours apart. Record this in the findings.

**What changed.** The 8 `pulse` tables are now Parquet files in the data bucket (`glue/pulse/`), registered as Glue tables in database `pulse` with the same table descriptions as on Aurora (table level only, as before). The rows, traps and expected answers are unchanged. Both scoring modes now run all SQL through AWS Context (`ExecuteSql` and agentic retrieval), and the Data API workaround is gone.

Run in this order:

```powershell
$env:PYTHONUTF8 = "1"
.\.venv\Scripts\python.exe scripts\setup_aws.py run glue-tables            # Parquet + Glue tables
.\.venv\Scripts\python.exe scripts\setup_aws.py verify-glue                # every trap and answer query on Athena vs local
.\.venv\Scripts\python.exe scripts\setup_context.py run tester-access      # adds S3 read on glue/pulse/ for kestrel-tester
.\.venv\Scripts\python.exe scripts\setup_context.py run use-glue-tables    # new connection pulse-lab-glue-tables; swaps it in for Aurora; Agent Context rebuilds
.\.venv\Scripts\python.exe scripts\setup_context.py run retire-aurora      # deletes Aurora, the endpoints and Aurora-only access (asks you to type "retire aurora")
.\.venv\Scripts\python.exe scripts\make_answer_kit.py --agent-context-id ac-b99513fb892c4fffa56d079ea8395006
```

Record the rebuild time printed by `use-glue-tables`, and the new entity count. Retiring Aurora stops the endpoint cost (~0.05 USD/hour).
