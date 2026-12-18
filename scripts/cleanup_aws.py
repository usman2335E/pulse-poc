"""Delete everything the Pulse lab created (tag project=pulse-lab), in dependency order. Dry run by default.

    $env:PYTHONUTF8 = "1"
    .\\.venv\\Scripts\\python.exe scripts\\cleanup_aws.py                 # dry run: list what would be deleted
    .\\.venv\\Scripts\\python.exe scripts\\cleanup_aws.py --delete        # delete (asks you to type: delete pulse-lab)

The account is shared, so every resource is checked for the tag project=pulse-lab (or, for the few AWS resources that
can't be tagged, for the exact name this lab uses) before it is deleted. Nothing untagged is touched.

Account-wide S3 Tables integration (s3tablescatalog, Lake Formation registration, IAM role) is removed only if this lab
created it (per .pulse-lab-state.json) and no other S3 table buckets exist.
Secrets go into the normal 7-day recovery window unless you add --force-delete-secrets.
Aurora is deleted without a final snapshot.

AWS Context resources (Agent Context, connections, curation policies) are deleted when they carry the tag, or when they
have one of the exact names docs/module3.md uses. The Bedrock knowledge base must carry the tag.
"""
import argparse
import time

from lab_aws import (STATE_FILE, TAG_KEY, TAG_VALUE, ClientError, Lab, code, load_state, save_state, say,
                     wait_until)


def has_tag(tags):
    if isinstance(tags, dict):
        return tags.get(TAG_KEY) == TAG_VALUE
    return any(t.get("Key") == TAG_KEY and t.get("Value") == TAG_VALUE for t in tags or [])


class Plan:
    def __init__(self):
        self.actions = []

    def add(self, desc, fn):
        self.actions.append((desc, fn))


# ------------------------------------------------------------------ discovery (read-only)
CONTEXT_NAMES = {"pulse-product-truth", "pulse-lab-aurora-catalog", "pulse-lab-usage-tables", "pulse-lab-docs"}


def context_owned(ctx, item):
    name = item.get("name") or ""
    if name in CONTEXT_NAMES or name.startswith("pulse-lab-"):   # console-created ones carry your own tags, not ours
        return True
    try:
        return has_tag(ctx.list_tags_for_resource(resourceArn=item["arn"]).get("tags", {}))
    except ClientError:
        return False


def find_context(lab, state, plan):
    """AWS Context: Agent Contexts first (they use the connections), then connections and curation policies."""
    ctx = lab.c("context")
    try:
        acs = [a for p in ctx.get_paginator("list_agent_contexts").paginate() for a in p["items"]]
        conns = [c for p in ctx.get_paginator("list_connections").paginate() for c in p["items"]]
    except ClientError as e:
        say(f"  (could not list AWS Context resources: {code(e)})")
        return
    for a in acs:
        if not context_owned(ctx, a):
            continue

        def delete(aid=a["id"]):
            ctx.delete_agent_context(agentContextId=aid)
            def gone():
                try:
                    ctx.get_agent_context(agentContextId=aid)
                    return False
                except ClientError as e:
                    return code(e) == "ResourceNotFoundException"
            wait_until(gone, f"Agent Context {aid} to be deleted", timeout=1800, every=20)
        plan.add(f"AWS Context Agent Context {a['name']} ({a['id']})", delete)
    try:
        pols = [c for p in ctx.get_paginator("list_curation_policies").paginate() for c in p["items"]]
    except ClientError:
        pols = []
    for cp in pols:
        if cp.get("arn") and context_owned(ctx, cp):
            plan.add(f"AWS Context curation policy {cp.get('name')} ({cp['id']})",
                     lambda pid=cp["id"]: ctx.delete_curation_policy(curationPolicyId=pid))
    for c in conns:
        if not context_owned(ctx, c):
            continue

        def delete(cid=c["id"]):
            ctx.delete_connection(connectionId=cid)
            def gone():
                try:
                    ctx.get_connection(connectionId=cid)
                    return False
                except ClientError as e:
                    return code(e) == "ResourceNotFoundException"
            wait_until(gone, f"connection {cid} to be deleted", timeout=1800, every=20)
        plan.add(f"AWS Context connection {c['name']} ({c['id']})", delete)


def find_knowledge_base(lab, state, plan):
    ba = lab.c("bedrock-agent")
    for page in ba.get_paginator("list_knowledge_bases").paginate():
        for kb in page["knowledgeBaseSummaries"]:
            arn = ba.get_knowledge_base(knowledgeBaseId=kb["knowledgeBaseId"])["knowledgeBase"]["knowledgeBaseArn"]
            if not has_tag(ba.list_tags_for_resource(resourceArn=arn).get("tags", {})):
                continue

            def delete(kid=kb["knowledgeBaseId"]):
                for p in ba.get_paginator("list_data_sources").paginate(knowledgeBaseId=kid):
                    for ds in p["dataSourceSummaries"]:
                        ba.delete_data_source(knowledgeBaseId=kid, dataSourceId=ds["dataSourceId"])
                wait_until(lambda: not [d for p in ba.get_paginator("list_data_sources").paginate(knowledgeBaseId=kid)
                                        for d in p["dataSourceSummaries"]],
                           "knowledge base data sources to be deleted", timeout=1800, every=20)
                ba.delete_knowledge_base(knowledgeBaseId=kid)
            plan.add(f"Bedrock knowledge base {kb['name']} ({kb['knowledgeBaseId']}) and its data sources", delete)


def find_cloudfront(lab, state, plan):
    cf = lab.c("cloudfront")
    ids = set()
    marker = None
    while True:
        kw = {"Marker": marker} if marker else {}
        dl = cf.list_distributions(**kw)["DistributionList"]
        for d in dl.get("Items", []) or []:
            if has_tag(cf.list_tags_for_resource(Resource=d["ARN"])["Tags"].get("Items", [])):
                ids.add(d["Id"])
        marker = dl.get("NextMarker")
        if not dl.get("IsTruncated"):
            break
    for did in sorted(ids):
        def delete(did=did):
            cfg = cf.get_distribution_config(Id=did)
            if cfg["DistributionConfig"]["Enabled"]:
                cfg["DistributionConfig"]["Enabled"] = False
                cf.update_distribution(Id=did, DistributionConfig=cfg["DistributionConfig"], IfMatch=cfg["ETag"])
                say("    disabled; waiting for CloudFront to deploy the change (can take 5–15 minutes)")
            cf.get_waiter("distribution_deployed").wait(Id=did, WaiterConfig={"Delay": 30, "MaxAttempts": 60})
            cf.delete_distribution(Id=did, IfMatch=cf.get_distribution_config(Id=did)["ETag"])
        plan.add(f"CloudFront distribution {did} (disable, then delete)", delete)
    for item in cf.list_origin_access_controls().get("OriginAccessControlList", {}).get("Items", []) or []:
        if item["Name"] == lab.names["oac"]:
            def delete_oac(oid=item["Id"]):
                cf.delete_origin_access_control(Id=oid, IfMatch=cf.get_origin_access_control(Id=oid)["ETag"])
            plan.add(f"CloudFront origin access control {item['Id']} ({lab.names['oac']}, untaggable; matched by name)", delete_oac)


def find_glue(lab, state, plan):
    glue = lab.c("glue")
    n = lab.names
    arn = f"arn:aws:glue:{lab.region}:{lab.account}:connection/{n['glue_connection']}"
    try:
        glue.get_connection(Name=n["glue_connection"])
        if has_tag(glue.get_tags(ResourceArn=arn)["Tags"]):
            plan.add(f"Glue connection {n['glue_connection']}", lambda: glue.delete_connection(ConnectionName=n["glue_connection"]))
        else:
            say(f"  skip: Glue connection {n['glue_connection']} is not tagged {TAG_KEY}={TAG_VALUE}")
    except ClientError as e:
        if code(e) != "EntityNotFoundException":
            raise
    try:
        glue.get_database(Name="pulse")
        if has_tag(glue.get_tags(ResourceArn=f"arn:aws:glue:{lab.region}:{lab.account}:database/pulse")["Tags"]):
            plan.add("Glue database pulse and its 8 tables (the Parquet files go with the data bucket)",
                     lambda: glue.delete_database(Name="pulse"))
        else:
            say(f"  skip: Glue database pulse is not tagged {TAG_KEY}={TAG_VALUE}")
    except ClientError as e:
        if code(e) != "EntityNotFoundException":
            raise
    try:
        glue.get_database(Name=n["staging_db"])
        db_arn = f"arn:aws:glue:{lab.region}:{lab.account}:database/{n['staging_db']}"
        if has_tag(glue.get_tags(ResourceArn=db_arn)["Tags"]):
            plan.add(f"Glue database {n['staging_db']} (staging)", lambda: glue.delete_database(Name=n["staging_db"]))
    except ClientError as e:
        if code(e) != "EntityNotFoundException":
            raise


def find_s3tables(lab, state, plan):
    s3t = lab.c("s3tables")
    buckets = s3t.list_table_buckets()["tableBuckets"]
    ours = [b for b in buckets if b["name"] == lab.names["table_bucket"]
            and has_tag(s3t.list_tags_for_resource(resourceArn=b["arn"]).get("tags", {}))]
    for b in ours:
        def delete(b=b):
            for ns in s3t.list_namespaces(tableBucketARN=b["arn"]).get("namespaces", []):
                name = ns["namespace"][0]
                for t in s3t.list_tables(tableBucketARN=b["arn"], namespace=name).get("tables", []):
                    s3t.delete_table(tableBucketARN=b["arn"], namespace=name, name=t["name"])
                    say(f"    deleted table {name}.{t['name']}")
                s3t.delete_namespace(tableBucketARN=b["arn"], namespace=name)
                say(f"    deleted namespace {name}")
            s3t.delete_table_bucket(tableBucketARN=b["arn"])
        plan.add(f"S3 table bucket {b['name']} with its namespaces and tables", delete)

    others = [b["name"] for b in buckets if b not in ours]
    if state.get("integration_created_by_lab"):
        if others:
            say(f"  keep: S3 Tables integration (other table buckets exist: {', '.join(others)})")
        else:
            glue, lf, iam = lab.c("glue"), lab.c("lakeformation"), lab.c("iam")
            resource = f"arn:aws:s3tables:{lab.region}:{lab.account}:bucket/*"
            role = lab.names["lf_role"]

            def delete_integration():
                try:
                    glue.delete_catalog(CatalogId="s3tablescatalog")
                    say("    deleted Glue catalog s3tablescatalog")
                except ClientError as e:
                    if code(e) != "EntityNotFoundException":
                        raise
                try:
                    lf.deregister_resource(ResourceArn=resource)
                    say("    deregistered S3 table buckets from Lake Formation")
                except ClientError as e:
                    if code(e) != "EntityNotFoundException":
                        raise
                try:
                    if has_tag(iam.list_role_tags(RoleName=role)["Tags"]):
                        for p in iam.list_role_policies(RoleName=role)["PolicyNames"]:
                            iam.delete_role_policy(RoleName=role, PolicyName=p)
                        iam.delete_role(RoleName=role)
                        say(f"    deleted IAM role {role}")
                except ClientError as e:
                    if code(e) != "NoSuchEntity":
                        raise
                state["integration_created_by_lab"] = False
            plan.add("ACCOUNT-WIDE S3 Tables integration created by this lab (s3tablescatalog, Lake Formation "
                     f"registration, IAM role {role})", delete_integration)
    else:
        say("  keep: S3 Tables integration (not created by this lab, or not recorded)")


def find_athena(lab, state, plan):
    ath = lab.c("athena")
    wg = lab.names["workgroup"]
    try:
        ath.get_work_group(WorkGroup=wg)
    except ClientError:
        return
    arn = f"arn:aws:athena:{lab.region}:{lab.account}:workgroup/{wg}"
    if has_tag(ath.list_tags_for_resource(ResourceARN=arn)["Tags"]):
        plan.add(f"Athena workgroup {wg}", lambda: ath.delete_work_group(WorkGroup=wg, RecursiveDeleteOption=True))
    else:
        say(f"  skip: Athena workgroup {wg} is not tagged")


def find_buckets(lab, state, plan):
    s3 = lab.c("s3")
    for b in (lab.names["data_bucket"], lab.names["site_bucket"]):
        try:
            tags = s3.get_bucket_tagging(Bucket=b, ExpectedBucketOwner=lab.account)["TagSet"]
        except ClientError as e:
            if code(e) in ("NoSuchBucket", "404", "NoSuchTagSet", "AccessDenied"):
                if code(e) == "NoSuchTagSet":
                    say(f"  skip: bucket {b} has no tags")
                continue
            raise
        if not has_tag(tags):
            say(f"  skip: bucket {b} is not tagged")
            continue

        def delete(b=b):
            bucket = lab.session.resource("s3").Bucket(b)
            bucket.object_versions.delete()
            bucket.objects.all().delete()
            s3.delete_bucket(Bucket=b, ExpectedBucketOwner=lab.account)
        plan.add(f"S3 bucket {b} and all its objects", delete)


def find_aurora(lab, state, plan):
    rds = lab.c("rds")
    n = lab.names
    try:
        cl = rds.describe_db_clusters(DBClusterIdentifier=n["cluster"])["DBClusters"][0]
    except ClientError as e:
        if code(e) == "DBClusterNotFoundFault":
            cl = None
        else:
            raise
    if cl:
        if not has_tag(cl.get("TagList", [])):
            say(f"  skip: Aurora cluster {n['cluster']} is not tagged")
        else:
            def delete():
                for m in cl["DBClusterMembers"]:
                    try:
                        rds.delete_db_instance(DBInstanceIdentifier=m["DBInstanceIdentifier"], DeleteAutomatedBackups=True)
                        say(f"    deleting instance {m['DBInstanceIdentifier']}")
                    except ClientError as e:
                        if code(e) not in ("DBInstanceNotFound", "InvalidDBInstanceState"):
                            raise
                for m in cl["DBClusterMembers"]:
                    rds.get_waiter("db_instance_deleted").wait(DBInstanceIdentifier=m["DBInstanceIdentifier"],
                                                               WaiterConfig={"Delay": 30, "MaxAttempts": 60})
                rds.delete_db_cluster(DBClusterIdentifier=n["cluster"], SkipFinalSnapshot=True, DeleteAutomatedBackups=True)
                say("    deleting cluster (its RDS-managed password secret is removed with it)")
                wait_until(lambda: not rds.describe_db_clusters(Filters=[{"Name": "db-cluster-id", "Values": [n["cluster"]]}])["DBClusters"],
                           "Aurora cluster deletion", every=30)
            plan.add(f"Aurora cluster {n['cluster']} and its instances (no final snapshot)", delete)
    try:
        sg = rds.describe_db_subnet_groups(DBSubnetGroupName=n["db_subnet_group"])["DBSubnetGroups"][0]
        if has_tag(rds.list_tags_for_resource(ResourceName=sg["DBSubnetGroupArn"])["TagList"]):
            plan.add(f"DB subnet group {n['db_subnet_group']}", lambda: rds.delete_db_subnet_group(DBSubnetGroupName=n["db_subnet_group"]))
    except ClientError as e:
        if code(e) != "DBSubnetGroupNotFoundFault":
            raise


def find_secrets(lab, state, plan, force):
    sm = lab.c("secretsmanager")
    for s in sm.list_secrets(Filters=[{"Key": "tag-key", "Values": [TAG_KEY]}, {"Key": "tag-value", "Values": [TAG_VALUE]}])["SecretList"]:
        if not has_tag(s.get("Tags", [])):
            continue
        if s.get("OwningService") or s["Name"].startswith("rds!"):
            continue                       # managed by RDS: removed together with the Aurora cluster
        if force:
            plan.add(f"Secrets Manager {s['Name']} (immediately, no recovery)",
                     lambda s=s: sm.delete_secret(SecretId=s["ARN"], ForceDeleteWithoutRecovery=True))
        else:
            plan.add(f"Secrets Manager {s['Name']} (7-day recovery window)",
                     lambda s=s: sm.delete_secret(SecretId=s["ARN"], RecoveryWindowInDays=7))


def find_vpc(lab, state, plan):
    ec2 = lab.c("ec2")
    vpcs = ec2.describe_vpcs(Filters=[{"Name": f"tag:{TAG_KEY}", "Values": [TAG_VALUE]},
                                      {"Name": "tag:Name", "Values": [lab.names["vpc"]]}])["Vpcs"]
    for v in vpcs:
        vid = v["VpcId"]

        def delete(vid=vid):
            f = [{"Name": "vpc-id", "Values": [vid]}]
            eps = [e["VpcEndpointId"] for e in ec2.describe_vpc_endpoints(Filters=f)["VpcEndpoints"]]
            if eps:
                ec2.delete_vpc_endpoints(VpcEndpointIds=eps)
                say(f"    deleting VPC endpoints {', '.join(eps)}")
                wait_until(lambda: not [e for e in ec2.describe_vpc_endpoints(Filters=f)["VpcEndpoints"]
                                        if e["State"] not in ("deleted",)], "VPC endpoint deletion", every=15)
            # network interfaces left by Glue / AWS Context
            def leftover_enis():
                enis = ec2.describe_network_interfaces(Filters=f)["NetworkInterfaces"]
                for eni in enis:
                    if eni["Status"] == "available":
                        try:
                            ec2.delete_network_interface(NetworkInterfaceId=eni["NetworkInterfaceId"])
                        except ClientError:
                            pass
                return not ec2.describe_network_interfaces(Filters=f)["NetworkInterfaces"]
            wait_until(leftover_enis, "network interfaces in the VPC to be released", timeout=1800, every=30)
            for sg in ec2.describe_security_groups(Filters=f)["SecurityGroups"]:
                if sg["GroupName"] != "default" and sg.get("IpPermissions"):
                    ec2.revoke_security_group_ingress(GroupId=sg["GroupId"], IpPermissions=sg["IpPermissions"])
            for sg in ec2.describe_security_groups(Filters=f)["SecurityGroups"]:
                if sg["GroupName"] != "default":
                    ec2.delete_security_group(GroupId=sg["GroupId"])
            for sn in ec2.describe_subnets(Filters=f)["Subnets"]:
                ec2.delete_subnet(SubnetId=sn["SubnetId"])
            for rt in ec2.describe_route_tables(Filters=f)["RouteTables"]:
                if not any(a.get("Main") for a in rt.get("Associations", [])):
                    ec2.delete_route_table(RouteTableId=rt["RouteTableId"])
            ec2.delete_vpc(VpcId=vid)
        plan.add(f"VPC {vid} ({lab.names['vpc']}) with its endpoints, security groups and subnets", delete)


def find_iam(lab, state, plan):
    iam = lab.c("iam")
    skip = {lab.names["lf_role"]}               # handled with the S3 Tables integration
    for page in iam.get_paginator("list_roles").paginate():
        for r in page["Roles"]:
            if not r["RoleName"].lower().startswith("pulse-lab") or r["RoleName"] in skip:
                continue
            if not has_tag(iam.list_role_tags(RoleName=r["RoleName"])["Tags"]):
                continue

            def delete(name=r["RoleName"]):
                for p in iam.list_role_policies(RoleName=name)["PolicyNames"]:
                    iam.delete_role_policy(RoleName=name, PolicyName=p)
                for p in iam.list_attached_role_policies(RoleName=name)["AttachedPolicies"]:
                    iam.detach_role_policy(RoleName=name, PolicyArn=p["PolicyArn"])
                for ip in iam.list_instance_profiles_for_role(RoleName=name)["InstanceProfiles"]:
                    iam.remove_role_from_instance_profile(InstanceProfileName=ip["InstanceProfileName"], RoleName=name)
                iam.delete_role(RoleName=name)
            plan.add(f"IAM role {r['RoleName']}", delete)


def find_tester_policy(lab, state, plan):
    """Inline policies added to the (untagged, pre-existing) kestrel tester role. Only these policies are removed;
    Lake Formation grants on the usage table go away with the table."""
    iam = lab.c("iam")
    role = state.get("tester_role", "kestrel-context-tester")
    try:
        existing = iam.list_role_policies(RoleName=role)["PolicyNames"]
    except ClientError as e:
        if code(e) != "NoSuchEntity":
            raise
        return
    for policy in ("pulse-lab-aurora-read", "pulse-lab-context-access"):
        if policy in existing:
            plan.add(f"Inline policy {policy} on IAM role {role} (the role and its other policies stay)",
                     lambda policy=policy: iam.delete_role_policy(RoleName=role, PolicyName=policy))


def leftovers(lab):
    arns = []
    for page in lab.c("resourcegroupstaggingapi").get_paginator("get_resources").paginate(
            TagFilters=[{"Key": TAG_KEY, "Values": [TAG_VALUE]}]):
        arns += [r["ResourceARN"] for r in page["ResourceTagMappingList"]]
    return arns


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--delete", action="store_true", help="actually delete (default is a dry run)")
    ap.add_argument("--force-delete-secrets", action="store_true", help="skip the 7-day recovery window for secrets")
    ap.add_argument("--profile", default=None)
    args = ap.parse_args()

    lab = Lab(profile=args.profile) if args.profile else Lab()
    state = load_state()
    say(f"Account ...{lab.account[-4:]}, region {lab.region}. Looking for resources tagged {TAG_KEY}={TAG_VALUE}.\n")
    plan = Plan()
    find_context(lab, state, plan)
    find_knowledge_base(lab, state, plan)
    find_cloudfront(lab, state, plan)
    find_glue(lab, state, plan)
    find_s3tables(lab, state, plan)
    find_athena(lab, state, plan)
    find_buckets(lab, state, plan)
    find_aurora(lab, state, plan)
    find_secrets(lab, state, plan, args.force_delete_secrets)
    find_vpc(lab, state, plan)
    find_iam(lab, state, plan)
    find_tester_policy(lab, state, plan)

    if not plan.actions:
        say("Nothing to delete.")
    else:
        say("Would delete, in this order:" if not args.delete else "Will delete, in this order:")
        for i, (desc, _) in enumerate(plan.actions, 1):
            say(f"  {i:2d}. {desc}")
    if not args.delete:
        say("\nDry run only. Re-run with --delete to delete these.")
        return
    if not plan.actions:
        return
    if input('\nType "delete pulse-lab" to continue: ').strip() != "delete pulse-lab":
        say("Cancelled. Nothing was deleted.")
        return
    failed = []
    for desc, fn in plan.actions:
        say(f"\n- {desc}")
        try:
            fn()
            say("    done")
        except Exception as e:  # keep going so one failure doesn't strand the rest
            failed.append(desc)
            say(f"    FAILED: {type(e).__name__}: {str(e)[:300]}")
        save_state(state)
    time.sleep(5)
    left = [a for a in leftovers(lab) if ":secret:" not in a or args.force_delete_secrets]
    say("\nStill tagged project=pulse-lab (tag listings can lag by a few minutes):" if left else "\nNo tagged resources left.")
    for a in left:
        say(f"  {a}")
    if failed:
        say(f"\n{len(failed)} step(s) failed; fix the cause and re-run. They are listed above.")
    elif STATE_FILE.exists():
        STATE_FILE.unlink()
        say("Removed .pulse-lab-state.json")


if __name__ == "__main__":
    main()
