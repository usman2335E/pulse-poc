"""Shared helpers for the Pulse lab AWS scripts: session, names, tags, state file, confirmations, Athena and Data API."""
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import boto3  # noqa: E402
from botocore.exceptions import ClientError  # noqa: E402

from pulse_lab import config as C  # noqa: E402

STATE_FILE = ROOT / ".pulse-lab-state.json"
TAG_KEY, TAG_VALUE = "project", "pulse-lab"
TAGS_LIST = [{"Key": TAG_KEY, "Value": TAG_VALUE}]          # EC2, RDS, S3, Athena, IAM, CloudFront
TAGS_DICT = {TAG_KEY: TAG_VALUE}                             # Glue, S3 Tables


class Lab:
    """Names and clients for one account/region. Names are deterministic so setup and cleanup agree."""

    def __init__(self, profile=C.AWS_PROFILE, region=C.AWS_REGION):
        self.session = boto3.Session(profile_name=profile, region_name=region)
        self.region = region
        ident = self.session.client("sts").get_caller_identity()
        self.account = ident["Account"]
        self.caller_arn = ident["Arn"]
        h = hashlib.sha256(self.account.encode()).hexdigest()[:10]
        self.names = dict(
            vpc="pulse-lab-vpc", sg_db="pulse-lab-aurora-sg", sg_glue="pulse-lab-glue-sg",
            db_subnet_group="pulse-lab-db-subnets", cluster="pulse-lab-aurora", instance="pulse-lab-aurora-1",
            database="pulse", master_user="pulse_admin",
            data_bucket=f"pulse-lab-data-{h}", site_bucket=f"pulse-lab-site-{h}",
            workgroup="pulse-lab", staging_db="pulse_lab_staging", staging_table="feature_usage_daily_csv",
            table_bucket="pulse-lab-usage", namespace="pulse_usage", usage_table="feature_usage_daily",
            glue_connection="pulse-lab-aurora", lf_role="pulse-lab-S3TablesRoleForLakeFormation",
            oac="pulse-lab-site-oac",
        )
        self._clients = {}

    def c(self, svc):
        if svc not in self._clients:
            self._clients[svc] = self.session.client(svc)
        return self._clients[svc]

    @property
    def table_bucket_arn(self):
        return f"arn:aws:s3tables:{self.region}:{self.account}:bucket/{self.names['table_bucket']}"

    @property
    def s3tables_catalog(self):
        return f"s3tablescatalog/{self.names['table_bucket']}"

    def caller_role_arn(self):
        role_name = self.caller_arn.split("/")[1]
        return self.c("iam").get_role(RoleName=role_name)["Role"]["Arn"]


# ------------------------------------------------------------------ state file (resource IDs; no credentials)
def load_state():
    return json.loads(STATE_FILE.read_text(encoding="utf-8")) if STATE_FILE.exists() else {}


def save_state(state):
    STATE_FILE.write_text(json.dumps(state, indent=2, default=str), encoding="utf-8")


# ------------------------------------------------------------------ output and confirmation
def say(msg):
    print(msg, flush=True)


def confirm(question, assume_yes=False):
    if assume_yes:
        say(f"{question} [auto-yes]")
        return True
    return input(f"{question} [y/N] ").strip().lower() == "y"


def code(e: ClientError):
    return e.response.get("Error", {}).get("Code", "")


def wait_until(check, what, timeout=1800, every=15):
    start = time.time()
    while True:
        ok = check()
        if ok:
            return ok
        if time.time() - start > timeout:
            raise TimeoutError(f"Timed out waiting for {what}")
        say(f"  ...waiting for {what} ({int(time.time() - start)} s)")
        time.sleep(every)


# ------------------------------------------------------------------ Athena
def athena(lab, sql, catalog="AwsDataCatalog", database=None, fetch=True):
    ctx = {"Catalog": catalog}
    if database:
        ctx["Database"] = database
    qid = lab.c("athena").start_query_execution(QueryString=sql, WorkGroup=lab.names["workgroup"],
                                                 QueryExecutionContext=ctx)["QueryExecutionId"]
    while True:
        st = lab.c("athena").get_query_execution(QueryExecutionId=qid)["QueryExecution"]["Status"]
        if st["State"] in ("SUCCEEDED", "FAILED", "CANCELLED"):
            break
        time.sleep(2)
    if st["State"] != "SUCCEEDED":
        raise RuntimeError(f"Athena query {st['State']}: {st.get('StateChangeReason', '')}\n{sql}")
    if not fetch:
        return [], []
    rows, token = [], None
    while True:
        kw = {"QueryExecutionId": qid, "MaxResults": 1000}
        if token:
            kw["NextToken"] = token
        r = lab.c("athena").get_query_results(**kw)
        rows += [[c.get("VarCharValue") for c in row["Data"]] for row in r["ResultSet"]["Rows"]]
        token = r.get("NextToken")
        if not token:
            break
    return (rows[0], rows[1:]) if rows else ([], [])


# ------------------------------------------------------------------ RDS Data API
class DataApi:
    def __init__(self, lab, cluster_arn, secret_arn, database):
        self.lab, self.cluster_arn, self.secret_arn, self.database = lab, cluster_arn, secret_arn, database
        self.client = lab.c("rds-data")

    def _retry(self, fn, **kw):
        for attempt in range(30):
            try:
                return fn(resourceArn=self.cluster_arn, secretArn=self.secret_arn, database=self.database, **kw)
            except ClientError as e:
                msg = str(e)
                if code(e) in ("DatabaseResumingException", "DatabaseUnavailableException") or "resuming" in msg.lower() \
                        or "Communications link failure" in msg:
                    say(f"  ...database resuming from auto-pause, retrying ({attempt + 1})")
                    time.sleep(10)
                    continue
                raise
        raise TimeoutError("Database did not resume")

    def execute(self, sql, params=None):
        return self._retry(self.client.execute_statement, sql=sql, parameters=params or [],
                           includeResultMetadata=True, formatRecordsAs="NONE")

    def query(self, sql):
        r = self.execute(sql)
        cols = [m["label"] for m in r.get("columnMetadata", [])]
        rows = [[next(iter(v.values())) if not v.get("isNull") else None for v in rec] for rec in r.get("records", [])]
        return cols, rows

    def batch(self, sql, parameter_sets):
        return self._retry(self.client.batch_execute_statement, sql=sql, parameterSets=parameter_sets)


def data_api_param(name, value):
    """Convert a Python value (from DuckDB) to an RDS Data API parameter."""
    import datetime
    import decimal
    if value is None:
        return {"name": name, "value": {"isNull": True}}
    if isinstance(value, bool):
        return {"name": name, "value": {"booleanValue": value}}
    if isinstance(value, int):
        return {"name": name, "value": {"longValue": value}}
    if isinstance(value, (float, decimal.Decimal)):
        return {"name": name, "value": {"stringValue": str(value)}, "typeHint": "DECIMAL"}
    if isinstance(value, datetime.date):
        return {"name": name, "value": {"stringValue": value.isoformat()}, "typeHint": "DATE"}
    return {"name": name, "value": {"stringValue": str(value)}}
