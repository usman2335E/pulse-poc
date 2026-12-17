"""Single source of truth for the Pulse lab: fixed date, seed, plans, features, add-ons and trap sizes.

Every relative date in the generator, documents, website and expected answers is derived from TODAY.
"""
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DUCKDB_PATH = DATA_DIR / "lab.duckdb"

# ---------------------------------------------------------------- fixed date and seed
TODAY = date(2026, 12, 15)          # "today" for every relative date in the lab
SEED = 42

USAGE_DAYS = 90
USAGE_START = TODAY - timedelta(days=USAGE_DAYS - 1)        # 2026-09-17
LAST_30_START = TODAY - timedelta(days=29)                   # 2026-11-16 (30 days incl. today)
LAST_MONTH_START = date(2026, 11, 1)                         # "last month" = November 2026
LAST_MONTH_END = date(2026, 11, 30)
NEXT_60_START = TODAY + timedelta(days=1)                    # 2026-12-16
NEXT_60_END = TODAY + timedelta(days=60)                     # 2027-02-13
NEXT_QUARTER = "Q1 2027 (1 January to 31 March 2027)"
LEGACY_REPORTS_SUNSET = date(2027, 3, 31)                    # last day of next quarter

# ---------------------------------------------------------------- releases (every two weeks)
FIRST_RELEASE = date(2025, 12, 3)
FIRST_MINOR = 8                     # first release is v3.8
V4_INDEX = 13                       # the 14th release is v4.0 (2026-06-03)


def release_versions():
    """Return [(version, release_date)] from FIRST_RELEASE up to TODAY."""
    out, i = [], 0
    while True:
        d = FIRST_RELEASE + timedelta(days=14 * i)
        if d > TODAY:
            break
        v = f"3.{FIRST_MINOR + i}" if i < V4_INDEX else f"4.{i - V4_INDEX}"
        out.append((v, d))
        i += 1
    return out


RELEASES = release_versions()
RELEASE_DATE = dict(RELEASES)
V4_DATE = RELEASE_DATE["4.0"]                                # 2026-06-03

# ---------------------------------------------------------------- plans
# (plan_id, plan_key, display_name, tier_rank, list price per agent per month in USD)
PLANS = [
    (1, "free", "Free", 1, 0),
    (2, "team", "Team", 2, 19),
    (3, "business", "Business", 3, 49),
    (4, "enterprise", "Enterprise", 4, 99),
]
PLAN_ID = {p[1]: p[0] for p in PLANS}

# ---------------------------------------------------------------- features (40)
# (flag_key, display_name, code_name, category, lifecycle_status, min_plan or None, introduced_in, status_since)
#   min_plan None = not in any plan (beta or retired). plan_features stores only the lowest plan.
FEATURES = [
    # Free
    ("ticketing_core", "Ticketing", None, "Core", "ga", "free", "3.8", "3.8"),
    ("email_channel", "Email Channel", None, "Channels", "ga", "free", "3.8", "3.8"),
    ("shared_inbox", "Shared Inbox", None, "Core", "ga", "free", "3.8", "3.8"),
    ("canned_responses", "Canned Responses", None, "Productivity", "ga", "free", "3.8", "3.8"),
    ("help_center_basic", "Help Center (Basic)", None, "Self-service", "ga", "free", "3.8", "3.8"),
    ("mobile_app", "Mobile App", None, "Core", "ga", "free", "3.8", "3.8"),
    ("ticket_tags", "Ticket Tags", None, "Productivity", "ga", "free", "3.8", "3.8"),
    ("contact_profiles", "Contact Profiles", None, "Core", "ga", "free", "3.8", "3.8"),
    ("csat_surveys", "CSAT Surveys", None, "Analytics", "ga", "free", "3.9", "3.9"),
    ("live_chat", "Live Chat", None, "Channels", "ga", "free", "3.16", "3.16"),
    # Team
    ("automations", "Automations", None, "Workflow", "ga", "team", "3.8", "3.8"),
    ("sla_policies", "SLA Policies", None, "Workflow", "ga", "team", "3.8", "3.8"),
    ("collision_detection", "Agent Collision Detection", None, "Productivity", "ga", "team", "3.8", "3.8"),
    ("custom_fields", "Custom Fields", None, "Core", "ga", "team", "3.8", "3.8"),
    ("auto_assign_v1", "Round-Robin Assignment", None, "Routing", "ga", "team", "3.8", "3.8"),
    ("business_hours", "Business Hours", None, "Workflow", "ga", "team", "3.8", "3.8"),
    ("legacy_reports", "Legacy Reports", None, "Analytics", "deprecated", "team", "3.8", "4.5"),
    ("analytics_dashboards", "Analytics Dashboards", None, "Analytics", "ga", "team", "3.14", "3.14"),
    ("integrations_marketplace", "Integrations Marketplace", None, "Platform", "ga", "team", "3.8", "3.8"),
    ("ticket_merge", "Ticket Merging", None, "Productivity", "ga", "team", "3.10", "3.10"),
    # Business
    ("custom_roles", "Custom Roles", None, "Admin", "ga", "business", "3.8", "3.8"),
    ("skills_routing", "Skills-Based Routing", None, "Routing", "ga", "business", "3.11", "3.11"),
    ("multilingual_help_center", "Multilingual Help Center", None, "Self-service", "ga", "business", "3.12", "3.12"),
    ("approval_workflows", "Approval Workflows", None, "Workflow", "ga", "business", "3.15", "3.15"),
    ("api_rate_boost", "Higher API Limits", None, "Platform", "ga", "business", "3.8", "3.8"),
    ("sandbox", "Sandbox Environment", None, "Platform", "ga", "business", "3.13", "3.13"),
    ("scheduled_reports", "Scheduled Reports", None, "Analytics", "ga", "business", "3.17", "3.17"),
    ("custom_objects", "Custom Objects", None, "Platform", "ga", "business", "4.3", "4.3"),
    ("side_conversations", "Side Conversations", None, "Productivity", "ga", "business", "4.7", "4.7"),
    # Enterprise
    ("saml_sso", "SAML Single Sign-On", None, "Security", "ga", "enterprise", "3.8", "3.8"),
    ("scim_provisioning", "SCIM User Provisioning", None, "Security", "ga", "enterprise", "3.19", "3.19"),
    ("ip_allowlist", "IP Allowlisting", None, "Security", "ga", "enterprise", "3.8", "3.8"),
    ("data_retention_policies", "Custom Data Retention", None, "Security", "ga", "enterprise", "4.1", "4.1"),
    ("multi_brand", "Multi-Brand Workspaces", None, "Admin", "ga", "enterprise", "3.8", "3.8"),
    ("hipaa_controls", "HIPAA Controls", None, "Security", "ga", "enterprise", "4.4", "4.4"),
    ("uptime_sla_9995", "99.95% Uptime SLA", None, "Platform", "ga", "enterprise", "3.8", "3.8"),
    ("audit_trail_export", "Audit Trail Export", None, "Security", "ga", "enterprise", "4.6", "4.6"),
    # Beta (not in any plan; beta-program customers on Team or above only)
    ("auto_assign_v2", "Smart Routing", "Project Falcon", "Routing", "beta", None, "3.18", "3.18"),
    ("ai_summaries", "AI Ticket Summaries", "Project Heron", "Productivity", "beta", None, "4.8", "4.8"),
    # Retired
    ("classic_chat_widget", "Classic Chat Widget", None, "Channels", "retired", None, "3.8", "4.2"),
]
FEATURE_EXTRA = {
    "legacy_reports": {"sunset_date": LEGACY_REPORTS_SUNSET, "replacement": "analytics_dashboards"},
    "classic_chat_widget": {"sunset_date": RELEASE_DATE["4.2"], "replacement": "live_chat"},
    "auto_assign_v2": {"ga_target_plan": "business"},
    "ai_summaries": {"ga_target_plan": "enterprise"},
}
# SSO moved from Business to Enterprise in v4.0 (plan_features.effective_from_version records it)
SSO_PREVIOUS_PLAN = "business"
SSO_MOVED_IN = "4.0"

# ---------------------------------------------------------------- add-ons (4)
# (addon_id, addon_key, display_name, min_plan, USD per month)
ADD_ONS = [
    (1, "audit_log", "Audit Log", "business", 150),
    (2, "extra_storage", "Extra Storage (100 GB)", "team", 40),
    (3, "whatsapp_channel", "WhatsApp Channel", "team", 60),
    (4, "eu_data_residency", "EU Data Residency", "enterprise", 300),
]

# ---------------------------------------------------------------- customers and traps
N_CUSTOMERS = 500
PLAN_MIX = {"free": 150, "team": 170, "business": 120, "enterprise": 60}

T1_GRANDFATHERED = 30          # Business, signed up before v4.0, not yet renewed since v4.0, not churned
T1_GRANDFATHERED_LOST = 38     # Business, signed up before v4.0, already renewed since v4.0 (override expired)
T1_CHURNED_WITH_OVERRIDE = 2   # churned Business customers whose grandfather override never expired (decoy)
T1_SALES_EXCEPTION = 1         # Business, signed up after v4.0, SSO by sales exception
T3_LEGACY_REPORTS_RECENT = 60  # customers with Legacy Reports usage in the last 30 days
T3_SUSPENDED_AMONG_THEM = 3    # of which status = suspended (not active)
T4_TEAM_WITH_AUDIT_LOG = 3
T5_ACTIVE_NO_RECENT_USAGE = 25
T6_BETA_LEAKAGE = 5
BETA_PROGRAM_SIZE = 40

# ---------------------------------------------------------------- AWS and connectors (identifiers, not credentials)
AWS_PROFILE = "usman-learning"       # SSO AdministratorAccess; creates resources
AWS_REGION = "us-east-1"             # same region as the kestrel-scale Agent Context
TAG = {"project": "pulse-lab"}
DRIVE_SECRET_NAME = "pulse-lab/google-drive"   # OAuth: clientId, clientSecret, refreshToken
# Google Drive folders in the user's My Drive, for the connector's inclusionFolderIds (OAuth only)
DRIVE_FOLDER_IDS = {
    "Pulse Product (lab)": "1utEB9yGekRsxWk7-_hG9vleM2vHt3DBP",
    "Release notes": "1uQXq-9R7BF5DbqiEhoUfaMMZzdV_B2Jt",
    "Drafts": "1hIridcLCAZqXP2hG_G5VqzmzzJg5TFHS",
}
