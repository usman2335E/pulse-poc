"""Generate the Pulse lab data (fixed seed, fictional names) and load a local DuckDB copy.

Run:  python -m pulse_lab.generate
Writes data/pulse/*.csv (Glue database pulse; was Aurora until 18 Dec 2026), data/usage/feature_usage_daily.csv (S3 Tables) and data/lab.duckdb.
"""
import csv
import random
import shutil
from datetime import date, timedelta

import duckdb
from faker import Faker

from . import config as C

rng = random.Random(C.SEED)
fake = Faker("en_US")
Faker.seed(C.SEED)

RANK = {p[1]: p[3] for p in C.PLANS}
PLAN_KEY_BY_ID = {p[0]: p[1] for p in C.PLANS}
REGIONS = ["NA", "EMEA", "APAC", "LATAM"]
REGION_W = [45, 30, 18, 7]
CSMS = [fake.name() for _ in range(8)]
APPROVERS = [fake.name() for _ in range(4)]


def add_years(d: date, n: int) -> date:
    try:
        return d.replace(year=d.year + n)
    except ValueError:  # 29 February
        return d.replace(year=d.year + n, day=28)


def next_anniversary_after(signup: date, today: date) -> date:
    n = max(1, today.year - signup.year)
    r = add_years(signup, n)
    while r <= today:
        n += 1
        r = add_years(signup, n)
    while n > 1 and add_years(signup, n - 1) > today:
        n -= 1
        r = add_years(signup, n)
    return r


def rand_date(a: date, b: date) -> date:
    return a + timedelta(days=rng.randint(0, (b - a).days))


# ------------------------------------------------------------------ reference tables
def build_reference():
    plans = []
    for pid, key, name, rank, price in C.PLANS:
        plans.append(dict(plan_id=pid, plan_key=key, display_name=name, tier_rank=rank,
                          includes_plan_id=pid - 1 if pid > 1 else None, list_price_usd=price))

    features, plan_features, fid = [], [], {}
    descriptions = {
        "auto_assign_v2": "Assigns each ticket to the best available agent using skills, load and history. Internal code name Project Falcon; successor to Round-Robin Assignment.",
        "ai_summaries": "Generates a short summary of long ticket threads. Internal code name Project Heron.",
        "legacy_reports": "Original fixed-format reports. Deprecated in v4.5; replaced by Analytics Dashboards.",
        "classic_chat_widget": "Original website chat widget. Retired in v4.2; replaced by Live Chat.",
        "saml_sso": "Sign in with a SAML 2.0 identity provider. Moved from Business to Enterprise in v4.0.",
    }
    for i, (key, name, code, cat, status, min_plan, intro, since) in enumerate(C.FEATURES, start=1):
        extra = C.FEATURE_EXTRA.get(key, {})
        fid[key] = i
        features.append(dict(
            feature_id=i, flag_key=key, display_name=name, code_name=code, category=cat,
            lifecycle_status=status, introduced_in_version=None if intro == "3.8" else intro,
            status_since_version=None if since == "3.8" else since,
            sunset_date=extra.get("sunset_date"), replacement_flag_key=extra.get("replacement"),
            description=descriptions.get(key, f"{name} ({cat.lower()})."),
        ))
        if min_plan:
            moved = key == "saml_sso"
            plan_features.append(dict(
                feature_id=i, min_plan_id=C.PLAN_ID[min_plan],
                effective_from_version=C.SSO_MOVED_IN if moved else (None if intro == "3.8" else intro),
                previous_min_plan_id=C.PLAN_ID[C.SSO_PREVIOUS_PLAN] if moved else None,
            ))

    add_ons = [dict(addon_id=a, addon_key=k, display_name=n, min_plan_id=C.PLAN_ID[mp], price_usd_month=p)
               for a, k, n, mp, p in C.ADD_ONS]

    events = {
        "3.8": "Baseline release for this dataset (features shipped earlier have no introduced_in_version).",
        "3.14": "New: Analytics Dashboards (Team and above).",
        "3.16": "New: Live Chat, the successor to Classic Chat Widget (all plans).",
        "3.18": "Smart Routing (Project Falcon, flag auto_assign_v2) enters beta for beta-program customers on Team or above.",
        "4.0": "New packaging: SAML Single Sign-On moves from Business to Enterprise. Business customers who signed up before v4.0 keep SSO until their first renewal after 3 June 2026.",
        "4.2": "Classic Chat Widget retired; all chat traffic now uses Live Chat.",
        "4.5": f"Legacy Reports deprecated. Sunset date {C.LEGACY_REPORTS_SUNSET.isoformat()}; move to Analytics Dashboards.",
        "4.8": "AI Ticket Summaries (Project Heron, flag ai_summaries) enters beta.",
        "4.9": "Smart Routing beta expanded to all beta-program customers on Team or above. Still beta; general availability not yet scheduled.",
    }
    intro_by_version = {}
    for f in features:
        v = f["introduced_in_version"]
        if v and v not in ("3.14", "3.16", "3.18", "4.8"):
            intro_by_version.setdefault(v, []).append(f["display_name"])
    releases = []
    for i, (v, d) in enumerate(C.RELEASES, start=1):
        parts = []
        if v in events:
            parts.append(events[v])
        for n in intro_by_version.get(v, []):
            parts.append(f"New: {n}.")
        if not parts:
            parts.append("Bug fixes and performance improvements.")
        releases.append(dict(release_id=i, version=v, release_date=d,
                             release_type="major" if v.endswith(".0") else "minor",
                             summary=" ".join(parts)))
    return plans, features, plan_features, add_ons, releases, fid


# ------------------------------------------------------------------ customers
def company_name(used):
    while True:
        n = fake.company()
        if n not in used:
            used.add(n)
            return n


def slug(name):
    s = "".join(ch.lower() if ch.isalnum() else "-" for ch in name)
    return "-".join(p for p in s.split("-") if p)[:40]


def build_customers():
    """Assign plans, dates and statuses so every trap has an exact, known size."""
    today, v4 = C.TODAY, C.V4_DATE
    used, customers = set(), []
    specs = []  # (plan, role)
    # Business groups for T1
    specs += [("business", "gf_keep")] * C.T1_GRANDFATHERED
    specs += [("business", "gf_lost")] * C.T1_GRANDFATHERED_LOST
    specs += [("business", "gf_churned")] * C.T1_CHURNED_WITH_OVERRIDE
    specs += [("business", "sales_exception")] * C.T1_SALES_EXCEPTION
    n_bus_rest = C.PLAN_MIX["business"] - len(specs)
    specs += [("business", "post_v4")] * n_bus_rest
    for plan in ("free", "team", "enterprise"):
        specs += [(plan, "normal")] * C.PLAN_MIX[plan]
    rng.shuffle(specs)

    for i, (plan, role) in enumerate(specs, start=1):
        cid = f"C{i:04d}"
        name = company_name(used)
        status, churned_at = "active", None
        if role == "gf_keep":
            # next renewal falls between tomorrow and 2 June 2027, so the last renewal was before v4.0
            r = rand_date(today + timedelta(days=1), add_years(v4, 1) - timedelta(days=1))
            k = rng.choice([1, 1, 2, 2, 3, 4])
            signup = add_years(r, -k)
        elif role == "gf_lost":
            # next renewal between 3 June 2027 and 15 Dec 2027: they already renewed once after v4.0
            r = rand_date(add_years(v4, 1), add_years(today, 1))
            k = rng.choice([2, 2, 3, 4, 5])
            signup = add_years(r, -k)
        elif role == "gf_churned":
            signup = rand_date(date(2023, 1, 1), date(2025, 6, 30))
            status, churned_at = "churned", rand_date(date(2026, 9, 25), date(2026, 10, 31))
        elif role == "sales_exception":
            signup = date(2026, 8, 19)
        elif role == "post_v4":
            signup = rand_date(v4, today - timedelta(days=14))
        else:
            signup = rand_date(date(2021, 1, 4), today - timedelta(days=14))
        customers.append(dict(
            customer_id=cid, company_name=name, domain=slug(name) + ".example",
            plan_id=C.PLAN_ID[plan], signup_date=signup, renewal_date=None,
            billing_cycle=None if plan == "free" else "annual",
            seats={"free": rng.randint(1, 3), "team": rng.randint(3, 25), "business": rng.randint(15, 120),
                   "enterprise": rng.randint(80, 900)}[plan],
            region=rng.choices(REGIONS, REGION_W)[0], beta_program=False,
            status=status, churned_at=churned_at, account_owner=rng.choice(CSMS), _role=role,
        ))

    # churn and suspension among "normal" and "post_v4" customers
    pool = [c for c in customers if c["_role"] in ("normal", "post_v4")]
    rng.shuffle(pool)
    for c in pool[:44]:
        c["status"] = "churned"
        c["churned_at"] = rand_date(max(c["signup_date"] + timedelta(days=30), date(2026, 3, 1)), today - timedelta(days=20)) \
            if c["signup_date"] < today - timedelta(days=60) else today - timedelta(days=5)
    for c in pool[44:56]:
        c["status"] = "suspended"

    for c in customers:
        if c["status"] != "churned" and c["billing_cycle"] == "annual":
            c["renewal_date"] = next_anniversary_after(c["signup_date"], today)
    return customers


# ------------------------------------------------------------------ assignments for traps
def pick(cands, n, label):
    if len(cands) < n:
        raise SystemExit(f"Not enough candidates for {label}: {len(cands)} < {n}")
    return rng.sample(cands, n)


def build_assignments(customers):
    by_id = {c["customer_id"]: c for c in customers}
    rank = lambda c: RANK[PLAN_KEY_BY_ID[c["plan_id"]]]
    active = [c for c in customers if c["status"] == "active"]

    # beta program: 40 customers on Team or above, mostly active
    beta = pick([c for c in active if rank(c) >= 2 and c["_role"] not in ("gf_keep",)], C.BETA_PROGRAM_SIZE - 2, "beta")
    beta += pick([c for c in customers if c["status"] == "suspended" and rank(c) >= 2], 2, "beta suspended")
    for c in beta:
        c["beta_program"] = True
    beta_ids = {c["customer_id"] for c in beta}

    # T6: 5 active non-beta customers on Business/Enterprise use auto_assign_v2
    leak = pick([c for c in active if not c["beta_program"] and rank(c) >= 3 and c["_role"] in ("normal", "post_v4")],
                C.T6_BETA_LEAKAGE, "T6")
    leak_ids = {c["customer_id"] for c in leak}

    # T4: 3 active Team customers with Audit Log
    t4 = pick([c for c in active if rank(c) == 2 and c["customer_id"] not in beta_ids], C.T4_TEAM_WITH_AUDIT_LOG, "T4")
    t4_ids = {c["customer_id"] for c in t4}

    # T5: 25 active customers with no usage in the last 30 days
    t5 = pick([c for c in active if c["customer_id"] not in beta_ids | leak_ids | t4_ids
               and c["_role"] in ("normal", "post_v4") and c["signup_date"] < C.USAGE_START],
              C.T5_ACTIVE_NO_RECENT_USAGE, "T5")
    t5_ids = {c["customer_id"] for c in t5}
    t5_never = set(list(sorted(t5_ids))[:10])          # no usage at all in 90 days

    # T3: 60 Team+ customers use Legacy Reports in the last 30 days (57 active + 3 suspended)
    lr_cands = [c for c in active if rank(c) >= 2 and c["customer_id"] not in t5_ids]
    t3 = pick(lr_cands, C.T3_LEGACY_REPORTS_RECENT - C.T3_SUSPENDED_AMONG_THEM, "T3")
    t3 += pick([c for c in customers if c["status"] == "suspended" and rank(c) >= 2], C.T3_SUSPENDED_AMONG_THEM, "T3 susp")
    t3_ids = {c["customer_id"] for c in t3}
    # 40 more Team+ customers used Legacy Reports earlier in the window but stopped before the last 30 days
    lr_old = pick([c for c in customers if rank(c) >= 2 and c["customer_id"] not in t3_ids | t5_never
                   and (c["churned_at"] is None or c["churned_at"] > C.USAGE_START + timedelta(days=20))], 40, "T3 old")
    lr_old_ids = {c["customer_id"] for c in lr_old}

    return dict(beta_ids=beta_ids, leak_ids=leak_ids, t4_ids=t4_ids, t5_ids=t5_ids, t5_never=t5_never,
                t3_ids=t3_ids, lr_old_ids=lr_old_ids, by_id=by_id)


def build_add_ons(customers, A):
    rows = []
    rank = lambda c: RANK[PLAN_KEY_BY_ID[c["plan_id"]]]
    for c in customers:
        for addon_id, key, _, min_plan, _ in C.ADD_ONS:
            if rank(c) < RANK[min_plan]:
                continue
            p = {"audit_log": 0.35, "extra_storage": 0.15, "whatsapp_channel": 0.12, "eu_data_residency": 0.25}[key]
            if c["region"] != "EMEA" and key == "eu_data_residency":
                continue
            if rng.random() < p:
                rows.append(dict(customer_id=c["customer_id"], addon_id=addon_id,
                                 start_date=rand_date(c["signup_date"], max(c["signup_date"], C.TODAY - timedelta(days=30)))))
    for cid in sorted(A["t4_ids"]):
        c = A["by_id"][cid]
        rows.append(dict(customer_id=cid, addon_id=1, start_date=rand_date(date(2026, 7, 1), date(2026, 10, 31))))
    return rows


def build_overrides(customers):
    rows, oid = [], 0
    v4 = C.V4_DATE
    for c in sorted(customers, key=lambda x: x["customer_id"]):
        role = c["_role"]
        if role in ("gf_keep", "gf_lost", "gf_churned"):
            oid += 1
            if role == "gf_churned":
                exp = next_anniversary_after(c["signup_date"], C.TODAY)   # never revisited after churn
            elif role == "gf_keep":
                exp = c["renewal_date"]
            else:
                exp = add_years(c["renewal_date"], -1)                   # renewal already happened after v4.0
            rows.append(dict(override_id=oid, customer_id=c["customer_id"], flag_key="saml_sso", override_type="grant",
                             reason="grandfathered_v4_packaging", starts_at=v4, expires_at=exp,
                             approved_by="Packaging migration (automated)",
                             notes="Signed up before v4.0 on Business; keeps SAML SSO until first renewal after v4.0."))
        elif role == "sales_exception":
            oid += 1
            rows.append(dict(override_id=oid, customer_id=c["customer_id"], flag_key="saml_sso", override_type="grant",
                             reason="sales_exception", starts_at=c["signup_date"], expires_at=c["renewal_date"],
                             approved_by=APPROVERS[0], notes="Deal desk exception: SSO on Business for the first contract year."))
    # noise: pilots and support escalations unrelated to renewals
    eligible = [c for c in customers if c["status"] == "active" and c["_role"] in ("normal", "post_v4")]
    bus = [c for c in eligible if PLAN_KEY_BY_ID[c["plan_id"]] == "business"]
    team = [c for c in eligible if PLAN_KEY_BY_ID[c["plan_id"]] == "team"]
    for c in rng.sample(bus, 2):
        oid += 1
        rows.append(dict(override_id=oid, customer_id=c["customer_id"], flag_key="multi_brand", override_type="grant",
                         reason="pilot", starts_at=date(2026, 10, 1), expires_at=date(2027, 4, 30),
                         approved_by=APPROVERS[1], notes="Multi-brand pilot ahead of possible Enterprise upgrade."))
    for c in rng.sample(team, 2):
        oid += 1
        rows.append(dict(override_id=oid, customer_id=c["customer_id"], flag_key="api_rate_boost", override_type="grant",
                         reason="support_escalation", starts_at=date(2026, 11, 2), expires_at=date(2027, 3, 15),
                         approved_by=APPROVERS[2], notes="Temporary higher API limits during data migration."))
    return rows


# ------------------------------------------------------------------ usage
def build_usage(customers, features, plan_features, add_on_rows, overrides, A):
    fkey = {f["feature_id"]: f["flag_key"] for f in features}
    min_rank = {fkey[pf["feature_id"]]: pf["min_plan_id"] for pf in plan_features}
    addons_by_c = {}
    for r in add_on_rows:
        addons_by_c.setdefault(r["customer_id"], set()).add(r["addon_id"])
    sso_until = {}
    for o in overrides:
        if o["flag_key"] == "saml_sso":
            sso_until[o["customer_id"]] = o["expires_at"]
    core = {"ticketing_core", "email_channel", "shared_inbox"}
    days = [C.USAGE_START + timedelta(days=i) for i in range(C.USAGE_DAYS)]
    rows = []

    for c in customers:
        cid, rank = c["customer_id"], c["plan_id"]
        if cid in A["t5_never"]:
            continue
        last_day = C.TODAY
        if c["churned_at"]:
            last_day = c["churned_at"] - timedelta(days=1)
        elif c["status"] == "suspended":
            last_day = C.TODAY - timedelta(days=rng.randint(3, 8)) if cid in A["t3_ids"] else rand_date(
                C.USAGE_START + timedelta(days=10), C.LAST_30_START - timedelta(days=1))
        if cid in A["t5_ids"]:
            last_day = rand_date(C.USAGE_START + timedelta(days=5), C.LAST_30_START - timedelta(days=1))
        first_day = max(C.USAGE_START, c["signup_date"])
        if last_day < first_day:
            continue

        # features this customer is entitled to and uses
        entitled = [k for k, mr in min_rank.items()
                    if mr <= rank and k not in ("legacy_reports", "saml_sso")]
        used = set(core) | {k for k in entitled if k not in core and rng.random() < 0.35}
        if rank == 4 or (cid in sso_until):
            used.add("saml_sso")
        if 1 in addons_by_c.get(cid, set()):
            used.add("audit_log")
        if cid in A["beta_ids"] and rng.random() < 0.8:
            used.add("auto_assign_v2")
            if rank == 4 and rng.random() < 0.6:
                used.add("ai_summaries")
        if cid in A["leak_ids"]:
            used.add("auto_assign_v2")
        lr_until = None
        if cid in A["t3_ids"]:
            lr_until = last_day
        elif cid in A["lr_old_ids"]:
            lr_until = rand_date(C.USAGE_START + timedelta(days=7), C.LAST_30_START - timedelta(days=2))
        if lr_until:
            used.add("legacy_reports")

        activity = rng.uniform(0.55, 0.95)
        agents = max(1, int(c["seats"] * rng.uniform(0.3, 0.8)))
        recent_needed = c["status"] == "active" and cid not in A["t5_ids"]
        for d in days:
            if d < first_day or d > last_day:
                continue
            forced_recent = recent_needed and d == last_day        # every active non-T5 customer uses Pulse today
            leak_day = cid in A["leak_ids"] and d.day in (3, 10, 17, 24)   # T6: guaranteed November usage
            lr_day = lr_until is not None and d == lr_until
            if not (forced_recent or leak_day or lr_day) and rng.random() > activity:
                continue
            for k in sorted(used):
                if k == "saml_sso" and cid in sso_until and rank != 4 and d >= sso_until[cid]:
                    continue
                if k == "legacy_reports" and d > lr_until:
                    continue
                must = (k == "ticketing_core" and forced_recent) \
                    or (k == "legacy_reports" and lr_day) \
                    or (k == "auto_assign_v2" and leak_day)
                if not must and rng.random() > (0.9 if k in core else 0.45):
                    continue
                rows.append(dict(usage_date=d, customer_id=cid, flag_key=k,
                                 event_count=rng.randint(1, 40) * (3 if k in core else 1),
                                 active_agents=rng.randint(1, agents)))
    rows.sort(key=lambda r: (r["usage_date"], r["customer_id"], r["flag_key"]))
    return rows


# ------------------------------------------------------------------ output
TABLE_COLUMNS = {
    "plans": ["plan_id", "plan_key", "display_name", "tier_rank", "includes_plan_id", "list_price_usd"],
    "features": ["feature_id", "flag_key", "display_name", "code_name", "category", "lifecycle_status",
                 "introduced_in_version", "status_since_version", "sunset_date", "replacement_flag_key", "description"],
    "plan_features": ["feature_id", "min_plan_id", "effective_from_version", "previous_min_plan_id"],
    "add_ons": ["addon_id", "addon_key", "display_name", "min_plan_id", "price_usd_month"],
    "releases": ["release_id", "version", "release_date", "release_type", "summary"],
    "customers": ["customer_id", "company_name", "domain", "plan_id", "signup_date", "renewal_date", "billing_cycle",
                  "seats", "region", "beta_program", "status", "churned_at", "account_owner"],
    "customer_add_ons": ["customer_id", "addon_id", "start_date"],
    "entitlement_overrides": ["override_id", "customer_id", "flag_key", "override_type", "reason", "starts_at",
                              "expires_at", "approved_by", "notes"],
    "feature_usage_daily": ["usage_date", "customer_id", "flag_key", "event_count", "active_agents"],
}


def write_csv(path, cols, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for r in rows:
            out = []
            for col in cols:
                v = r.get(col)
                out.append("" if v is None else ("true" if v is True else "false" if v is False else v))
            w.writerow(out)


def main():
    plans, features, plan_features, add_ons, releases, _ = build_reference()
    customers = build_customers()
    A = build_assignments(customers)
    cust_add_ons = build_add_ons(customers, A)
    overrides = build_overrides(customers)
    usage = build_usage(customers, features, plan_features, cust_add_ons, overrides, A)

    if C.DATA_DIR.exists():
        shutil.rmtree(C.DATA_DIR)
    tables = dict(plans=plans, features=features, plan_features=plan_features, add_ons=add_ons, releases=releases,
                  customers=customers, customer_add_ons=cust_add_ons, entitlement_overrides=overrides)
    for name, rows in tables.items():
        write_csv(C.DATA_DIR / "pulse" / f"{name}.csv", TABLE_COLUMNS[name], rows)
    write_csv(C.DATA_DIR / "usage" / "feature_usage_daily.csv", TABLE_COLUMNS["feature_usage_daily"], usage)

    con = duckdb.connect(str(C.DUCKDB_PATH))
    con.execute((C.ROOT / "sql" / "schema.sql").read_text(encoding="utf-8"))
    for name in tables:
        con.execute(f"INSERT INTO pulse.{name} SELECT * FROM read_csv('{(C.DATA_DIR / 'pulse' / (name + '.csv')).as_posix()}', header=true, nullstr='', all_varchar=false)")
    con.execute(f"INSERT INTO pulse_usage.feature_usage_daily SELECT * FROM read_csv('{(C.DATA_DIR / 'usage' / 'feature_usage_daily.csv').as_posix()}', header=true)")
    counts = {t: con.execute(f"SELECT COUNT(*) FROM pulse.{t}").fetchone()[0] for t in tables}
    counts["pulse_usage.feature_usage_daily"] = con.execute("SELECT COUNT(*) FROM pulse_usage.feature_usage_daily").fetchone()[0]
    con.close()
    print(f"TODAY={C.TODAY}  SEED={C.SEED}  v4.0={C.V4_DATE}")
    for t, n in counts.items():
        print(f"  {t:28s} {n:>8,d}")


if __name__ == "__main__":
    main()
