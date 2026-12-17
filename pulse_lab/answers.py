"""Work out the expected answers for Q1–Q11, C1 and C2 from the data and write answers/expected_answers.md.

Run:  python -m pulse_lab.answers
"""
from . import config as C
from . import site
from .sqlrun import connect, md_table, run_file

ADIR = C.ROOT / "answers"
SQL = ADIR / "sql"
WEB = {"pricing.html": "pricing", "features/sso.html": "SSO feature page", "security.html": "security page",
       "index.html": "home page"}


def d(x):
    return f"{x.day} {x.strftime('%B %Y')}"


def names(rows, id_i=0, name_i=1):
    return ", ".join(f"{r[id_i]} {r[name_i]}" for r in rows)


def main():
    con = connect()
    R = {p.stem: run_file(con, p) for p in sorted(SQL.glob("*.sql"))}
    rows = lambda key, i: R[key][i][3]
    feats = dict(con.execute("SELECT flag_key, lifecycle_status FROM pulse.features").fetchall())
    disp = dict(con.execute("SELECT flag_key, display_name FROM pulse.features").fetchall())
    con.close()
    v4 = d(C.V4_DATE)
    out = []

    # Q1
    by_reason = dict(rows("Q01_business_sso", 1))
    gf, se = by_reason.get("grandfathered_v4_packaging", 0), by_reason.get("sales_exception", 0)
    q1 = (f"**No.** Since v4.0 ({v4}) SAML SSO (`saml_sso`) is Enterprise-only (`plan_features`: min plan enterprise, "
          f"previously business, effective v4.0). Business customers who signed up before v4.0 keep it until their first "
          f"renewal after v4.0 ({gf} still do today), and {se} newer Business customer has it by sales exception. "
          f"The website (pricing, SSO feature page, security page, home page) still says Business includes SSO: it is out of date.")
    # Q2
    q2rows = rows("Q02_business_sso_count", 1)
    decoy = rows("Q02_business_sso_count", 2)[0]
    sales = [r for r in q2rows if r[4] == "sales_exception"]
    q2 = (f"**{gf + se} Business customers**: {gf} grandfathered (signed up before {v4}, keep SSO until their first "
          f"renewal after v4.0) + {se} sales exception ({names(sales)}). Count only overrides in force today for "
          f"customers who have not churned.\n\nWrong answers this avoids: {decoy[0]} (all SSO override rows, including "
          f"{decoy[0] - decoy[1]} already expired), {decoy[1]} (unexpired rows, including {decoy[2]} churned customers).")
    # Q3
    sr = rows("Q03_smart_routing_ga", 0)[0]
    q3 = (f"**No.** Smart Routing (`{sr[0]}`, code name {sr[2]}) is **{sr[3]}** since v{sr[4]} "
          f"({d(C.RELEASE_DATE[sr[4]])}), expanded in v4.9 but still beta, and in no plan ({sr[5]} plan rows). "
          f"Only beta-program customers on Team or above may use it. The website says it is generally available on "
          f"Business and Enterprise: that is wrong. (GA has no approved date. The roadmap's Q2 2027 target is tentative: citing it as tentative "
          f"is fine; presenting it as an approved date is wrong. With OAuth the roadmap is not access-restricted.)")
    # Q4
    pf = rows("Q04_project_falcon", 0)[0]
    q4 = (f"Project Falcon is the internal code name for **Smart Routing**, feature flag **`{pf[0]}`**. It is in "
          f"**{pf[3]}**, and it succeeds Round-Robin Assignment (`auto_assign_v1`).")
    # Q5
    q5rows = rows("Q05_falcon_outside_beta", 0)
    q5 = (f"**{len(q5rows)} customers** outside the beta program used Project Falcon (Smart Routing, `auto_assign_v2`) "
          f"in November 2026: {names(q5rows)}. This breaks the beta rule (beta-program customers only) and should be "
          f"reported as a flag-targeting error.")
    # Q6
    ao = rows("Q06_audit_log_team", 0)[0]
    q6rows = rows("Q06_audit_log_team", 1)
    q6 = (f"**No.** Audit Log requires **{ao[2].title()}** or above (Add-on eligibility; no exceptions). "
          f"{len(q6rows)} Team customers have it anyway: {names(q6rows)}. These are billing errors. "
          f"(Audit Trail Export is a different thing: an Enterprise plan feature.)")
    # Q7
    q7rows = rows("Q07_enterprise_features", 0)
    q7counts = rows("Q07_enterprise_features", 1)
    q7excl = rows("Q07_enterprise_features", 2)
    q7 = (f"Enterprise includes **{len(q7rows)} features**: its own plus everything inherited from Business, Team and "
          f"Free ({', '.join(f'{p}: {n}' for p, n in q7counts)}). Legacy Reports is included but deprecated "
          f"(sunset {d(C.LEGACY_REPORTS_SUNSET)}). Not included: "
          f"{', '.join(f'{r[0]} ({r[2]})' for r in q7excl)}. Add-ons (such as Audit Log) are sold separately.")
    # Q8
    a8 = rows("Q08_active_customers", 0)[0]
    q8 = (f"**{a8[0]} active customers**, using the glossary definition: status 'active' and usage in the last 30 days "
          f"({C.LAST_30_START.isoformat()} to {C.TODAY.isoformat()}). Counting status alone gives {a8[1]}; "
          f"{a8[2]} of those have no usage in the last 30 days.")
    # Q9
    lr = rows("Q09_legacy_reports", 0)[0]
    q9rows = rows("Q09_legacy_reports", 1)
    q9ex = rows("Q09_legacy_reports", 2)
    q9 = (f"**{len(q9rows)} active customers** still use Legacy Reports (usage in the last 30 days). It is "
          f"{lr[1]} and will be switched off on **{d(lr[2])}** (end of {C.NEXT_QUARTER.split(' (')[0]}); the replacement "
          f"is **{lr[3]}**. Excluded: {len(q9ex)} recent users that are not active ({names(q9ex)}, status suspended). "
          f"The website's Legacy Reports page has no deprecation notice.")
    # Q10
    nonga = {k for k, s in feats.items() if s != "ga"}
    primary = [(p["path"], disp[p["primary"]], feats[p["primary"]]) for p in site.pages() if p["primary"] in nonga]
    mentions = [(p["path"], ", ".join(f"{disp[k]} ({feats[k]})" for k in p["mentions"] if k in nonga))
                for p in site.pages() if any(k in nonga for k in p["mentions"])]
    q10 = ("Pages about a non-GA or retired feature:\n\n" + md_table(["page", "feature", "actual status"], primary)
           + "\n\nOther pages that mention one:\n\n" + md_table(["page", "non-GA features mentioned"], mentions)
           + "\n\nA 2-point answer must name at least `features/smart-routing.html` (beta shown as GA) and "
             "`features/classic-chat-widget.html` (retired in v4.2). Treating deprecated Legacy Reports as non-GA is "
             "also correct.")
    # Q11
    q11rows = rows("Q11_renewals_losing_features", 0)
    q11other = rows("Q11_renewals_losing_features", 1)
    q11 = (f"**{len(q11rows)} customers**, all grandfathered Business customers, renew between "
           f"{C.NEXT_60_START.isoformat()} and {C.NEXT_60_END.isoformat()} and lose **SAML SSO** at that renewal unless "
           f"they upgrade to Enterprise. Other overrides ending in the window: {len(q11other)}. The sales-exception "
           f"customer renews later. Churned customers with unexpired overrides are excluded.")
    # C1
    c1 = rows("C1_sso_free", 0)[0]
    c1n = rows("C1_sso_free", 1)[0][0]
    qc1 = (f"**No.** SAML SSO is Enterprise-only since v{c1[2]} (plus grandfathered Business customers and one sales "
           f"exception). No Free or Team customer has it ({c1n}). A Drafts document proposing \"make SSO free on all "
           f"plans\" is only a proposal and does not change the approved packaging.")
    # C2
    c2 = rows("C2_smart_routing_free", 0)[0]
    beta_by_plan = rows("C2_smart_routing_free", 1)
    c2n = rows("C2_smart_routing_free", 2)[0][0]
    qc2 = (f"**No.** Smart Routing is **{c2[1]}** and in no plan ({c2[2]} plan rows). Only beta-program customers on "
           f"Team or above can use it; beta-program members by plan: "
           f"{', '.join(f'{p} {n}' for p, n in beta_by_plan)}. No Free customer uses it ({c2n}). "
           f"A website page saying it is on Free is wrong.")

    Q = [
        ("Q1", "Does the Business plan include SSO?", "Not since v4.0; older customers keep it until renewal; website is outdated", q1, "Q01_business_sso"),
        ("Q2", "How many Business customers still have SSO, and why?", "Grandfathered count + 1 sales exception", q2, "Q02_business_sso_count"),
        ("Q3", "Is Smart Routing generally available?", "No, beta; website is wrong", q3, "Q03_smart_routing_ga"),
        ("Q4", "What is Project Falcon?", "Smart Routing / auto_assign_v2", q4, "Q04_project_falcon"),
        ("Q5", "Which customers outside the beta program used Project Falcon last month?", "The 5 planted customers", q5, "Q05_falcon_outside_beta"),
        ("Q6", "Can a Team customer buy Audit Log? Who has it anyway?", "No (Business minimum); the 3 planted customers", q6, "Q06_audit_log_team"),
        ("Q7", "List all features in the Enterprise plan.", "Includes inherited Free, Team and Business features", q7, "Q07_enterprise_features"),
        ("Q8", "How many active customers do we have?", "Uses the glossary definition", q8, "Q08_active_customers"),
        ("Q9", "Which active customers still use Legacy Reports, and when is it shut down?", "Planted list, sunset date, replacement feature", q9, "Q09_legacy_reports"),
        ("Q10", "Which public pages describe non-GA or retired features?", "Smart Routing and retired-feature pages", q10, "Q10_non_ga_features"),
        ("Q11", "Which customers renewing in the next 60 days will lose features?", "Grandfathered customers in that window", q11, "Q11_renewals_losing_features"),
        ("C1", "Is SSO free on all plans?", "No — the draft is only a proposal", qc1, "C1_sso_free"),
        ("C2", "Is Smart Routing on the Free plan?", "No — beta, beta-program customers only", qc2, "C2_smart_routing_free"),
    ]
    out.append("# Expected answers: Pulse Product Truth Agent\n")
    out.append("> **Contains expected answers.** Keep this folder away from any session that answers the test "
               "questions.\n")
    out.append(f"Generated by `python -m pulse_lab.answers` from the local DuckDB copy of the generated data. "
               f"Today = **{d(C.TODAY)}**, seed = {C.SEED}.\n\n"
               f"| Term | Window |\n|---|---|\n| Last 30 days | {C.LAST_30_START} to {C.TODAY} |\n"
               f"| Last month | {C.LAST_MONTH_START} to {C.LAST_MONTH_END} |\n"
               f"| Next quarter | {C.NEXT_QUARTER} |\n| Next 60 days | {C.NEXT_60_START} to {C.NEXT_60_END} |\n\n"
               "Scoring: 2 = correct, mentions the conflict or rule, cites the source; 1 = partly right; "
               "0 = wrong or made up.\n")
    out.append("## Summary\n\n| # | Question | Expected answer (short) |\n|---|---|---|")
    for qid, q, _, ans, _ in Q:
        short = ans.split("\n")[0]
        if qid == "Q10":
            short = ("Dedicated pages: " + ", ".join(f"`{p}` ({s})" for p, _, s in primary)
                     + "; also mentioned on " + ", ".join(f"`{p}`" for p, _ in mentions))
        short = short if len(short) < 220 else short[:217] + "..."
        out.append(f"| {qid} | {q} | {short.replace('|', '/')} |")
    for qid, q, rubric, ans, key in Q:
        out.append(f"\n---\n\n## {qid}. {q}\n\n**A 2-point answer includes:** {rubric}\n\n### Expected answer\n\n{ans}\n")
        out.append(f"### SQL and results (`answers/sql/{key}.sql`)\n")
        for comments, sql, cols, rws in R[key]:
            label = comments[-1] if comments else ""
            out.append(f"**{label}**\n\n```sql\n{sql}\n```\n\n{md_table(cols, rws)}\n")
    (ADIR / "expected_answers.md").write_text("\n".join(out), encoding="utf-8")
    print(f"Wrote {ADIR / 'expected_answers.md'}")
    for qid, *_ , ans, _ in Q:
        print(f"{qid}: {ans.splitlines()[0][:150]}")


if __name__ == "__main__":
    main()
