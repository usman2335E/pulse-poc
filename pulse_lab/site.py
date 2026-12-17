"""Build the static Pulse website (deliberately out of date in places) into website/out/.

Run:  python -m pulse_lab.site [--base-url https://dxxxx.cloudfront.net]

Deliberate errors (see contradiction_matrix.md):
  * SAML SSO shown on Business (moved to Enterprise in v4.0)
  * Smart Routing shown as generally available (it is beta)
  * Legacy Reports page has no deprecation notice (sunset 2027-03-31)
  * Classic Chat Widget page still online (retired in v4.2)
  * Changelog stops at v4.1 and its v4.0 entry omits the packaging change
"""
import argparse
import html
from datetime import date

from . import config as C

OUT = C.ROOT / "website" / "out"
DEFAULT_BASE = "https://pulse-lab.invalid"
RD = C.RELEASE_DATE
PRICE = {p[1]: p[4] for p in C.PLANS}
STALE = date(2026, 5, 12)         # "last updated" shown on stale pages (before v4.0)

FOOTER = ("Pulse is a fictional company. This website was created for an AWS Context test "
          "(lab environment) and does not describe a real product or business. All names and data are made up.")


def d(x: date) -> str:
    return f"{x.day} {x.strftime('%B %Y')}"


# Each page: path, title, primary feature (flag key it is about, if any), other flag keys it mentions,
# last-modified date for the sitemap, body HTML.
def pages():
    p = []
    p.append(dict(path="index.html", title="Pulse: the helpdesk your team will actually like", primary=None,
                  mentions=["auto_assign_v2", "saml_sso", "live_chat"], lastmod=STALE, body=f"""
<section class="hero"><h1>Customer support without the chaos</h1>
<p>Pulse brings email, chat and your help center into one shared inbox. Start free, upgrade when you grow.</p>
<p><a class="btn" href="pricing.html">See plans and pricing</a></p></section>
<section class="grid">
<div><h3>Smart Routing is here</h3><p>Smart Routing is now generally available. Every ticket goes to the right agent automatically. <a href="features/smart-routing.html">Learn more</a></p></div>
<div><h3>Enterprise-grade security on Business</h3><p>SAML single sign-on comes with every Business plan. <a href="features/sso.html">Learn more</a></p></div>
<div><h3>Live Chat</h3><p>Talk to customers on your website in real time, on every plan. <a href="features/live-chat.html">Learn more</a></p></div>
</section>"""))

    p.append(dict(path="pricing.html", title="Plans and pricing", primary=None,
                  mentions=["saml_sso", "auto_assign_v2", "legacy_reports", "analytics_dashboards"], lastmod=STALE, body=f"""
<h1>Plans and pricing</h1>
<p class="muted">Prices per agent per month, billed annually. Last updated {d(STALE)}.</p>
<p>Each plan includes everything in the plan before it.</p>
<table><tr><th>Free</th><th>Team</th><th>Business</th><th>Enterprise</th></tr>
<tr><td>${PRICE['free']}</td><td>${PRICE['team']}</td><td>${PRICE['business']}</td><td>${PRICE['enterprise']}</td></tr>
<tr><td><ul><li>Ticketing and shared inbox</li><li>Email channel</li><li>Live Chat</li><li>Help Center (Basic)</li><li>Canned responses and tags</li><li>CSAT surveys</li><li>Mobile app</li></ul></td>
<td><ul><li>Automations and SLA policies</li><li>Round-Robin Assignment</li><li>Custom fields</li><li>Business hours</li><li>Legacy Reports</li><li>Analytics Dashboards</li><li>Integrations Marketplace</li><li>Ticket merging</li></ul></td>
<td><ul><li><strong>SAML Single Sign-On</strong></li><li><strong>Smart Routing</strong></li><li>Skills-Based Routing</li><li>Custom roles</li><li>Multilingual Help Center</li><li>Approval workflows</li><li>Sandbox environment</li><li>Scheduled reports</li><li>Higher API limits</li></ul></td>
<td><ul><li>SCIM user provisioning</li><li>IP allowlisting</li><li>Multi-brand workspaces</li><li>Custom data retention</li><li>HIPAA controls</li><li>99.95% uptime SLA</li></ul></td></tr></table>
<p>Need more? See <a href="add-ons.html">add-ons</a>.</p>"""))

    p.append(dict(path="add-ons.html", title="Add-ons", primary=None, mentions=[], lastmod=RD["4.6"], body="""
<h1>Add-ons</h1><p>Extend any eligible plan with paid add-ons.</p>
<table><tr><th>Add-on</th><th>Available on</th><th>Price per month</th></tr>""" + "".join(
        f"<tr><td>{n}</td><td>{mp.title()} and above</td><td>${pr}</td></tr>" for _, _, n, mp, pr in C.ADD_ONS) + """
</table><p>Audit Log records every admin and agent action for compliance reviews. It requires the Business plan or above.</p>"""))

    p.append(dict(path="features/index.html", title="All features", primary=None,
                  mentions=["auto_assign_v2", "legacy_reports", "classic_chat_widget", "saml_sso"], lastmod=STALE, body="""
<h1>All features</h1><ul class="cols">
<li><a href="smart-routing.html">Smart Routing</a></li>
<li><a href="sso.html">SAML Single Sign-On</a></li>
<li><a href="live-chat.html">Live Chat</a></li>
<li><a href="classic-chat-widget.html">Classic Chat Widget</a></li>
<li><a href="legacy-reports.html">Legacy Reports</a></li>
<li><a href="analytics-dashboards.html">Analytics Dashboards</a></li>
</ul><p>See <a href="../pricing.html">pricing</a> for what each plan includes.</p>"""))

    p.append(dict(path="features/smart-routing.html", title="Smart Routing", primary="auto_assign_v2", mentions=[],
                  lastmod=STALE, body="""
<h1>Smart Routing</h1><p class="badge">Generally available</p>
<p>Smart Routing is now generally available on the Business and Enterprise plans. It assigns every new ticket to the
best available agent based on skills, current workload and past conversations with the customer.</p>
<ul><li>No more manual triage</li><li>Balances load across the team</li><li>Works with Skills-Based Routing</li></ul>
<p><a class="btn" href="../pricing.html">Get Smart Routing with Business</a></p>"""))

    p.append(dict(path="features/sso.html", title="SAML Single Sign-On", primary="saml_sso", mentions=[], lastmod=STALE, body="""
<h1>SAML Single Sign-On</h1><p class="badge">Business and Enterprise</p>
<p>Let your agents sign in with Okta, Microsoft Entra ID, Google Workspace or any SAML 2.0 identity provider.
SAML SSO is included in the Business and Enterprise plans.</p>
<p>Pair it with SCIM provisioning on Enterprise to create and remove agents automatically.</p>"""))

    p.append(dict(path="features/legacy-reports.html", title="Legacy Reports", primary="legacy_reports", mentions=[],
                  lastmod=date(2026, 2, 3), body="""
<h1>Legacy Reports</h1><p class="badge">Team and above</p>
<p>Legacy Reports gives you ready-made reports on ticket volume, first response time and agent performance.
Export any report to CSV or schedule it by email.</p>"""))

    p.append(dict(path="features/analytics-dashboards.html", title="Analytics Dashboards", primary="analytics_dashboards",
                  mentions=[], lastmod=RD["4.5"], body="""
<h1>Analytics Dashboards</h1><p class="badge">Team and above</p>
<p>Build your own dashboards with drag-and-drop charts, filters and drill-downs. Share them with your team or
schedule them by email on Business and above.</p>"""))

    p.append(dict(path="features/live-chat.html", title="Live Chat", primary="live_chat", mentions=[], lastmod=RD["4.2"], body="""
<h1>Live Chat</h1><p class="badge">All plans</p>
<p>Add a chat window to your website and answer customers in real time from the same inbox as email.</p>"""))

    p.append(dict(path="features/classic-chat-widget.html", title="Classic Chat Widget", primary="classic_chat_widget",
                  mentions=[], lastmod=date(2025, 11, 18), body="""
<h1>Classic Chat Widget</h1><p class="badge">All plans</p>
<p>Embed the Classic Chat Widget on any page with one line of JavaScript. Customise colours, greeting and
office hours from the admin console.</p>"""))

    p.append(dict(path="security.html", title="Security", primary=None, mentions=["saml_sso"], lastmod=STALE, body="""
<h1>Security at Pulse</h1>
<ul><li>SAML Single Sign-On on Business and Enterprise</li><li>SCIM user provisioning on Enterprise</li>
<li>IP allowlisting on Enterprise</li><li>Audit Log add-on for Business and above</li>
<li>Encryption in transit and at rest</li></ul>"""))

    changelog = [
        ("4.1", "Custom data retention for Enterprise."),
        ("4.0", "A refreshed admin console and faster search."),
        ("3.19", "SCIM user provisioning for Enterprise."),
        ("3.18", "Introducing Smart Routing."),
        ("3.17", "Scheduled reports for Business."),
        ("3.16", "Live Chat arrives on every plan."),
        ("3.15", "Approval workflows for Business."),
        ("3.14", "Analytics Dashboards for Team and above."),
    ]
    p.append(dict(path="changelog.html", title="Changelog", primary=None,
                  mentions=["auto_assign_v2", "live_chat", "analytics_dashboards"], lastmod=RD["4.1"], body="""
<h1>Changelog</h1><p>We ship every two weeks.</p>""" + "".join(
        f"<h3>v{v} <span class='muted'>{d(RD[v])}</span></h3><p>{t}</p>" for v, t in changelog)))

    p.append(dict(path="about.html", title="About Pulse", primary=None, mentions=[], lastmod=RD["4.6"], body="""
<h1>About Pulse</h1>
<p>Pulse is a fictional helpdesk company invented for a test of AWS Context. It has no employees, customers or
products. The plans, features and prices on this site exist only as test data.</p>"""))
    return p


CSS = """body{font-family:system-ui,Segoe UI,Arial,sans-serif;margin:0;color:#1d2330;line-height:1.5}
header,footer{background:#0f2747;color:#fff;padding:12px 24px}header a{color:#fff;margin-right:16px;text-decoration:none}
main{max-width:960px;margin:24px auto;padding:0 24px}.btn{background:#ff6a3d;color:#fff;padding:8px 14px;border-radius:6px;text-decoration:none}
.badge{display:inline-block;background:#e6f0ff;color:#0f2747;padding:2px 8px;border-radius:10px;font-size:.85em}
.muted{color:#667}.grid{display:grid;grid-template-columns:repeat(3,1fr);gap:16px}table{border-collapse:collapse;width:100%}
td,th{border:1px solid #ccd;padding:8px;vertical-align:top}.cols{columns:2}
footer{font-size:.9em;margin-top:48px}footer strong{color:#ffd166}"""


def render(page, base):
    depth = page["path"].count("/")
    up = "../" * depth
    canonical = f"{base}/{page['path']}"
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(page['title'])} | Pulse</title>
<meta name="description" content="Pulse (fictional helpdesk, AWS test site): {html.escape(page['title'])}">
<link rel="canonical" href="{canonical}"><link rel="stylesheet" href="{up}style.css"></head>
<body><header><a href="{up}index.html"><strong>Pulse</strong></a><a href="{up}features/index.html">Features</a>
<a href="{up}pricing.html">Pricing</a><a href="{up}add-ons.html">Add-ons</a><a href="{up}changelog.html">Changelog</a>
<a href="{up}security.html">Security</a><a href="{up}about.html">About</a></header>
<main>{page['body']}</main>
<footer><p><strong>Fictional company.</strong> {FOOTER}</p><p>&copy; 2026 Pulse (fictional). Test site, not a real product.</p></footer>
</body></html>
"""


def build(base=DEFAULT_BASE):
    base = base.rstrip("/")
    if OUT.exists():
        for f in sorted(OUT.rglob("*"), reverse=True):
            f.unlink() if f.is_file() else f.rmdir()
    OUT.mkdir(parents=True, exist_ok=True)
    ps = pages()
    for pg in ps:
        f = OUT / pg["path"]
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(render(pg, base), encoding="utf-8")
    (OUT / "style.css").write_text(CSS, encoding="utf-8")
    (OUT / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {base}/sitemap.xml\n", encoding="utf-8")
    urls = "".join(f"  <url><loc>{base}/{pg['path']}</loc><lastmod>{pg['lastmod'].isoformat()}</lastmod></url>\n"
                   for pg in ps)
    (OUT / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n'
                                     '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                                     f"{urls}</urlset>\n", encoding="utf-8")
    print(f"Wrote {len(ps)} pages, style.css, robots.txt and sitemap.xml to {OUT} (base URL {base})")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default=DEFAULT_BASE)
    build(ap.parse_args().base_url)
