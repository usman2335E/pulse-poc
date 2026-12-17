"""Store the Google Drive connector credentials in AWS Secrets Manager, without writing or printing them.

Run it yourself in a terminal (it prompts with hidden input):

    $env:PYTHONUTF8 = "1"
    .\\.venv\\Scripts\\python.exe scripts\\store_drive_connector_creds.py                      # OAuth (default)
    .\\.venv\\Scripts\\python.exe scripts\\store_drive_connector_creds.py --mode service-account --key-file C:\\path\\key.json

Keys stored, per the Bedrock Google Drive connector docs:
    OAuth:            clientId, clientSecret, refreshToken
    Service account:  clientEmail, privateKey, adminAccountEmail

Creates (or, after you confirm, updates) `pulse-lab/google-drive` in Secrets Manager, us-east-1, tagged project=pulse-lab.
Only the ARN and key names are printed, never the values. Cost: about 0.40 USD a month.
"""
import argparse
import getpass
import json
import sys
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

TAGS = [{"Key": "project", "Value": "pulse-lab"}]


def ask(label, hidden=True):
    while True:
        v = (getpass.getpass(f"{label} (hidden): ") if hidden else input(f"{label}: ")).strip()
        if v:
            return v
        print("  Empty value, try again.")


def oauth_values():
    cid = ask("OAuth client ID")
    if not cid.endswith(".apps.googleusercontent.com"):
        print("  Warning: client IDs usually end with .apps.googleusercontent.com")
    client_key = ask("OAuth client secret")
    token = ask("Refresh token")
    if not token.startswith("1//"):
        print("  Warning: Google refresh tokens usually start with 1//. Check you copied the refresh token, not the access token.")
    return {"clientId": cid, "clientSecret": client_key, "refreshToken": token}


def service_account_values(key_file):
    data = json.loads(Path(key_file).read_text(encoding="utf-8"))
    if data.get("type") != "service_account" or "private_key" not in data:
        sys.exit("That file is not a Google service account key (expected type=service_account and private_key).")
    admin = ask("Workspace admin email the connector acts as (adminAccountEmail)", hidden=False)
    print(f"  Read key for {data['client_email']}. Delete or move the key file somewhere safe once this succeeds.")
    return {"clientEmail": data["client_email"], "privateKey": data["private_key"], "adminAccountEmail": admin}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mode", choices=["oauth", "service-account"], default="oauth")
    ap.add_argument("--key-file", help="service account JSON key (service-account mode)")
    ap.add_argument("--profile", default="usman-learning")
    ap.add_argument("--region", default="us-east-1")
    ap.add_argument("--name", default="pulse-lab/google-drive")
    ap.add_argument("--dry-run", action="store_true", help="prompt and validate, but don't call AWS")
    args = ap.parse_args()

    if args.mode == "service-account" and not args.key_file:
        sys.exit("--key-file is required with --mode service-account")

    values = oauth_values() if args.mode == "oauth" else service_account_values(args.key_file)
    body = json.dumps(values)
    print(f"Prepared value with keys: {', '.join(values)}")
    if args.dry_run:
        print(f"Dry run: would store it as {args.name} in {args.region} (profile {args.profile}). Nothing sent.")
        return

    sm = boto3.Session(profile_name=args.profile, region_name=args.region).client("secretsmanager")
    try:
        existing = sm.describe_secret(SecretId=args.name)
    except ClientError as e:
        if e.response["Error"]["Code"] != "ResourceNotFoundException":
            raise
        existing = None

    if existing:
        if input(f"{args.name} already exists. Replace its value? [y/N] ").strip().lower() != "y":
            print("Left unchanged.")
            return
        sm.put_secret_value(SecretId=args.name, SecretString=body)
        sm.tag_resource(SecretId=args.name, Tags=TAGS)
        arn = existing["ARN"]
        print(f"Updated {arn}")
    else:
        arn = sm.create_secret(Name=args.name, SecretString=body, Tags=TAGS,
                               Description=f"Pulse lab: Google Drive connector credentials ({args.mode})")["ARN"]
        print(f"Created {arn}")
    del body, values
    print("Use this ARN when you create the Google Drive connection.")


if __name__ == "__main__":
    main()
