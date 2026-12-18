"""Module 3 prerequisites for the Pulse lab Agent Context (us-east-1, all tagged project=pulse-lab).

Run after setup_aws.py. These steps prepare what the AWS Context console needs; the connections and the
Agent Context itself are created by hand in the console (see docs/module3.md).

    $env:PYTHONUTF8 = "1"
    .\\.venv\\Scripts\\python.exe scripts\\setup_context.py plan
    .\\.venv\\Scripts\\python.exe scripts\\setup_context.py status
    .\\.venv\\Scripts\\python.exe scripts\\setup_context.py run endpoints            # costs money: asks first
    .\\.venv\\Scripts\\python.exe scripts\\setup_context.py run endpoints --remove   # delete them to stop the cost
    .\\.venv\\Scripts\\python.exe scripts\\setup_context.py run all                  # every step below except --remove

Sources: AWS Context User Guide pages aurora-redshift-rds-source, glue-data-catalog-source, unstructured-connect-kb;
Amazon Bedrock User Guide pages kb-managed-create, kb-managed-ds-googledrive-connect, kb-managed-ds-webcrawler,
kb-permissions. Two request shapes are assembled from those pages rather than copied from an example (Google Drive
OAuth parameters, Web Crawler sitemap); if AWS rejects one, the step says so and the console is the fallback.
"""
import argparse
import json
import time

from lab_aws import C, TAGS_DICT, TAGS_LIST, ClientError, Lab, code, confirm, load_state, save_state, say
from setup_aws import READER_CREDS_NAME, TESTER_IAM_ROLE, GLUE_CONN_ROLE, ec2_tagspec

ENDPOINT_SERVICES = ["kms", "sts", "glue", "logs", "secretsmanager"]   # Interface; S3 Gateway exists already
GLUE_INGEST_ROLE = "pulse-lab-context-glue-ingest"
KB_INGEST_ROLE = "pulse-lab-context-kb-ingest"
KB_ROLE = "pulse-lab-kb-role"
KB_NAME = "pulse-lab-kb"
DS_DRIVE = "pulse-lab-google-drive"
DS_WEB = "pulse-lab-website"
TESTER_CONTEXT_POLICY = "pulse-lab-context-access"

STEPS = [
    ("endpoints", "Interface VPC endpoints kms, sts, glue, logs, secretsmanager in the Glue connection's subnet "
                  "(one AZ). AWS Context needs them to reach the private Aurora cluster (no NAT)",
     "5 x 0.01 USD/hour = ~0.05 USD/hour, ~36.50 USD/month while they exist, + 0.01 USD/GB. "
     "Remove between rounds with --remove"),
    ("readonly-connection", "Point Glue connection pulse-lab-aurora at the read-only login pulse-lab/aurora-reader, "
                            "so SQL run through AWS Context can't change data", "free"),
    ("ingestion-roles", f"IAM roles {GLUE_INGEST_ROLE} (Glue sends catalog metadata to AWS Context) and "
                        f"{KB_INGEST_ROLE} (Bedrock sends document entities to AWS Context)", "free"),
    ("knowledge-base", f"Bedrock managed knowledge base {KB_NAME} (role {KB_ROLE}) with two data sources: Google "
                       f"Drive (OAuth, your 3 folders) and the website (Web Crawler, sitemap); first sync of both",
     "index storage 5 USD per GB of raw data per month (this lab: well under 1 MB, < 0.01 USD); "
     "managed parsing and embeddings 0 USD; Retrieve 1 USD per 1,000 calls"),
    ("tester-access", f"Inline policy {TESTER_CONTEXT_POLICY} on {TESTER_IAM_ROLE} (Aurora through the Glue "
                      "connection, S3 Tables reads, knowledge base retrieval) + Lake Formation SELECT on the usage "
                      "table. Its existing context:* policy already covers the Agent Context", "free"),
]


# ------------------------------------------------------------------ helpers
def ensure_role(lab, name, trust, policy, description):
    iam = lab.c("iam")
    try:
        arn = iam.create_role(RoleName=name, AssumeRolePolicyDocument=json.dumps(trust), Tags=TAGS_LIST,
                              Description=description)["Role"]["Arn"]
        say(f"  created IAM role {name}")
        new = True
    except ClientError as e:
        if code(e) != "EntityAlreadyExists":
            raise
        arn = iam.get_role(RoleName=name)["Role"]["Arn"]
        iam.update_assume_role_policy(RoleName=name, PolicyDocument=json.dumps(trust))
        say(f"  IAM role {name} exists; policies refreshed")
        new = False
    iam.put_role_policy(RoleName=name, PolicyName=name, PolicyDocument=json.dumps(policy))
    return arn, new


def service_trust(lab, service, source_arn=None):
    cond = {"StringEquals": {"aws:SourceAccount": lab.account}}
    if source_arn:
        cond["ArnLike"] = {"aws:SourceArn": source_arn}
    return {"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Principal": {"Service": service},
                                                    "Action": "sts:AssumeRole", "Condition": cond}]}


def secret_arn(lab, name):
    return lab.c("secretsmanager").describe_secret(SecretId=name)["ARN"]


def find_kb(lab):
    ba = lab.c("bedrock-agent")
    for page in ba.get_paginator("list_knowledge_bases").paginate():
        for kb in page["knowledgeBaseSummaries"]:
            if kb["name"] == KB_NAME:
                return ba.get_knowledge_base(knowledgeBaseId=kb["knowledgeBaseId"])["knowledgeBase"]
    return None


def data_sources(lab, kb_id):
    out = {}
    for page in lab.c("bedrock-agent").get_paginator("list_data_sources").paginate(knowledgeBaseId=kb_id):
        for ds in page["dataSourceSummaries"]:
            out[ds["name"]] = ds
    return out


def lab_endpoints(lab, state):
    eps = lab.c("ec2").describe_vpc_endpoints(Filters=[{"Name": "vpc-id", "Values": [state["vpc_id"]]}])["VpcEndpoints"]
    return {e["ServiceName"].rsplit(".", 1)[-1]: e for e in eps
            if e["VpcEndpointType"] == "Interface" and e["State"] not in ("deleted", "deleting")}


# ------------------------------------------------------------------ steps
def step_endpoints(lab, state, args):
    ec2 = lab.c("ec2")
    have = lab_endpoints(lab, state)
    if args.remove:
        ids = [e["VpcEndpointId"] for e in have.values()]
        if not ids:
            say("  no interface endpoints to remove")
            return
        ec2.delete_vpc_endpoints(VpcEndpointIds=ids)
        say(f"  deleting {len(ids)} interface endpoints ({', '.join(sorted(have))}); the hourly cost stops. "
            "AWS Context can't reach Aurora until you run this step again")
        return
    missing = [s for s in ENDPOINT_SERVICES if s not in have]
    if not missing:
        say(f"  all {len(ENDPOINT_SERVICES)} interface endpoints exist")
        return
    if not confirm(f"Create {len(missing)} interface endpoints ({', '.join(missing)})? About {0.01 * len(missing):.2f} "
                   f"USD/hour (~{7.3 * len(missing):.2f} USD/month) until removed.", args.yes):
        raise SystemExit("Stopped.")
    for svc in missing:
        ep = ec2.create_vpc_endpoint(
            VpcEndpointType="Interface", VpcId=state["vpc_id"], ServiceName=f"com.amazonaws.{lab.region}.{svc}",
            SubnetIds=[state["subnet_ids"][0]], SecurityGroupIds=[state["sg_glue"]], PrivateDnsEnabled=True,
            TagSpecifications=ec2_tagspec("vpc-endpoint", f"pulse-lab-{svc}"))["VpcEndpoint"]
        say(f"  created {svc} endpoint {ep['VpcEndpointId']}")
    say("  they take 1–2 minutes to become available. The Glue security group already allows HTTPS from itself")


def step_readonly_connection(lab, state, args):
    glue, iam = lab.c("glue"), lab.c("iam")
    reader = secret_arn(lab, READER_CREDS_NAME)
    # 1. let the Glue connection role read the reader login (keep the admin one so the old setup still works)
    pol = iam.get_role_policy(RoleName=GLUE_CONN_ROLE, PolicyName="pulse-lab-glue-connection")["PolicyDocument"]
    for st in pol["Statement"]:
        if st.get("Sid") == "ReadAuroraCredentials":
            res = st["Resource"] if isinstance(st["Resource"], list) else [st["Resource"]]
            if reader not in res:
                st["Resource"] = res + [reader]
    iam.put_role_policy(RoleName=GLUE_CONN_ROLE, PolicyName="pulse-lab-glue-connection", PolicyDocument=json.dumps(pol))
    # 2. switch the connection's login
    c = glue.get_connection(Name=lab.names["glue_connection"], HidePassword=True)["Connection"]
    if c.get("AuthenticationConfiguration", {}).get("SecretArn") == reader:
        say(f"  Glue connection already uses {READER_CREDS_NAME}")
        return
    pcr = c["PhysicalConnectionRequirements"]
    conn_input = {
        "Name": c["Name"], "Description": c.get("Description", ""), "ConnectionType": c["ConnectionType"],
        "ConnectionProperties": c["ConnectionProperties"],
        "AuthenticationConfiguration": {"AuthenticationType": "BASIC", "SecretArn": reader},
        "PhysicalConnectionRequirements": {k: pcr[k] for k in ("SubnetId", "SecurityGroupIdList", "AvailabilityZone")},
        "ValidateCredentials": False}
    for attempt in range(18):              # Glue checks the secret with the role; the IAM change can take minutes
        try:
            glue.update_connection(Name=c["Name"], ConnectionInput=conn_input)
            break
        except ClientError as e:
            if attempt == 17 or code(e) != "InvalidInputException" or "not authorized" not in str(e):
                raise
            say(f"  ...the role can't read the reader login yet, waiting for the IAM change ({(attempt + 1) * 10} s)")
            time.sleep(10)
    status = glue.get_connection(Name=c["Name"], HidePassword=True)["Connection"].get("Status")
    say(f"  Glue connection {c['Name']} now logs in as pulse_reader (read-only); status {status}")


def step_ingestion_roles(lab, state, args):
    a, r = lab.account, lab.region
    glue_arn, _ = ensure_role(
        lab, GLUE_INGEST_ROLE, service_trust(lab, "glue.amazonaws.com"),
        {"Version": "2012-10-17", "Statement": [
            {"Sid": "IngestIntoAgentContexts", "Effect": "Allow", "Action": ["context:IngestAgentContext"],
             "Resource": f"arn:aws:context:{r}:{a}:agent-context/*"},
            {"Sid": "SendCatalogMetadata", "Effect": "Allow", "Action": ["glue:SendMetadata"],
             "Resource": [f"arn:aws:glue:{r}:{a}:catalog", f"arn:aws:glue:{r}:{a}:catalog/*"]}]},
        "Pulse lab: Glue sends Data Catalog metadata to AWS Context")
    kb_arn, _ = ensure_role(
        lab, KB_INGEST_ROLE, service_trust(lab, "bedrock.amazonaws.com"),
        {"Version": "2012-10-17", "Statement": [
            {"Sid": "IngestIntoAgentContexts", "Effect": "Allow", "Action": ["context:IngestAgentContext"],
             "Resource": f"arn:aws:context:{r}:{a}:agent-context/*"},
            {"Sid": "SendDocumentEntities", "Effect": "Allow", "Action": ["bedrock:SendKnowledgeBaseEntities"],
             "Resource": f"arn:aws:bedrock:{r}:{a}:knowledge-base/*"}]},
        "Pulse lab: Bedrock sends knowledge base entities to AWS Context")
    state.update(glue_ingest_role_arn=glue_arn, kb_ingest_role_arn=kb_arn)
    say("  pick these two roles as the ingestion roles when you create the connections in the console")


def drive_params(secret):
    return {"type": "GOOGLEDRIVE", "version": "1", "aclEnabled": False,
            "connectionConfiguration": {"secretArn": secret, "authType": "OAUTH2"},
            "dataEntityConfiguration": {"crawlMyDrive": True, "crawlSharedWithMe": False, "crawlSharedDrives": False},
            "filterConfiguration": {"inclusionFolderIds": list(C.DRIVE_FOLDER_IDS.values())}}


def web_params(sitemap):
    return {"type": "WEB", "version": "1",
            "connectionConfiguration": {"siteMapUrls": [sitemap], "authType": "NO_AUTH"},
            "crawlConfiguration": {"crawlDepth": 1, "maxLinksPerUrl": 50, "maxCrawledUrlsPerMinute": 10,
                                   "syncScope": "DOMAINS_ONLY", "crawlAttachments": False}}


def run_sync(lab, kb_id, sources):
    ba = lab.c("bedrock-agent")
    jobs = {}
    for name, ds in sources.items():
        for _ in range(60):                # a new data source is CREATING for a minute or two
            status = ba.get_data_source(knowledgeBaseId=kb_id, dataSourceId=ds["dataSourceId"])["dataSource"]["status"]
            if status != "CREATING":
                break
            say(f"  ...waiting for data source {name} to be ready ({status})")
            time.sleep(10)
        try:
            jobs[name] = ba.start_ingestion_job(knowledgeBaseId=kb_id, dataSourceId=ds["dataSourceId"])["ingestionJob"]
            say(f"  started sync of {name}")
        except ClientError as e:
            say(f"  could not start sync of {name}: {e}")
    deadline = time.time() + 1800
    while jobs and time.time() < deadline:
        time.sleep(20)
        for name, job in list(jobs.items()):
            j = ba.get_ingestion_job(knowledgeBaseId=kb_id, dataSourceId=job["dataSourceId"],
                                     ingestionJobId=job["ingestionJobId"])["ingestionJob"]
            if j["status"] in ("COMPLETE", "FAILED", "STOPPED"):
                s = j.get("statistics", {})
                say(f"  {name}: {j['status']} — scanned {s.get('numberOfDocumentsScanned', 0)}, indexed "
                    f"{s.get('numberOfNewDocumentsIndexed', 0) + s.get('numberOfModifiedDocumentsIndexed', 0)}, "
                    f"failed {s.get('numberOfDocumentsFailed', 0)}")
                for reason in j.get("failureReasons", [])[:5]:
                    say(f"    reason: {reason[:300]}")
                del jobs[name]
    for name in jobs:
        say(f"  {name}: still running after 30 minutes; check it in the Bedrock console")


def step_knowledge_base(lab, state, args):
    a, r = lab.account, lab.region
    ba = lab.c("bedrock-agent")
    if "site_domain" not in state:
        raise SystemExit("Run setup_aws.py run website first (the crawler needs the site's URL).")
    drive_secret = secret_arn(lab, C.DRIVE_SECRET_NAME)
    kb = find_kb(lab)
    if not kb:
        role_arn, new = ensure_role(
            lab, KB_ROLE, service_trust(lab, "bedrock.amazonaws.com", f"arn:aws:bedrock:{r}:{a}:knowledge-base/*"),
            {"Version": "2012-10-17", "Statement": [
                {"Sid": "ListModels", "Effect": "Allow",
                 "Action": ["bedrock:ListFoundationModels", "bedrock:ListCustomModels"], "Resource": "*"},
                {"Sid": "EmbedDocuments", "Effect": "Allow", "Action": ["bedrock:InvokeModel"],
                 "Resource": f"arn:aws:bedrock:{r}::foundation-model/*"},
                {"Sid": "ReadDriveConnectorCredentials", "Effect": "Allow",
                 "Action": ["secretsmanager:GetSecretValue"], "Resource": [drive_secret]}]},
            "Pulse lab: Bedrock managed knowledge base (Google Drive + website)")
        if new:
            time.sleep(15)
        kb = ba.create_knowledge_base(
            name=KB_NAME, roleArn=role_arn, tags=TAGS_DICT,
            description="Pulse lab (fictional company): product docs from Google Drive and the public website",
            knowledgeBaseConfiguration={"type": "MANAGED",
                                        "managedKnowledgeBaseConfiguration": {"embeddingModelType": "MANAGED"}},
        )["knowledgeBase"]
        say(f"  created managed knowledge base {KB_NAME} ({kb['knowledgeBaseId']}); waiting for it to become active")
        for _ in range(60):
            kb = ba.get_knowledge_base(knowledgeBaseId=kb["knowledgeBaseId"])["knowledgeBase"]
            if kb["status"] in ("ACTIVE", "FAILED"):
                break
            time.sleep(10)
        if kb["status"] != "ACTIVE":
            raise SystemExit(f"Knowledge base status {kb['status']}: {kb.get('failureReasons')}")
    else:
        say(f"  knowledge base {KB_NAME} exists ({kb['knowledgeBaseId']}, {kb['status']})")
    kb_id = kb["knowledgeBaseId"]
    state.update(kb_id=kb_id, kb_arn=kb["knowledgeBaseArn"])
    save_state(state)

    sitemap = f"https://{state['site_domain']}/sitemap.xml"
    have = data_sources(lab, kb_id)
    for name, params, desc in [(DS_DRIVE, drive_params(drive_secret), "Google Drive folder Pulse Product (lab) (OAuth)"),
                               (DS_WEB, web_params(sitemap), f"Pulse website from {sitemap}")]:
        if name in have:
            say(f"  data source {name} exists")
            continue
        try:
            ds = ba.create_data_source(knowledgeBaseId=kb_id, name=name, description=desc, dataDeletionPolicy="DELETE",
                                       dataSourceConfiguration={"type": "MANAGED_KNOWLEDGE_BASE_CONNECTOR",
                                                                "managedKnowledgeBaseConnectorConfiguration":
                                                                    {"connectorParameters": params}})["dataSource"]
            have[name] = ds
            say(f"  created data source {name} ({ds['dataSourceId']})")
        except ClientError as e:
            say(f"  FAILED to create data source {name}: {code(e)}: {str(e)[:400]}")
            say("    Fallback: add it in the Bedrock console (docs/module3.md, step 2), then re-run this step to sync.")
    state["kb_data_sources"] = {k: v["dataSourceId"] for k, v in have.items()}
    save_state(state)
    if have:
        run_sync(lab, kb_id, have)


def step_kb_sync(lab, state, args):
    kb = find_kb(lab)
    if not kb:
        raise SystemExit("No knowledge base yet: run the knowledge-base step.")
    run_sync(lab, kb["knowledgeBaseId"], data_sources(lab, kb["knowledgeBaseId"]))


def step_tester_access(lab, state, args):
    a, r, n = lab.account, lab.region, lab.names
    kb = find_kb(lab)
    statements = [
        {"Sid": "AuroraThroughGlueConnection", "Effect": "Allow", "Action": ["glue:GetConnection", "glue:ManagedConnector"],
         "Resource": [f"arn:aws:glue:{r}:{a}:catalog", f"arn:aws:glue:{r}:{a}:connection/{n['glue_connection']}"]},
        {"Sid": "ReadPulseGlueTables", "Effect": "Allow", "Action": ["s3:GetObject"],
         "Resource": f"arn:aws:s3:::{n['data_bucket']}/glue/pulse/*"},
        {"Sid": "ListPulseGlueTables", "Effect": "Allow", "Action": ["s3:ListBucket", "s3:GetBucketLocation"],
         "Resource": f"arn:aws:s3:::{n['data_bucket']}",
         "Condition": {"StringLike": {"s3:prefix": ["glue/pulse/*", "glue/pulse/"]}}},
        {"Sid": "ReadUsageTable", "Effect": "Allow",
         "Action": ["s3tables:GetTableBucket", "s3tables:GetNamespace", "s3tables:GetTable",
                    "s3tables:GetTableMetadataLocation", "s3tables:GetTableData"],
         "Resource": [lab.table_bucket_arn, f"{lab.table_bucket_arn}/table/*"]},
    ]
    if kb:
        statements.append({"Sid": "RetrieveFromKnowledgeBase", "Effect": "Allow",
                           "Action": ["bedrock:Retrieve", "bedrock:GetDocumentContent", "bedrock:GetKnowledgeBase"],
                           "Resource": kb["knowledgeBaseArn"]})
    else:
        say("  note: no knowledge base yet, so no Bedrock permissions added; re-run after the knowledge-base step")
    iam = lab.c("iam")
    iam.put_role_policy(RoleName=TESTER_IAM_ROLE, PolicyName=TESTER_CONTEXT_POLICY,
                        PolicyDocument=json.dumps({"Version": "2012-10-17", "Statement": statements}))
    say(f"  put inline policy {TESTER_CONTEXT_POLICY} on {TESTER_IAM_ROLE}")
    tester_arn = iam.get_role(RoleName=TESTER_IAM_ROLE)["Role"]["Arn"]
    cat = f"{a}:{lab.s3tables_catalog}"
    lf = lab.c("lakeformation")
    for resource, perms in [({"Database": {"CatalogId": cat, "Name": n["namespace"]}}, ["DESCRIBE"]),
                            ({"Table": {"CatalogId": cat, "DatabaseName": n["namespace"], "Name": n["usage_table"]}},
                             ["SELECT", "DESCRIBE"])]:
        lf.grant_permissions(Principal={"DataLakePrincipalIdentifier": tester_arn}, Resource=resource, Permissions=perms)
    say(f"  granted Lake Formation DESCRIBE on {n['namespace']} and SELECT on {n['usage_table']} to {TESTER_IAM_ROLE}")
    state.update(tester_context_policy=TESTER_CONTEXT_POLICY)


AURORA_CONNECTION = "pulse-lab-aurora-catalog"


def find_context_connection(lab, name):
    ctx = lab.c("context")
    for page in ctx.get_paginator("list_connections").paginate():
        for c in page["items"]:
            if c["name"] == name:
                return ctx.get_connection(connectionId=c["id"])
    return None


def step_map_aurora(lab, state, args):
    """Map database `pulse` on the Aurora cluster to Glue connection pulse-lab-aurora, so AWS Context can query it
    (without a mapping, AWS Context ingests the database as metadata only)."""
    a, r, n = lab.account, lab.region, lab.names
    conn = find_context_connection(lab, AURORA_CONNECTION)
    if not conn:
        raise SystemExit(f"No AWS Context connection named {AURORA_CONNECTION}: create it in the console first.")
    path = [{"level": "rdsInstance", "id": state["cluster_arn"]}, {"level": "rdsDatabase", "id": n["database"]}]
    glue_arn = f"arn:aws:glue:{r}:{a}:connection/{n['glue_connection']}"
    if any(m.get("glueConnectionArn") == glue_arn for m in conn.get("glueConnectionMappings") or []):
        say(f"  {AURORA_CONNECTION} already maps database {n['database']} to {n['glue_connection']}")
        return
    lab.c("context").update_connection(connectionId=conn["id"], scope={"selectors": [{"path": path}]},
                                       ingestionConfig=conn["ingestionConfig"],
                                       glueConnectionMappings=[{"path": path, "glueConnectionArn": glue_arn}])
    say(f"  updated {AURORA_CONNECTION}: scope = cluster {n['cluster']} > database {n['database']}, "
        f"mapped to Glue connection {n['glue_connection']}")
    for _ in range(60):
        time.sleep(10)
        c = lab.c("context").get_connection(connectionId=conn["id"])
        if c["status"] in ("ACTIVE", "FAILED"):
            break
        say(f"  ...{c['status']} {c.get('subStatus') or ''}")
    say(f"  status {c['status']} {c.get('subStatus') or ''} {c.get('failure') or ''}")


GLUE_TABLES_CONNECTION = "pulse-lab-glue-tables"
AGENT_CONTEXT = "pulse-product-truth"


def find_agent_context(lab):
    ctx = lab.c("context")
    for page in ctx.get_paginator("list_agent_contexts").paginate():
        for a in page["items"]:
            if a["name"] == AGENT_CONTEXT:
                return ctx.get_agent_context(agentContextId=a["id"])
    return None


def is_conn(connection_ref, conn):
    """Mappings name a connection by ID or by ARN."""
    return bool(conn) and (connection_ref in (conn["id"], conn["arn"]) or connection_ref.endswith("/" + conn["id"]))


def wait_context(lab, getter, what, timeout=3600):
    t0 = time.time()
    while True:
        obj = getter()
        if obj["status"] in ("ACTIVE", "FAILED"):
            return obj, int(time.time() - t0)
        if time.time() - t0 > timeout:
            raise SystemExit(f"{what} still {obj['status']} after {timeout // 60} minutes; check the console.")
        say(f"  ...{what} {obj['status']} ({int(time.time() - t0)} s)")
        time.sleep(30)


def step_use_glue_tables(lab, state, args):
    """Connect the Glue database `pulse` to AWS Context and swap it in for the Aurora connection."""
    a, r = lab.account, lab.region
    ctx = lab.c("context")
    if state.get("glue_db") != "pulse":
        raise SystemExit("Run setup_aws.py run glue-tables (and verify-glue) first.")
    conn = find_context_connection(lab, GLUE_TABLES_CONNECTION)
    if not conn:
        role = lab.c("iam").get_role(RoleName=GLUE_INGEST_ROLE)["Role"]["Arn"]
        conn = ctx.create_connection(
            name=GLUE_TABLES_CONNECTION, tags=TAGS_DICT, ingestionConfig={"roleArn": role},
            dataSource={"type": "GLUE_DATA_CATALOG", "location": {"arn": f"arn:aws:glue:{r}:{a}:catalog"}},
            scope={"selectors": [{"path": [{"level": "glueService", "id": "GLUE"},
                                           {"level": "glueDatabase", "id": "pulse"}]}]})
        say(f"  created AWS Context connection {GLUE_TABLES_CONNECTION} ({conn['id']}): Glue database pulse, "
            "caller credentials")
    conn, _ = wait_context(lab, lambda: ctx.get_connection(connectionId=conn["id"]), "connection")
    if conn["status"] != "ACTIVE":
        raise SystemExit(f"Connection failed: {conn.get('failure')}")
    ac = find_agent_context(lab)
    if not ac:
        raise SystemExit(f"No Agent Context named {AGENT_CONTEXT}.")
    aurora = find_context_connection(lab, AURORA_CONNECTION)
    mappings = [m for m in ac["connectionMappings"] if not is_conn(m["connectionId"], aurora)]
    have_glue = any(is_conn(m["connectionId"], conn) for m in mappings)
    if have_glue and len(mappings) == len(ac["connectionMappings"]):
        say(f"  {AGENT_CONTEXT} already uses {GLUE_TABLES_CONNECTION} and not the Aurora connection")
        return
    if not have_glue:
        mappings.append({"connectionId": conn["id"], "type": "GLUE_DATA_CATALOG",
                         "ontologyMappings": [{"ontologyId": f"arn:aws:context:{r}::ontology/data"}]})   # built-in: ARN form
    if not confirm(f"Update {AGENT_CONTEXT}: remove {AURORA_CONNECTION}, add {GLUE_TABLES_CONNECTION} (Data ontology)? "
                   "The Agent Context rebuilds.", args.yes):
        raise SystemExit("Stopped.")
    started = time.strftime("%H:%M:%S")
    ctx.update_agent_context(agentContextId=ac["id"], connectionMappings=mappings)
    say(f"  updated {AGENT_CONTEXT} at {started}; waiting for the rebuild")
    ac, secs = wait_context(lab, lambda: ctx.get_agent_context(agentContextId=ac["id"]), "Agent Context")
    say(f"  {AGENT_CONTEXT} is {ac['status']} after about {secs // 60} min {secs % 60} s")
    state.update(agent_context_id=ac["id"], glue_tables_connection_id=conn["id"])


def step_retire_aurora(lab, state, args):
    """Delete what only Aurora needed. Keeps the VPC, subnets and security groups (free) for the final cleanup."""
    n = lab.names
    ctx, rds, iam, glue, sm = lab.c("context"), lab.c("rds"), lab.c("iam"), lab.c("glue"), lab.c("secretsmanager")
    ac = find_agent_context(lab)
    aurora = find_context_connection(lab, AURORA_CONNECTION)
    if ac and aurora and any(is_conn(m["connectionId"], aurora) for m in ac["connectionMappings"]):
        raise SystemExit(f"{AGENT_CONTEXT} still uses {AURORA_CONNECTION}: run use-glue-tables first.")
    say("This deletes, permanently:")
    say(f"  - AWS Context connection {AURORA_CONNECTION}" if aurora else "  - (no Aurora AWS Context connection)")
    say("  - the 5 interface VPC endpoints (stops ~0.05 USD/hour)")
    say(f"  - Aurora cluster {n['cluster']} and instance {n['instance']}, no final snapshot (data is in data/lab.duckdb)")
    say(f"  - secret {READER_CREDS_NAME} (7-day recovery window), the RDS-managed admin secret (with the cluster)")
    say(f"  - Glue connection {n['glue_connection']} and IAM role {GLUE_CONN_ROLE}")
    say(f"  - inline policy pulse-lab-aurora-read on {TESTER_IAM_ROLE}")
    if args.yes:
        pass
    elif input('Type "retire aurora" to continue: ').strip() != "retire aurora":
        raise SystemExit("Cancelled. Nothing was deleted.")
    if aurora:
        ctx.delete_connection(connectionId=aurora["id"])
        say(f"  deleting AWS Context connection {AURORA_CONNECTION}")
    have = lab_endpoints(lab, state)
    if have:
        lab.c("ec2").delete_vpc_endpoints(VpcEndpointIds=[e["VpcEndpointId"] for e in have.values()])
        say(f"  deleting {len(have)} interface endpoints")
    try:
        rds.delete_db_instance(DBInstanceIdentifier=n["instance"], SkipFinalSnapshot=True, DeleteAutomatedBackups=True)
        say(f"  deleting instance {n['instance']} (takes several minutes)")
        rds.get_waiter("db_instance_deleted").wait(DBInstanceIdentifier=n["instance"],
                                                   WaiterConfig={"Delay": 30, "MaxAttempts": 60})
    except ClientError as e:
        if code(e) != "DBInstanceNotFound":
            raise
    try:
        rds.delete_db_cluster(DBClusterIdentifier=n["cluster"], SkipFinalSnapshot=True)
        say(f"  deleting cluster {n['cluster']}")
    except ClientError as e:
        if code(e) != "DBClusterNotFoundFault":
            raise
    try:
        sm.delete_secret(SecretId=READER_CREDS_NAME, RecoveryWindowInDays=7)
        say(f"  scheduled {READER_CREDS_NAME} for deletion in 7 days")
    except ClientError as e:
        if code(e) != "ResourceNotFoundException":
            raise
    try:
        glue.delete_connection(ConnectionName=n["glue_connection"])
        say(f"  deleted Glue connection {n['glue_connection']}")
    except ClientError as e:
        if code(e) != "EntityNotFoundException":
            raise
    for role, policies in ((GLUE_CONN_ROLE, None), (TESTER_IAM_ROLE, ["pulse-lab-aurora-read"])):
        try:
            for pol in policies or iam.list_role_policies(RoleName=role)["PolicyNames"]:
                iam.delete_role_policy(RoleName=role, PolicyName=pol)
            if policies is None:
                iam.delete_role(RoleName=role)
            say(f"  removed {'role ' + role if policies is None else 'policy pulse-lab-aurora-read from ' + role}")
        except ClientError as e:
            if code(e) != "NoSuchEntity":
                raise
    for k in ("cluster_arn", "cluster_endpoint", "reader_creds_arn", "db_master_credentials_arn"):
        state.pop(k, None)
    state["aurora_retired"] = True
    say("  Aurora retired. The VPC, subnets and security groups stay until cleanup_aws.py (they cost nothing).")


STEP_FUNCS = {"use-glue-tables": step_use_glue_tables, "retire-aurora": step_retire_aurora,
              "map-aurora": step_map_aurora, "endpoints": step_endpoints, "readonly-connection": step_readonly_connection,
              "ingestion-roles": step_ingestion_roles, "knowledge-base": step_knowledge_base,
              "tester-access": step_tester_access, "kb-sync": step_kb_sync}


# ------------------------------------------------------------------ plan / status
def cmd_plan():
    say("Module 3 prerequisites (us-east-1, tagged project=pulse-lab). Run with: setup_context.py run <step>|all\n")
    for name, what, cost in STEPS:
        say(f"  {name:20s} {what}\n  {'':20s} cost: {cost}\n")
    say("  kb-sync              re-sync both knowledge base data sources (after you change Drive files or the site)")
    say("  use-glue-tables      connect Glue database pulse to AWS Context and swap it in for Aurora (rebuilds)")
    say("  retire-aurora        delete the Aurora cluster, endpoints, Glue connection and Aurora-only access (asks)")
    say(f"  map-aurora           after creating {AURORA_CONNECTION} in the console: map database pulse to the Glue")
    say("                       connection, so AWS Context can query Aurora instead of reading metadata only")
    say("\nThe endpoints add ~36.50 USD/month to the ~3-8 USD/month of setup_aws.py. They stay on for the whole testing")
    say("period and are removed with 'run endpoints --remove' once the findings document is written.")
    say("\nThen create the connections and the Agent Context in the AWS Context console: docs/module3.md.")


def cmd_status(lab, state):
    def show(label, ok, extra=""):
        say(f"  {'[x]' if ok else '[ ]'} {label} {extra}")
    have = lab_endpoints(lab, state)
    show("Interface endpoints", all(s in have for s in ENDPOINT_SERVICES),
         ", ".join(f"{s}:{have[s]['State']}" for s in ENDPOINT_SERVICES if s in have) or "none (no hourly cost)")
    c = lab.c("glue").get_connection(Name=lab.names["glue_connection"], HidePassword=True)["Connection"]
    ro = c.get("AuthenticationConfiguration", {}).get("SecretArn", "").split(":secret:")[-1].startswith(READER_CREDS_NAME)
    show("Glue connection uses the read-only login", ro, c.get("Status", ""))
    iam = lab.c("iam")
    for role in (GLUE_INGEST_ROLE, KB_INGEST_ROLE):
        try:
            show(f"Ingestion role {role}", True, iam.get_role(RoleName=role)["Role"]["Arn"].split(":")[-1])
        except ClientError:
            show(f"Ingestion role {role}", False)
    kb = find_kb(lab)
    show("Knowledge base", bool(kb), f"{kb['knowledgeBaseId']} {kb['status']}" if kb else "")
    if kb:
        for name, ds in data_sources(lab, kb["knowledgeBaseId"]).items():
            show(f"  data source {name}", ds["status"] == "AVAILABLE", ds["status"])
    pol = TESTER_CONTEXT_POLICY in iam.list_role_policies(RoleName=TESTER_IAM_ROLE)["PolicyNames"]
    show(f"kestrel-tester access ({TESTER_CONTEXT_POLICY})", pol)
    ctx = lab.c("context")
    try:
        acs = ctx.list_agent_contexts().get("items", [])
        mine = [x for x in acs if x.get("name", "").startswith("pulse")]
        show("Agent Context", bool(mine), ", ".join(f"{x.get('name')} {x.get('id')} {x.get('status')}" for x in mine))
    except ClientError as e:
        show("Agent Context", False, f"(could not list: {code(e)})")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["plan", "status", "run"])
    ap.add_argument("step", nargs="?")
    ap.add_argument("--yes", action="store_true", help="don't ask before steps that cost money")
    ap.add_argument("--remove", action="store_true", help="with 'run endpoints': delete the interface endpoints")
    ap.add_argument("--profile", default=None)
    args = ap.parse_args()
    if args.command == "plan":
        return cmd_plan()
    lab = Lab(profile=args.profile) if args.profile else Lab()
    state = load_state()
    if "vpc_id" not in state:
        raise SystemExit("No .pulse-lab-state.json with the VPC: run setup_aws.py first.")
    say(f"Account ...{lab.account[-4:]}, region {lab.region}, role {lab.caller_arn.split('/')[1]}\n")
    if args.command == "status":
        return cmd_status(lab, state)
    order = [s for s, _, _ in STEPS]
    if args.step == "all":
        steps = order
    elif args.step in STEP_FUNCS:
        steps = [args.step]
    else:
        raise SystemExit(f"Unknown step {args.step!r}. Steps: "
                         f"{', '.join(order + ['kb-sync', 'map-aurora', 'use-glue-tables', 'retire-aurora'])}, all")
    for s in steps:
        say(f"== {s}")
        STEP_FUNCS[s](lab, state, args)
        save_state(state)
    say("\nDone.")


if __name__ == "__main__":
    main()
