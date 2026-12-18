"""Create the Pulse lab AWS resources for Modules 1 and 2 (us-east-1, all tagged project=pulse-lab).

    $env:PYTHONUTF8 = "1"
    .\\.venv\\Scripts\\python.exe scripts\\setup_aws.py plan              # what each step creates and costs (no AWS changes)
    .\\.venv\\Scripts\\python.exe scripts\\setup_aws.py status            # what exists now (read-only)
    .\\.venv\\Scripts\\python.exe scripts\\setup_aws.py run network       # run one step
    .\\.venv\\Scripts\\python.exe scripts\\setup_aws.py run all           # run every step in order
    .\\.venv\\Scripts\\python.exe scripts\\setup_aws.py verify            # compare AWS data with the local copy

Every step is safe to re-run: it skips what already exists. Steps that cost money or change account-wide settings
ask for confirmation first (add --yes to skip the questions). Resource IDs are kept in .pulse-lab-state.json.
No credentials are written anywhere: Aurora's password is managed by RDS in Secrets Manager.
"""
import argparse
from pathlib import Path
import json
import mimetypes
import time

from lab_aws import (C, ROOT, TAG_KEY, TAG_VALUE, TAGS_DICT, TAGS_LIST, ClientError, DataApi, Lab, athena, code,
                     confirm, data_api_param, load_state, save_state, say, wait_until)

VPC_CIDR = "10.42.0.0/16"
SUBNETS = [("10.42.1.0/24", "us-east-1a"), ("10.42.2.0/24", "us-east-1b")]
SERVERLESS = {"MinCapacity": 0.0, "MaxCapacity": 8.0, "SecondsUntilAutoPause": 300}   # AWS Context schema collection needs max >= min + 4 ACU of spare room; 4 was skipped
CACHING_OPTIMIZED = "658327ea-f89d-4fab-a63d-7e88639e58f6"   # AWS managed CloudFront cache policy
PULSE_TABLES = ["plans", "features", "plan_features", "add_ons", "releases", "customers", "customer_add_ons",
                "entitlement_overrides"]

STEPS = [
    ("network", "VPC 10.42.0.0/16, 2 private subnets (no internet gateway, no NAT), S3 gateway endpoint, 2 security groups", "free"),
    ("aurora", "Aurora PostgreSQL 16 Serverless v2 cluster + 1 writer: min 0 ACU (auto-pause after 5 min), max 8 ACU, private, Data API on, password managed by RDS", "~0.12 USD per ACU-hour while awake; ~0 while paused; storage ~0.10 USD/GB-month; RDS-managed password 0.40 USD/month"),
    ("load-aurora", "Create schema `pulse` (8 tables with comments) and load the generated rows through the Data API", "a few minutes of Aurora time (~0.05 USD)"),
    ("s3", "Data bucket (staging + Athena results), Athena workgroup `pulse-lab`, staging Glue database with the usage CSV", "< 0.05 USD/month"),
    ("s3tables-integration", "ACCOUNT-WIDE: enable S3 Tables integration with Glue/Lake Formation (IAM role, Lake Formation registration with federation, Glue catalog `s3tablescatalog`)", "free"),
    ("s3tables", "Table bucket `pulse-lab-usage`, namespace `pulse_usage`, Iceberg table `feature_usage_daily`, Lake Formation grants to you, load 162k rows with Athena, drop staging", "< 0.10 USD/month + ~0.01 USD Athena"),
    ("glue-connection", "IAM role `pulse-lab-glue-connection-role` (reads the Aurora password, creates network interfaces) + Glue connection `pulse-lab-aurora` (type POSTGRESQL, BASIC auth with the RDS-managed secret, in the private subnet)", "free"),
    ("reader-access", "Read-only database role `pulse_reader` (SELECT on schema pulse, read-only sessions), its login in Secrets Manager `pulse-lab/aurora-reader`, and inline policy `pulse-lab-aurora-read` on IAM role kestrel-context-tester (Data API on this cluster only)", "0.40 USD/month for the stored login"),
    ("glue-tables", "Glue database `pulse` (tagged) with the 8 Pulse tables as Parquet in the data bucket (prefix glue/pulse/), "
                    "with the same table descriptions as on Aurora. Replaces Aurora as the source AWS Context reads",
     "< 0.01 USD/month storage; Athena 5 USD per TB scanned (this data is ~1 MB)"),
    ("website", "PUBLIC website: private S3 bucket + CloudFront (HTTPS, origin access control), 13 pages, robots.txt, sitemap", "~0 USD (free tier); a few cents at most"),
]
OPTIONAL_STEPS = [
    ("sm-endpoint", "Secrets Manager interface endpoint in the VPC (only if the Glue connection can't reach Secrets Manager)", "~0.02 USD/hour = ~14.60 USD/month while it exists"),
]


# ================================================================== helpers
def name_tags(name):
    return TAGS_LIST + [{"Key": "Name", "Value": name}]


def ec2_tagspec(rtype, name):
    return [{"ResourceType": rtype, "Tags": name_tags(name)}]


def find_vpc(lab):
    vpcs = lab.c("ec2").describe_vpcs(Filters=[{"Name": "tag:Name", "Values": [lab.names["vpc"]]},
                                               {"Name": f"tag:{TAG_KEY}", "Values": [TAG_VALUE]}])["Vpcs"]
    return vpcs[0]["VpcId"] if vpcs else None


def find_sg(lab, vpc_id, name):
    sgs = lab.c("ec2").describe_security_groups(Filters=[{"Name": "vpc-id", "Values": [vpc_id]},
                                                         {"Name": "group-name", "Values": [name]}])["SecurityGroups"]
    return sgs[0]["GroupId"] if sgs else None


def get_cluster(lab):
    try:
        return lab.c("rds").describe_db_clusters(DBClusterIdentifier=lab.names["cluster"])["DBClusters"][0]
    except ClientError as e:
        if code(e) == "DBClusterNotFoundFault":
            return None
        raise


def bucket_exists(lab, bucket):
    try:
        lab.c("s3").head_bucket(Bucket=bucket, ExpectedBucketOwner=lab.account)
        return True
    except ClientError as e:
        if code(e) in ("404", "NoSuchBucket", "NotFound"):
            return False
        raise


def create_private_bucket(lab, bucket):
    if bucket_exists(lab, bucket):
        say(f"  bucket {bucket} exists")
        return
    lab.c("s3").create_bucket(Bucket=bucket)          # us-east-1: no LocationConstraint
    lab.c("s3").put_public_access_block(Bucket=bucket, PublicAccessBlockConfiguration={
        "BlockPublicAcls": True, "IgnorePublicAcls": True, "BlockPublicPolicy": True, "RestrictPublicBuckets": True})
    lab.c("s3").put_bucket_tagging(Bucket=bucket, Tagging={"TagSet": TAGS_LIST})
    lab.c("s3").put_bucket_encryption(Bucket=bucket, ServerSideEncryptionConfiguration={
        "Rules": [{"ApplyServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}}]})
    say(f"  created bucket {bucket} (private, encrypted, tagged)")


def table_bucket(lab):
    for b in lab.c("s3tables").list_table_buckets(prefix=lab.names["table_bucket"])["tableBuckets"]:
        if b["name"] == lab.names["table_bucket"]:
            return b
    return None


def s3tables_catalog_exists(lab):
    try:
        lab.c("glue").get_catalog(CatalogId="s3tablescatalog")
        return True
    except ClientError as e:
        if code(e) in ("EntityNotFoundException", "AccessDeniedException"):
            return False
        raise


def data_api(lab, state):
    cl = get_cluster(lab)
    if not cl:
        raise SystemExit("Aurora cluster not found. Run: setup_aws.py run aurora")
    return DataApi(lab, cl["DBClusterArn"], cl["MasterUserSecret"]["SecretArn"], lab.names["database"])


def local_db():
    from pulse_lab.sqlrun import connect
    return connect()


# ================================================================== steps
def step_network(lab, state, args):
    ec2 = lab.c("ec2")
    vpc_id = find_vpc(lab)
    if vpc_id:
        say(f"  VPC {vpc_id} exists")
    else:
        vpc_id = ec2.create_vpc(CidrBlock=VPC_CIDR, TagSpecifications=ec2_tagspec("vpc", lab.names["vpc"]))["Vpc"]["VpcId"]
        ec2.get_waiter("vpc_available").wait(VpcIds=[vpc_id])
        ec2.modify_vpc_attribute(VpcId=vpc_id, EnableDnsSupport={"Value": True})
        ec2.modify_vpc_attribute(VpcId=vpc_id, EnableDnsHostnames={"Value": True})
        say(f"  created VPC {vpc_id} ({VPC_CIDR})")
    state["vpc_id"] = vpc_id

    existing = {s["CidrBlock"]: s for s in ec2.describe_subnets(Filters=[{"Name": "vpc-id", "Values": [vpc_id]}])["Subnets"]}
    subnet_ids = []
    for i, (cidr, az) in enumerate(SUBNETS, start=1):
        if cidr in existing:
            subnet_ids.append(existing[cidr]["SubnetId"])
            continue
        sid = ec2.create_subnet(VpcId=vpc_id, CidrBlock=cidr, AvailabilityZone=az,
                                TagSpecifications=ec2_tagspec("subnet", f"pulse-lab-private-{i}"))["Subnet"]["SubnetId"]
        subnet_ids.append(sid)
        say(f"  created private subnet {sid} ({cidr}, {az})")
    state["subnet_ids"] = subnet_ids
    state["subnet_azs"] = [az for _, az in SUBNETS]

    rt = ec2.describe_route_tables(Filters=[{"Name": "vpc-id", "Values": [vpc_id]},
                                            {"Name": "association.main", "Values": ["true"]}])["RouteTables"][0]
    rt_id = rt["RouteTableId"]
    ec2.create_tags(Resources=[rt_id], Tags=name_tags("pulse-lab-private-rt"))
    eps = ec2.describe_vpc_endpoints(Filters=[{"Name": "vpc-id", "Values": [vpc_id]},
                                              {"Name": "service-name", "Values": [f"com.amazonaws.{lab.region}.s3"]}])["VpcEndpoints"]
    if eps:
        say(f"  S3 gateway endpoint {eps[0]['VpcEndpointId']} exists")
    else:
        ep = ec2.create_vpc_endpoint(VpcEndpointType="Gateway", VpcId=vpc_id, ServiceName=f"com.amazonaws.{lab.region}.s3",
                                     RouteTableIds=[rt_id], TagSpecifications=ec2_tagspec("vpc-endpoint", "pulse-lab-s3-gateway"))
        say(f"  created S3 gateway endpoint {ep['VpcEndpoint']['VpcEndpointId']} (free)")

    glue_sg = find_sg(lab, vpc_id, lab.names["sg_glue"])
    if not glue_sg:
        glue_sg = ec2.create_security_group(GroupName=lab.names["sg_glue"], VpcId=vpc_id,
                                            Description="Pulse lab: Glue/AWS Context network interfaces (self-referencing)",
                                            TagSpecifications=ec2_tagspec("security-group", lab.names["sg_glue"]))["GroupId"]
        ec2.authorize_security_group_ingress(GroupId=glue_sg, IpPermissions=[{
            "IpProtocol": "tcp", "FromPort": 0, "ToPort": 65535,
            "UserIdGroupPairs": [{"GroupId": glue_sg, "Description": "Glue requires a self-referencing rule"}]}])
        say(f"  created security group {glue_sg} ({lab.names['sg_glue']})")
    db_sg = find_sg(lab, vpc_id, lab.names["sg_db"])
    if not db_sg:
        db_sg = ec2.create_security_group(GroupName=lab.names["sg_db"], VpcId=vpc_id,
                                          Description="Pulse lab: Aurora PostgreSQL, reachable only from the Glue security group",
                                          TagSpecifications=ec2_tagspec("security-group", lab.names["sg_db"]))["GroupId"]
        ec2.authorize_security_group_ingress(GroupId=db_sg, IpPermissions=[{
            "IpProtocol": "tcp", "FromPort": 5432, "ToPort": 5432,
            "UserIdGroupPairs": [{"GroupId": glue_sg, "Description": "PostgreSQL from Glue/AWS Context"}]}])
        say(f"  created security group {db_sg} ({lab.names['sg_db']})")
    state.update(sg_glue=glue_sg, sg_db=db_sg, route_table_id=rt_id)


def step_aurora(lab, state, args):
    rds = lab.c("rds")
    if "vpc_id" not in state:
        raise SystemExit("Run the network step first.")
    cl = get_cluster(lab)
    if not cl:
        if not confirm("Create Aurora Serverless v2 (min 0 / max 8 ACU, auto-pause)? Costs ~0.12 USD per ACU-hour while awake.", args.yes):
            raise SystemExit("Stopped.")
        try:
            rds.create_db_subnet_group(DBSubnetGroupName=lab.names["db_subnet_group"],
                                       DBSubnetGroupDescription="Pulse lab private subnets",
                                       SubnetIds=state["subnet_ids"], Tags=TAGS_LIST)
        except ClientError as e:
            if code(e) != "DBSubnetGroupAlreadyExists":
                raise
        versions = [v["EngineVersion"] for v in rds.describe_db_engine_versions(Engine="aurora-postgresql")["DBEngineVersions"]
                    if v["EngineVersion"].startswith("16.") and "limitless" not in v["EngineVersion"]]
        version = max(versions, key=lambda v: tuple(int(x) for x in v.split(".")))
        say(f"  creating cluster {lab.names['cluster']} (aurora-postgresql {version})")
        rds.create_db_cluster(
            DBClusterIdentifier=lab.names["cluster"], Engine="aurora-postgresql", EngineVersion=version,
            DatabaseName=lab.names["database"], MasterUsername=lab.names["master_user"], ManageMasterUserPassword=True,
            DBSubnetGroupName=lab.names["db_subnet_group"], VpcSecurityGroupIds=[state["sg_db"]],
            StorageEncrypted=True, EnableHttpEndpoint=True, ServerlessV2ScalingConfiguration=SERVERLESS,
            BackupRetentionPeriod=1, DeletionProtection=False, CopyTagsToSnapshot=True, Tags=TAGS_LIST)
    else:
        say(f"  cluster {lab.names['cluster']} exists ({cl['Status']})")
    try:
        rds.describe_db_instances(DBInstanceIdentifier=lab.names["instance"])
        say(f"  instance {lab.names['instance']} exists")
    except ClientError as e:
        if code(e) != "DBInstanceNotFound":
            raise
        rds.create_db_instance(DBInstanceIdentifier=lab.names["instance"], DBInstanceClass="db.serverless",
                               Engine="aurora-postgresql", DBClusterIdentifier=lab.names["cluster"],
                               PubliclyAccessible=False, Tags=TAGS_LIST)
        say(f"  creating writer {lab.names['instance']} (db.serverless); this takes about 10 minutes")
    rds.get_waiter("db_instance_available").wait(DBInstanceIdentifier=lab.names["instance"],
                                                 WaiterConfig={"Delay": 30, "MaxAttempts": 60})
    cl = get_cluster(lab)
    state.update(cluster_arn=cl["DBClusterArn"], cluster_endpoint=cl["Endpoint"],
                 db_master_credentials_arn=cl["MasterUserSecret"]["SecretArn"], engine_version=cl["EngineVersion"])
    say(f"  Aurora ready: {cl['Endpoint']} (private), Data API {'on' if cl.get('HttpEndpointEnabled') else 'OFF'}")


def step_load_aurora(lab, state, args):
    from pulse_lab.sqlrun import split_statements
    api = data_api(lab, state)
    _, rows = api.query("SELECT COUNT(*) FROM information_schema.schemata WHERE schema_name = 'pulse'")
    if rows and rows[0][0]:
        if not args.reload:
            say("  schema pulse already exists (use --reload to drop and reload it)")
            return
        api.execute("DROP SCHEMA pulse CASCADE")
        say("  dropped schema pulse")
    schema_sql = (ROOT / "sql" / "schema.sql").read_text(encoding="utf-8")
    for _, stmt in split_statements(schema_sql):
        if "pulse_usage" in stmt:
            continue                       # usage lives in S3 Tables, not Aurora
        api.execute(stmt)
    say("  created schema pulse with 8 tables and comments")
    reapply_reader = reader_role_exists(api)
    con = local_db()
    for t in PULSE_TABLES:
        cur = con.execute(f"SELECT * FROM pulse.{t}")
        cols = [d[0] for d in cur.description]
        data = cur.fetchall()
        sql = f"INSERT INTO pulse.{t} ({', '.join(cols)}) VALUES ({', '.join(':' + c for c in cols)})"
        for i in range(0, len(data), 200):
            api.batch(sql, [[data_api_param(c, v) for c, v in zip(cols, row)] for row in data[i:i + 200]])
        say(f"  loaded pulse.{t}: {len(data)} rows")
    con.close()
    if reapply_reader:
        grant_reader(api)
        say(f"  re-applied read-only grants for {READER_ROLE}")
    verify_aurora_counts(lab, state)


def verify_aurora_counts(lab, state):
    api = data_api(lab, state)
    con = local_db()
    ok = True
    for t in PULSE_TABLES:
        remote = api.query(f"SELECT COUNT(*) FROM pulse.{t}")[1][0][0]
        local = con.execute(f"SELECT COUNT(*) FROM pulse.{t}").fetchone()[0]
        mark = "OK" if remote == local else "MISMATCH"
        ok &= remote == local
        say(f"  {mark:8s} pulse.{t:22s} Aurora {remote:>6} | local {local:>6}")
    con.close()
    return ok


def step_s3(lab, state, args):
    n = lab.names
    create_private_bucket(lab, n["data_bucket"])
    ath = lab.c("athena")
    try:
        ath.get_work_group(WorkGroup=n["workgroup"])
        say(f"  Athena workgroup {n['workgroup']} exists")
    except ClientError:
        ath.create_work_group(Name=n["workgroup"], Description="Pulse lab (AWS Context test)", Tags=TAGS_LIST,
                              Configuration={"ResultConfiguration": {"OutputLocation": f"s3://{n['data_bucket']}/athena-results/"},
                                             "EnforceWorkGroupConfiguration": True,
                                             "PublishCloudWatchMetricsEnabled": False,
                                             "EngineVersion": {"SelectedEngineVersion": "AUTO"}})
        say(f"  created Athena workgroup {n['workgroup']}")
    csv = C.DATA_DIR / "usage" / "feature_usage_daily.csv"
    if not csv.exists():
        raise SystemExit("data/usage/feature_usage_daily.csv not found. Run: python -m pulse_lab.build_all")
    lab.c("s3").upload_file(str(csv), n["data_bucket"], "staging/feature_usage_daily/feature_usage_daily.csv")
    say(f"  uploaded usage CSV to s3://{n['data_bucket']}/staging/feature_usage_daily/")
    try:
        lab.c("glue").create_database(DatabaseInput={"Name": n["staging_db"],
                                                     "Description": "Pulse lab staging (temporary; dropped after the S3 Tables load)"},
                                      Tags=TAGS_DICT)
        say(f"  created Glue database {n['staging_db']}")
    except ClientError as e:
        if code(e) != "AlreadyExistsException":
            raise
    athena(lab, f"""CREATE EXTERNAL TABLE IF NOT EXISTS {n['staging_db']}.{n['staging_table']} (
        usage_date date, customer_id string, flag_key string, event_count int, active_agents int)
        ROW FORMAT DELIMITED FIELDS TERMINATED BY ','
        LOCATION 's3://{n['data_bucket']}/staging/feature_usage_daily/'
        TBLPROPERTIES ('skip.header.line.count'='1')""", fetch=False)
    _, rows = athena(lab, f"SELECT COUNT(*) FROM {n['staging_db']}.{n['staging_table']}")
    say(f"  staging table rows: {rows[0][0]}")
    state.update(data_bucket=n["data_bucket"], workgroup=n["workgroup"])


def step_s3tables_integration(lab, state, args):
    if s3tables_catalog_exists(lab):
        say("  s3tablescatalog already exists in this account; nothing to do")
        state.setdefault("integration_created_by_lab", False)
        return
    say("  This enables S3 Tables integration with Glue and Lake Formation for the WHOLE ACCOUNT (us-east-1):")
    say("    - IAM role pulse-lab-S3TablesRoleForLakeFormation (Lake Formation reads table data with it)")
    say("    - Lake Formation registration of arn:aws:s3tables:us-east-1:<account>:bucket/* with federation")
    say("    - Glue catalog s3tablescatalog. Other people's S3 table buckets in this account would also appear in it,")
    say("      governed by Lake Formation grants. There are no other table buckets today.")
    if not confirm("Make this account-wide change?", args.yes):
        raise SystemExit("Stopped.")
    iam = lab.c("iam")
    role = lab.names["lf_role"]
    trust = {"Version": "2012-10-17", "Statement": [{
        "Effect": "Allow", "Principal": {"Service": "lakeformation.amazonaws.com"},
        "Action": ["sts:AssumeRole", "sts:SetSourceIdentity", "sts:SetContext"],
        "Condition": {"StringEquals": {"aws:SourceAccount": lab.account}}}]}
    perms = {"Version": "2012-10-17", "Statement": [{
        "Sid": "LakeFormationPermissionsForS3TableBucket", "Effect": "Allow",
        "Action": ["s3tables:ListTableBuckets", "s3tables:CreateTableBucket", "s3tables:GetTableBucket",
                   "s3tables:CreateNamespace", "s3tables:GetNamespace", "s3tables:ListNamespaces",
                   "s3tables:DeleteNamespace", "s3tables:DeleteTableBucket", "s3tables:CreateTable",
                   "s3tables:DeleteTable", "s3tables:GetTable", "s3tables:ListTables", "s3tables:RenameTable",
                   "s3tables:UpdateTableMetadataLocation", "s3tables:GetTableMetadataLocation",
                   "s3tables:GetTableData", "s3tables:PutTableData"],
        "Resource": [f"arn:aws:s3tables:{lab.region}:{lab.account}:bucket/*"]}]}
    try:
        role_arn = iam.create_role(RoleName=role, AssumeRolePolicyDocument=json.dumps(trust), Tags=TAGS_LIST,
                                   Description="Pulse lab: Lake Formation access to S3 table buckets")["Role"]["Arn"]
        iam.put_role_policy(RoleName=role, PolicyName="s3tables-access", PolicyDocument=json.dumps(perms))
        say(f"  created IAM role {role}")
        time.sleep(15)                     # IAM propagation
    except ClientError as e:
        if code(e) != "EntityAlreadyExists":
            raise
        role_arn = iam.get_role(RoleName=role)["Role"]["Arn"]
    resource = f"arn:aws:s3tables:{lab.region}:{lab.account}:bucket/*"
    try:
        lab.c("lakeformation").register_resource(ResourceArn=resource, RoleArn=role_arn, WithFederation=True)
        say("  registered S3 table buckets with Lake Formation (with federation)")
    except ClientError as e:
        if code(e) != "AlreadyExistsException":
            raise
    lab.c("glue").create_catalog(Name="s3tablescatalog", Tags=TAGS_DICT, CatalogInput={
        "FederatedCatalog": {"Identifier": resource, "ConnectionName": "aws:s3tables"},
        "CreateDatabaseDefaultPermissions": [], "CreateTableDefaultPermissions": [],
        "AllowFullTableExternalDataAccess": "True"})
    say("  created Glue catalog s3tablescatalog")
    state.update(integration_created_by_lab=True, lf_role_arn=role_arn)


def step_s3tables(lab, state, args):
    n = lab.names
    s3t = lab.c("s3tables")
    if not s3tables_catalog_exists(lab):
        raise SystemExit("Run the s3tables-integration step first.")
    tb = table_bucket(lab)
    if tb:
        arn = tb["arn"]
        say(f"  table bucket {n['table_bucket']} exists")
    else:
        arn = s3t.create_table_bucket(name=n["table_bucket"], tags=TAGS_DICT)["arn"]
        say(f"  created table bucket {n['table_bucket']}")
    try:
        s3t.create_namespace(tableBucketARN=arn, namespace=[n["namespace"]])
        say(f"  created namespace {n['namespace']}")
    except ClientError as e:
        if code(e) != "ConflictException":
            raise
    try:
        s3t.create_table(tableBucketARN=arn, namespace=n["namespace"], name=n["usage_table"], format="ICEBERG",
                         tags=TAGS_DICT, metadata={"iceberg": {"schema": {"fields": [
                             {"name": "usage_date", "type": "date", "required": True},
                             {"name": "customer_id", "type": "string", "required": True},
                             {"name": "flag_key", "type": "string", "required": True},
                             {"name": "event_count", "type": "int", "required": True},
                             {"name": "active_agents", "type": "int", "required": True}]}}})
        say(f"  created Iceberg table {n['namespace']}.{n['usage_table']}")
    except ClientError as e:
        if code(e) != "ConflictException":
            raise
    state["table_bucket_arn"] = arn

    # Lake Formation grants so you (the admin SSO role) can query and load it
    lf = lab.c("lakeformation")
    me = lab.caller_role_arn()
    cat = f"{lab.account}:{lab.s3tables_catalog}"
    for resource, perms in [
        ({"Database": {"CatalogId": cat, "Name": n["namespace"]}}, ["DESCRIBE"]),
        ({"Table": {"CatalogId": cat, "DatabaseName": n["namespace"], "Name": n["usage_table"]}}, ["ALL"]),
    ]:
        for attempt in range(6):
            try:
                lf.grant_permissions(Principal={"DataLakePrincipalIdentifier": me}, Resource=resource, Permissions=perms)
                break
            except ClientError as e:
                if attempt == 5 or code(e) not in ("EntityNotFoundException", "InvalidInputException"):
                    raise
                time.sleep(10)          # the new table can take a moment to appear in the federated catalog
    say("  granted Lake Formation access on the table to your SSO role")

    # Load with Athena from the staging table
    q = f'"{n["namespace"]}"."{n["usage_table"]}"'
    _, rows = athena(lab, f"SELECT COUNT(*) FROM {q}", catalog=lab.s3tables_catalog, database=n["namespace"])
    current = int(rows[0][0])
    local = local_db().execute("SELECT COUNT(*) FROM pulse_usage.feature_usage_daily").fetchone()[0]
    if current and not args.reload:
        say(f"  table already has {current} rows (local {local}); use --reload to replace them")
    else:
        if current:
            athena(lab, f"DELETE FROM {q}", catalog=lab.s3tables_catalog, database=n["namespace"], fetch=False)
        athena(lab, f'INSERT INTO {q} SELECT usage_date, customer_id, flag_key, event_count, active_agents '
                    f'FROM "awsdatacatalog"."{n["staging_db"]}"."{n["staging_table"]}"',
               catalog=lab.s3tables_catalog, database=n["namespace"], fetch=False)
        _, rows = athena(lab, f"SELECT COUNT(*) FROM {q}", catalog=lab.s3tables_catalog, database=n["namespace"])
        current = int(rows[0][0])
        say(f"  loaded {current} rows into S3 Tables ({'OK' if current == local else 'MISMATCH, local ' + str(local)})")
    # Table description: best effort. Athena (Trino) syntax for S3 Tables differs from Hive DDL, and either may be refused.
    desc = "Daily feature usage per customer for the last 90 days (one row per customer, feature and day with activity)."
    for sql in (f"COMMENT ON TABLE {q} IS '{desc}'",
                f"ALTER TABLE {q} SET TBLPROPERTIES ('comment'='{desc}')"):
        try:
            athena(lab, sql, catalog=lab.s3tables_catalog, database=n["namespace"], fetch=False)
            say("  set the table description")
            break
        except (RuntimeError, ClientError) as e:
            last = str(e).splitlines()[0][:140]
    else:
        say(f"  note: Athena would not set a table description on the S3 Tables table ({last}). Continuing.")
    if not args.keep_staging and current == local:
        athena(lab, f"DROP TABLE IF EXISTS {n['staging_db']}.{n['staging_table']}", fetch=False)
        try:
            lab.c("glue").delete_database(Name=n["staging_db"])
        except ClientError as e:
            if code(e) != "EntityNotFoundException":
                raise
        say(f"  dropped staging database {n['staging_db']} (the CSV stays in the data bucket)")


GLUE_CONN_ROLE = "pulse-lab-glue-connection-role"


def ensure_glue_connection_role(lab, state):
    """IAM role the Glue connection uses to read the Aurora password and create network interfaces in the VPC."""
    iam = lab.c("iam")
    trust = {"Version": "2012-10-17", "Statement": [{
        "Effect": "Allow", "Principal": {"Service": "glue.amazonaws.com"}, "Action": "sts:AssumeRole",
        "Condition": {"StringEquals": {"aws:SourceAccount": lab.account}}}]}
    policy = {"Version": "2012-10-17", "Statement": [
        {"Sid": "ReadAuroraCredentials", "Effect": "Allow",
         "Action": ["secretsmanager:GetSecretValue", "secretsmanager:DescribeSecret"],
         "Resource": [state["db_master_credentials_arn"]]},
        {"Sid": "NetworkInterfacesInPulseVpc", "Effect": "Allow",
         "Action": ["ec2:CreateNetworkInterface", "ec2:DeleteNetworkInterface", "ec2:DescribeNetworkInterfaces",
                    "ec2:DescribeSubnets", "ec2:DescribeSecurityGroups", "ec2:DescribeVpcs", "ec2:DescribeVpcAttribute",
                    "ec2:DescribeRouteTables", "ec2:DescribeVpcEndpoints", "ec2:DescribeAvailabilityZones",
                    "ec2:CreateTags", "ec2:DeleteTags"],
         "Resource": "*"},
        {"Sid": "ReadOwnConnection", "Effect": "Allow", "Action": ["glue:GetConnection"],
         "Resource": [f"arn:aws:glue:{lab.region}:{lab.account}:catalog",
                      f"arn:aws:glue:{lab.region}:{lab.account}:connection/{lab.names['glue_connection']}"]},
    ]}
    try:
        arn = iam.create_role(RoleName=GLUE_CONN_ROLE, AssumeRolePolicyDocument=json.dumps(trust), Tags=TAGS_LIST,
                              Description="Pulse lab: Glue connection to Aurora (read DB password, VPC network interfaces)")["Role"]["Arn"]
        say(f"  created IAM role {GLUE_CONN_ROLE}")
        new = True
    except ClientError as e:
        if code(e) != "EntityAlreadyExists":
            raise
        arn = iam.get_role(RoleName=GLUE_CONN_ROLE)["Role"]["Arn"]
        new = False
    iam.put_role_policy(RoleName=GLUE_CONN_ROLE, PolicyName="pulse-lab-glue-connection", PolicyDocument=json.dumps(policy))
    if new:
        time.sleep(15)                     # IAM propagation before Glue validates the role
    state["glue_connection_role_arn"] = arn
    return arn


def step_glue_connection(lab, state, args):
    n = lab.names
    if "cluster_endpoint" not in state:
        raise SystemExit("Run the aurora step first.")
    try:
        lab.c("glue").get_connection(Name=n["glue_connection"])
        say(f"  Glue connection {n['glue_connection']} exists")
        return
    except ClientError as e:
        if code(e) != "EntityNotFoundException":
            raise
    role_arn = ensure_glue_connection_role(lab, state)
    lab.c("glue").create_connection(Tags=TAGS_DICT, ConnectionInput={
        "Name": n["glue_connection"],
        "Description": "Pulse lab Aurora PostgreSQL (schema pulse). Used by AWS Context through the Glue Data Catalog connection.",
        "ConnectionType": "POSTGRESQL",
        "ConnectionProperties": {"HOST": state["cluster_endpoint"], "PORT": "5432", "DATABASE": n["database"],
                                 "ENFORCE_SSL": "true", "ROLE_ARN": role_arn},
        "AuthenticationConfiguration": {"AuthenticationType": "BASIC", "SecretArn": state["db_master_credentials_arn"]},
        "PhysicalConnectionRequirements": {"SubnetId": state["subnet_ids"][0], "SecurityGroupIdList": [state["sg_glue"]],
                                           "AvailabilityZone": state["subnet_azs"][0]},
        "ValidateCredentials": False,
    })
    say(f"  created Glue connection {n['glue_connection']} (POSTGRESQL, BASIC auth via the RDS-managed secret)")
    say("  note: it is tested when AWS Context uses it (Module 3). If it can't reach Secrets Manager from the private")
    say("        subnet, run the optional step sm-endpoint.")


READER_ROLE = "pulse_reader"
READER_CREDS_NAME = "pulse-lab/aurora-reader"
TESTER_IAM_ROLE = "kestrel-context-tester"          # what the kestrel-tester profile assumes
TESTER_POLICY = "pulse-lab-aurora-read"


def scram_verifier(password: str) -> str:
    """PostgreSQL SCRAM-SHA-256 verifier, so only the hash (never the password) is sent in SQL."""
    import base64
    import hashlib
    import hmac
    import os
    salt, iterations = os.urandom(16), 4096
    salted = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations)
    client_key = hmac.new(salted, b"Client Key", hashlib.sha256).digest()
    stored_key = hashlib.sha256(client_key).digest()
    server_key = hmac.new(salted, b"Server Key", hashlib.sha256).digest()
    b64 = lambda b: base64.b64encode(b).decode()
    return f"SCRAM-SHA-256${iterations}:{b64(salt)}${b64(stored_key)}:{b64(server_key)}"


def grant_reader(api):
    """(Re)apply read-only grants; also called after load-aurora --reload, which drops the schema."""
    for sql in (f"GRANT CONNECT ON DATABASE pulse TO {READER_ROLE}",
                f"GRANT USAGE ON SCHEMA pulse TO {READER_ROLE}",
                f"GRANT SELECT ON ALL TABLES IN SCHEMA pulse TO {READER_ROLE}",
                f"ALTER DEFAULT PRIVILEGES IN SCHEMA pulse GRANT SELECT ON TABLES TO {READER_ROLE}",
                f"ALTER ROLE {READER_ROLE} SET default_transaction_read_only = on"):
        api.execute(sql)


def reader_role_exists(api):
    return bool(api.query(f"SELECT 1 FROM pg_roles WHERE rolname = '{READER_ROLE}'")[1])


def step_reader_access(lab, state, args):
    """Read-only Aurora access for the kestrel-tester profile (Claude's MCP mode runs SQL itself through the Data API)."""
    import secrets as pyrandom
    import string
    api = data_api(lab, state)
    sm = lab.c("secretsmanager")
    try:
        creds_arn = sm.describe_secret(SecretId=READER_CREDS_NAME)["ARN"]
        have_creds = True
    except ClientError as e:
        if code(e) != "ResourceNotFoundException":
            raise
        have_creds, creds_arn = False, None

    if have_creds and reader_role_exists(api) and not args.reload:
        say(f"  database role {READER_ROLE} and {READER_CREDS_NAME} exist (use --reload to reset the password)")
    else:
        password = "".join(pyrandom.choice(string.ascii_letters + string.digits) for _ in range(40))
        verb = "ALTER" if reader_role_exists(api) else "CREATE"
        api.execute(f"{verb} ROLE {READER_ROLE} WITH LOGIN PASSWORD '{scram_verifier(password)}'")
        body = json.dumps({"engine": "postgres", "username": READER_ROLE, "password": password,
                           "host": state["cluster_endpoint"], "port": 5432, "dbname": lab.names["database"]})
        if have_creds:
            sm.put_secret_value(SecretId=READER_CREDS_NAME, SecretString=body)
        else:
            creds_arn = sm.create_secret(Name=READER_CREDS_NAME, SecretString=body, Tags=TAGS_LIST,
                                         Description="Pulse lab: read-only Aurora login for the Data API (role pulse_reader)")["ARN"]
        del password, body
        say(f"  {verb.lower()}d database role {READER_ROLE}; stored its password in {READER_CREDS_NAME} (never printed)")
    grant_reader(api)
    say(f"  granted {READER_ROLE}: SELECT on schema pulse only; every session is read-only")
    state["reader_creds_arn"] = creds_arn

    policy = {"Version": "2012-10-17", "Statement": [
        {"Sid": "DataApiOnPulseCluster", "Effect": "Allow", "Action": ["rds-data:ExecuteStatement"],
         "Resource": [state["cluster_arn"]]},
        {"Sid": "ReadOnlyLoginOnly", "Effect": "Allow", "Action": ["secretsmanager:GetSecretValue"],
         "Resource": [creds_arn]},
        {"Sid": "DescribePulseCluster", "Effect": "Allow", "Action": ["rds:DescribeDBClusters"],
         "Resource": [state["cluster_arn"]]},
    ]}
    lab.c("iam").put_role_policy(RoleName=TESTER_IAM_ROLE, PolicyName=TESTER_POLICY, PolicyDocument=json.dumps(policy))
    state.update(tester_role=TESTER_IAM_ROLE, tester_policy=TESTER_POLICY)
    say(f"  added inline policy {TESTER_POLICY} to IAM role {TESTER_IAM_ROLE} (your existing policies are unchanged)")

    # Check as kestrel-tester: a read works, a write is refused
    say("  checking as kestrel-tester (IAM changes can take a few seconds to apply)...")
    tester = Lab(profile="kestrel-tester")
    tapi = DataApi(tester, state["cluster_arn"], creds_arn, lab.names["database"])
    for attempt in range(18):              # IAM changes can take a few minutes to reach the Data API
        try:
            n = tapi.query("SELECT COUNT(*) FROM pulse.customers")[1][0][0]
            break
        except ClientError as e:
            if attempt == 17 or code(e) not in ("AccessDeniedException", "ForbiddenException", "BadRequestException"):
                raise
            say(f"  ...not allowed yet, waiting for the IAM change to apply ({(attempt + 1) * 10} s)")
            time.sleep(10)
    say(f"  OK   kestrel-tester can read: pulse.customers has {n} rows")
    try:
        tapi.execute("DELETE FROM pulse.plans WHERE 1 = 0")
        say("  FAIL a write statement was accepted; check the role's settings")
    except ClientError as e:
        say(f"  OK   writes are refused ({str(e).split(':')[-1].strip()[:90]})")


GLUE_DB = "pulse"
GLUE_PREFIX = "glue/pulse"
HIVE_TYPES = {"BOOLEAN": "boolean", "DATE": "date", "INTEGER": "int", "BIGINT": "bigint", "VARCHAR": "string",
              "DOUBLE": "double"}


def hive_type(duck_type):
    if duck_type.startswith("DECIMAL"):
        return duck_type.lower()
    return HIVE_TYPES[duck_type]


def step_glue_tables(lab, state, args):
    """The 8 pulse tables as Parquet + Glue Data Catalog tables (AWS Context reads Glue tables directly)."""
    import tempfile
    glue, s3 = lab.c("glue"), lab.c("s3")
    bucket = lab.names["data_bucket"]
    try:
        glue.create_database(DatabaseInput={"Name": GLUE_DB, "Description":
                             "Pulse (fictional SaaS company, AWS test): system of record for plans, features, add-ons, "
                             "releases, customers and entitlement overrides."}, Tags=TAGS_DICT)
        say(f"  created Glue database {GLUE_DB}")
    except ClientError as e:
        if code(e) != "AlreadyExistsException":
            raise
        db_arn = f"arn:aws:glue:{lab.region}:{lab.account}:database/{GLUE_DB}"
        if glue.get_tags(ResourceArn=db_arn)["Tags"].get(TAG_KEY) != TAG_VALUE:
            raise SystemExit(f"A Glue database named {GLUE_DB} exists but isn't tagged {TAG_KEY}={TAG_VALUE}: not touching it.")
    con = local_db()
    with tempfile.TemporaryDirectory() as tmp:
        for t in PULSE_TABLES:
            desc = con.execute("SELECT comment FROM duckdb_tables() WHERE schema_name = 'pulse' AND table_name = ?",
                               [t]).fetchone()[0] or ""
            cols = con.execute("SELECT column_name, data_type FROM duckdb_columns() WHERE schema_name = 'pulse' "
                               "AND table_name = ? ORDER BY column_index", [t]).fetchall()
            n_rows = con.execute(f"SELECT COUNT(*) FROM pulse.{t}").fetchone()[0]
            local = Path(tmp) / f"{t}.parquet"
            con.execute(f"COPY (SELECT * FROM pulse.{t}) TO '{local.as_posix()}' (FORMAT PARQUET)")
            s3.upload_file(str(local), bucket, f"{GLUE_PREFIX}/{t}/{t}.parquet")
            table_input = {
                "Name": t, "Description": desc, "TableType": "EXTERNAL_TABLE",
                "Parameters": {"classification": "parquet", "EXTERNAL": "TRUE"},
                "StorageDescriptor": {
                    "Columns": [{"Name": c, "Type": hive_type(dt)} for c, dt in cols],
                    "Location": f"s3://{bucket}/{GLUE_PREFIX}/{t}/",
                    "InputFormat": "org.apache.hadoop.hive.ql.io.parquet.MapredParquetInputFormat",
                    "OutputFormat": "org.apache.hadoop.hive.ql.io.parquet.MapredParquetOutputFormat",
                    "SerdeInfo": {"SerializationLibrary": "org.apache.hadoop.hive.ql.io.parquet.serde.ParquetHiveSerDe"}},
            }
            try:
                glue.create_table(DatabaseName=GLUE_DB, TableInput=table_input)
                verb = "created"
            except ClientError as e:
                if code(e) != "AlreadyExistsException":
                    raise
                glue.update_table(DatabaseName=GLUE_DB, TableInput=table_input)
                verb = "updated"
            say(f"  {verb} {GLUE_DB}.{t}: {n_rows} rows, {len(cols)} columns")
    con.close()
    state.update(glue_db=GLUE_DB, glue_prefix=f"s3://{bucket}/{GLUE_PREFIX}/")
    say("  table descriptions copied from Aurora's COMMENT ON TABLE; column notes are not added (same as Aurora)")
    say("  check them with: setup_aws.py verify-glue")


def step_sm_endpoint(lab, state, args):
    if not confirm("Create a Secrets Manager interface endpoint? ~0.02 USD/hour (~14.60 USD/month) until deleted.", args.yes):
        raise SystemExit("Stopped.")
    ec2 = lab.c("ec2")
    svc = f"com.amazonaws.{lab.region}.secretsmanager"
    eps = ec2.describe_vpc_endpoints(Filters=[{"Name": "vpc-id", "Values": [state["vpc_id"]]},
                                              {"Name": "service-name", "Values": [svc]}])["VpcEndpoints"]
    if eps:
        say(f"  endpoint {eps[0]['VpcEndpointId']} exists")
        return
    ep = ec2.create_vpc_endpoint(VpcEndpointType="Interface", VpcId=state["vpc_id"], ServiceName=svc,
                                 SubnetIds=state["subnet_ids"], SecurityGroupIds=[state["sg_glue"]], PrivateDnsEnabled=True,
                                 TagSpecifications=ec2_tagspec("vpc-endpoint", "pulse-lab-secretsmanager"))
    say(f"  created Secrets Manager endpoint {ep['VpcEndpoint']['VpcEndpointId']}; delete it with cleanup_aws.py when done")


def find_distribution(lab, state):
    cf = lab.c("cloudfront")
    did = state.get("distribution_id")
    if did:
        try:
            return cf.get_distribution(Id=did)["Distribution"]
        except ClientError as e:
            if code(e) != "NoSuchDistribution":
                raise
    return None


def step_website(lab, state, args):
    from pulse_lab import site
    n = lab.names
    cf = lab.c("cloudfront")
    dist = find_distribution(lab, state)
    if not dist:
        if not confirm("Publish the Pulse website on a public CloudFront URL (fictional company, footer says so)?", args.yes):
            raise SystemExit("Stopped.")
    create_private_bucket(lab, n["site_bucket"])
    oac_id = None
    for item in cf.list_origin_access_controls().get("OriginAccessControlList", {}).get("Items", []) or []:
        if item["Name"] == n["oac"]:
            oac_id = item["Id"]
    if not oac_id:
        oac_id = cf.create_origin_access_control(OriginAccessControlConfig={
            "Name": n["oac"], "Description": "Pulse lab website", "SigningProtocol": "sigv4",
            "SigningBehavior": "always", "OriginAccessControlOriginType": "s3"})["OriginAccessControl"]["Id"]
        say(f"  created origin access control {oac_id}")
    state["oac_id"] = oac_id
    redeploy = bool(dist)
    if not dist:
        dist = cf.create_distribution_with_tags(DistributionConfigWithTags={
            "DistributionConfig": {
                "CallerReference": f"pulse-lab-{int(time.time())}",
                "Comment": "pulse-lab website (fictional company, AWS Context test)",
                "Enabled": True, "DefaultRootObject": "index.html", "PriceClass": "PriceClass_100",
                "HttpVersion": "http2", "IsIPV6Enabled": True,
                "Origins": {"Quantity": 1, "Items": [{
                    "Id": "site", "DomainName": f"{n['site_bucket']}.s3.{lab.region}.amazonaws.com",
                    "S3OriginConfig": {"OriginAccessIdentity": ""}, "OriginAccessControlId": oac_id}]},
                "DefaultCacheBehavior": {
                    "TargetOriginId": "site", "ViewerProtocolPolicy": "redirect-to-https", "Compress": True,
                    "CachePolicyId": CACHING_OPTIMIZED,
                    "AllowedMethods": {"Quantity": 2, "Items": ["GET", "HEAD"],
                                       "CachedMethods": {"Quantity": 2, "Items": ["GET", "HEAD"]}}},
            },
            "Tags": {"Items": TAGS_LIST}})["Distribution"]
        say(f"  created CloudFront distribution {dist['Id']} ({dist['DomainName']}); it takes 5–10 minutes to deploy")
    state.update(distribution_id=dist["Id"], distribution_arn=dist["ARN"], site_domain=dist["DomainName"],
                 site_bucket=n["site_bucket"])
    save_state(state)
    policy = {"Version": "2012-10-17", "Statement": [{
        "Sid": "AllowCloudFrontRead", "Effect": "Allow", "Principal": {"Service": "cloudfront.amazonaws.com"},
        "Action": "s3:GetObject", "Resource": f"arn:aws:s3:::{n['site_bucket']}/*",
        "Condition": {"StringEquals": {"AWS:SourceArn": dist["ARN"]}}}]}
    lab.c("s3").put_bucket_policy(Bucket=n["site_bucket"], Policy=json.dumps(policy))

    base = f"https://{dist['DomainName']}"
    site.build(base)
    out = ROOT / "website" / "out"
    files = [p for p in out.rglob("*") if p.is_file()]
    for p in files:
        key = p.relative_to(out).as_posix()
        ctype = {"xml": "application/xml", "txt": "text/plain; charset=utf-8"}.get(p.suffix[1:]) or \
            (mimetypes.guess_type(p.name)[0] or "application/octet-stream")
        if ctype == "text/html":
            ctype = "text/html; charset=utf-8"
        lab.c("s3").upload_file(str(p), n["site_bucket"], key,
                                ExtraArgs={"ContentType": ctype, "CacheControl": "max-age=300"})
    say(f"  uploaded {len(files)} files (pages built for {base})")
    if redeploy:
        cf.create_invalidation(DistributionId=dist["Id"], InvalidationBatch={
            "Paths": {"Quantity": 1, "Items": ["/*"]}, "CallerReference": f"pulse-lab-{int(time.time())}"})
        say("  invalidated the CloudFront cache")
    say(f"  website: {base}/  (sitemap: {base}/sitemap.xml)")


STEP_FUNCS = {"network": step_network, "aurora": step_aurora, "load-aurora": step_load_aurora, "s3": step_s3,
              "s3tables-integration": step_s3tables_integration, "s3tables": step_s3tables,
              "glue-connection": step_glue_connection, "reader-access": step_reader_access, "glue-tables": step_glue_tables, "website": step_website, "sm-endpoint": step_sm_endpoint}


# ================================================================== plan, status, verify
def cmd_plan():
    say("Pulse lab setup steps (us-east-1, all tagged project=pulse-lab). Run with: setup_aws.py run <step>|all\n")
    for name, what, cost in STEPS:
        say(f"  {name:22s} {what}\n  {'':22s} cost: {cost}\n")
    say("Optional (not part of 'all'):")
    for name, what, cost in OPTIONAL_STEPS:
        say(f"  {name:22s} {what}\n  {'':22s} cost: {cost}\n")
    say("Expected total while Aurora is mostly paused: about 3–8 USD/month (estimate; check the AWS pricing pages).")


def cmd_status(lab, state):
    n = lab.names
    def show(label, ok, extra=""):
        say(f"  {'[x]' if ok else '[ ]'} {label} {extra}")
    vpc = find_vpc(lab)
    show("VPC + subnets + security groups", bool(vpc), vpc or "")
    cl = get_cluster(lab)
    show("Aurora cluster", bool(cl), f"{cl['Status']}, {cl.get('EngineVersion')}" if cl else "")
    show("Data bucket", bucket_exists(lab, n["data_bucket"]), n["data_bucket"])
    try:
        lab.c("athena").get_work_group(WorkGroup=n["workgroup"])
        show("Athena workgroup", True, n["workgroup"])
    except ClientError:
        show("Athena workgroup", False)
    show("s3tablescatalog (account-wide)", s3tables_catalog_exists(lab),
         "(created by this lab)" if state.get("integration_created_by_lab") else "")
    show("S3 table bucket", bool(table_bucket(lab)), n["table_bucket"])
    try:
        lab.c("glue").get_connection(Name=n["glue_connection"])
        show("Glue connection", True, n["glue_connection"])
    except ClientError:
        show("Glue connection", False)
    try:
        lab.c("secretsmanager").describe_secret(SecretId=READER_CREDS_NAME)
        pol = TESTER_POLICY in lab.c("iam").list_role_policies(RoleName=TESTER_IAM_ROLE)["PolicyNames"]
        show("Read-only Aurora access for kestrel-tester", pol, READER_CREDS_NAME + ("" if pol else " (IAM policy missing)"))
    except ClientError:
        show("Read-only Aurora access for kestrel-tester", False)
    dist = find_distribution(lab, state)
    show("Website (CloudFront)", bool(dist), f"https://{dist['DomainName']} ({dist['Status']})" if dist else "")
    try:
        lab.c("secretsmanager").describe_secret(SecretId=C.DRIVE_SECRET_NAME)
        show("Drive connector credentials", True, C.DRIVE_SECRET_NAME)
    except ClientError:
        show("Drive connector credentials", False)


def cmd_verify(lab, state):
    from pulse_lab.sqlrun import split_statements
    say("Aurora row counts:")
    ok = verify_aurora_counts(lab, state)
    say("\nAurora-only trap queries (T1, T2, T4) vs local:")
    api = data_api(lab, state)
    con = local_db()
    for f in ["T1_sso_change.sql", "T2_code_names.sql", "T4_ineligible_add_ons.sql"]:
        for comments, sql in split_statements((ROOT / "sql" / "traps" / f).read_text(encoding="utf-8")):
            norm = lambda v: ("true" if v else "false") if isinstance(v, bool) else str(v)
            remote = [[norm(v) for v in r] for r in api.query(sql)[1]]
            local = [[norm(v) for v in r] for r in con.execute(sql).fetchall()]
            same = sorted(map(tuple, remote)) == sorted(map(tuple, local))
            ok &= same
            say(f"  {'OK' if same else 'DIFF':4s} {f}: {comments[-1] if comments else ''} ({len(remote)} rows)")
    say("\nS3 Tables usage (Athena) vs local:")
    n = lab.names
    q = f'"{n["namespace"]}"."{n["usage_table"]}"'
    sql = (f"SELECT flag_key, COUNT(*) AS n, COUNT(DISTINCT customer_id) AS customers FROM {q} "
           f"GROUP BY flag_key ORDER BY flag_key")
    _, remote = athena(lab, sql, catalog=lab.s3tables_catalog, database=n["namespace"])
    local = con.execute(sql.replace(q, "pulse_usage.feature_usage_daily")).fetchall()
    same = [tuple(map(str, r)) for r in remote] == [tuple(map(str, r)) for r in local]
    ok &= same
    say(f"  {'OK' if same else 'DIFF':4s} rows and customers per feature ({len(remote)} features)")
    _, r = athena(lab, f"SELECT COUNT(DISTINCT customer_id) FROM {q} WHERE flag_key = 'legacy_reports' "
                       f"AND usage_date BETWEEN DATE '2026-11-16' AND DATE '2026-12-15'",
                  catalog=lab.s3tables_catalog, database=n["namespace"])
    say(f"  T3 Legacy Reports users in the last 30 days on S3 Tables: {r[0][0]} (expected 60)")
    con.close()
    say(f"\n{'All checks passed.' if ok else 'Some checks differ; see above.'}")


def cmd_verify_glue(lab, state):
    """Row counts, then every trap and expected-answer query on Athena, compared with the local DuckDB copy."""
    from pulse_lab.sqlrun import split_statements
    con = local_db()
    n = lab.names
    usage_remote = f'"{lab.s3tables_catalog}"."{n["namespace"]}"."{n["usage_table"]}"'
    ok = True

    def norm(v):
        if v is None:
            return ""
        if isinstance(v, bool):
            return "true" if v else "false"
        s_ = str(v)
        return s_[:-2] if s_.endswith(".0") and s_[:-2].lstrip("-").isdigit() else s_

    say("Row counts, Glue tables (Athena) vs local:")
    for t in PULSE_TABLES:
        remote = int(athena(lab, f"SELECT COUNT(*) FROM {GLUE_DB}.{t}")[1][0][0])
        local = con.execute(f"SELECT COUNT(*) FROM pulse.{t}").fetchone()[0]
        ok &= remote == local
        say(f"  {'OK' if remote == local else 'DIFF':4s} {t}: {remote} (local {local})")
    files = sorted((ROOT / "sql" / "traps").glob("T*.sql")) + sorted((ROOT / "answers" / "sql").glob("*.sql"))
    say("\nTrap and answer queries, Athena vs local:")
    for f in files:
        for i, (comments, sql) in enumerate(split_statements(f.read_text(encoding="utf-8")), 1):
            remote_sql = sql.replace("pulse_usage.feature_usage_daily", usage_remote)
            try:
                _, rows = athena(lab, remote_sql)
            except RuntimeError as e:
                ok = False
                say(f"  ERR  {f.name} #{i}: {str(e).splitlines()[0][:160]}")
                continue
            remote = sorted(tuple(norm(v) for v in r) for r in rows)
            local = sorted(tuple(norm(v) for v in r) for r in con.execute(sql).fetchall())
            same = remote == local
            ok &= same
            say(f"  {'OK' if same else 'DIFF':4s} {f.name} #{i} ({len(rows)} rows)")
            if not same:
                say(f"       remote first rows: {remote[:3]}\n       local first rows:  {local[:3]}")
    con.close()
    say(f"\n{'All checks passed.' if ok else 'Some checks differ; see above.'}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["plan", "status", "run", "verify", "verify-glue"])
    ap.add_argument("step", nargs="?", choices=[s[0] for s in STEPS + OPTIONAL_STEPS] + ["all"])
    ap.add_argument("--yes", action="store_true", help="don't ask before steps that cost money or change account settings")
    ap.add_argument("--reload", action="store_true", help="drop and reload data that is already loaded")
    ap.add_argument("--keep-staging", action="store_true", help="keep the staging Glue database after the S3 Tables load")
    ap.add_argument("--profile", default=C.AWS_PROFILE)
    args = ap.parse_args()

    if args.command == "plan":
        return cmd_plan()
    lab = Lab(profile=args.profile)
    state = load_state()
    state.update(account_hint=lab.account[-4:], region=lab.region)
    say(f"Account ...{lab.account[-4:]}, region {lab.region}, role {lab.caller_arn.split('/')[1]}")
    if args.command == "status":
        return cmd_status(lab, state)
    if args.command == "verify":
        return cmd_verify(lab, state)
    if args.command == "verify-glue":
        return cmd_verify_glue(lab, state)
    if not args.step:
        raise SystemExit("Name a step, or 'all'. See: setup_aws.py plan")
    steps = [s[0] for s in STEPS] if args.step == "all" else [args.step]
    for s in steps:
        say(f"\n== {s}")
        try:
            STEP_FUNCS[s](lab, state, args)
        finally:
            save_state(state)
    say("\nDone. Check with: setup_aws.py status")


if __name__ == "__main__":
    main()
