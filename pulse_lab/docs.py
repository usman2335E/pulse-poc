"""Build the Google Drive documents (.docx) from drive/templates/*.md, with facts taken from config and the data.

Run:  python -m pulse_lab.docs
Output:  drive/out/Pulse Product (lab)/...   (upload this folder's contents to Drive)
         drive/out/markdown/...              (the same text as Markdown, for review only; do not upload)
"""
import re
import shutil

from docx import Document
from docx.shared import Pt

from . import config as C
from .sqlrun import connect

TEMPLATES = C.ROOT / "drive" / "templates"
OUT = C.ROOT / "drive" / "out"
FOLDER = OUT / "Pulse Product (lab)"
MD_OUT = OUT / "markdown"
DISCLAIMER = ("Pulse is a fictional company. This document is test data for an AWS Context lab "
              "and does not describe a real product, customer or person.")


def d(x):
    return f"{x.day} {x.strftime('%B %Y')}"


def values():
    con = connect()
    lr = dict(con.execute("""
        SELECT c.status, COUNT(DISTINCT u.customer_id)
        FROM pulse_usage.feature_usage_daily u JOIN pulse.customers c USING (customer_id)
        WHERE u.flag_key = 'legacy_reports' AND u.usage_date BETWEEN ? AND ?
        GROUP BY c.status""", [C.LAST_30_START, C.TODAY]).fetchall())
    gf_total = con.execute("SELECT COUNT(*) FROM pulse.entitlement_overrides "
                           "WHERE reason = 'grandfathered_v4_packaging'").fetchone()[0]
    con.close()
    rows = ["| Add-on | Key | Minimum plan | Price per month (USD) |", "|---|---|---|---|"]
    rows += [f"| {n} | {k} | {mp.title()} | {p} |" for _, k, n, mp, p in C.ADD_ONS]
    R = C.RELEASE_DATE
    return dict(
        today=d(C.TODAY), v4_date=d(R["4.0"]), v42_date=d(R["4.2"]), v45_date=d(R["4.5"]), v46_date=d(R["4.6"]),
        v49_date=d(R["4.9"]), v413_date=d(R["4.13"]), v318_date=d(R["3.18"]),
        sunset=d(C.LEGACY_REPORTS_SUNSET), next_quarter=C.NEXT_QUARTER,
        lr_recent=sum(lr.values()), lr_recent_active=lr.get("active", 0), lr_recent_suspended=lr.get("suspended", 0),
        gf_total=gf_total, addon_table="\n".join(rows),
    )


def add_runs(par, text):
    for part in re.split(r"(\*\*[^*]+\*\*)", text):
        if part.startswith("**") and part.endswith("**"):
            par.add_run(part[2:-2]).bold = True
        elif part:
            par.add_run(part)


def md_to_docx(md: str, path):
    doc = Document()
    doc.styles["Normal"].font.name = "Calibri"
    doc.styles["Normal"].font.size = Pt(11)
    lines = md.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i].rstrip()
        if not line:
            i += 1
            continue
        if line.startswith("|"):
            block = []
            while i < len(lines) and lines[i].startswith("|"):
                if not re.match(r"^\|[\s\-|:]+\|$", lines[i]):
                    block.append([c.strip() for c in lines[i].strip("|").split("|")])
                i += 1
            t = doc.add_table(rows=len(block), cols=len(block[0]))
            t.style = "Table Grid"
            for r, row in enumerate(block):
                for c, cell in enumerate(row):
                    p = t.cell(r, c).paragraphs[0]
                    add_runs(p, f"**{cell}**" if r == 0 and cell else cell)
            doc.add_paragraph()
            continue
        m = re.match(r"^(#{1,3}) (.*)", line)
        if m:
            level = len(m.group(1))
            doc.add_heading(m.group(2), level=0 if level == 1 else level - 1)
        elif line.startswith("- "):
            add_runs(doc.add_paragraph(style="List Bullet"), line[2:])
        elif re.match(r"^\d+\. ", line):
            add_runs(doc.add_paragraph(style="List Number"), line.split(". ", 1)[1])
        else:
            add_runs(doc.add_paragraph(), line)
        i += 1
    p = doc.add_paragraph()
    r = p.add_run(DISCLAIMER)
    r.italic = True
    r.font.size = Pt(9)
    doc.core_properties.author = "Pulse (fictional) - AWS Context lab"
    doc.core_properties.title = path.stem
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(path)


def main():
    v = values()
    if OUT.exists():
        shutil.rmtree(OUT)
    n = 0
    for src in sorted(TEMPLATES.rglob("*.md")):
        rel = src.relative_to(TEMPLATES)
        text = src.read_text(encoding="utf-8").format_map(v)
        if "{" in text or "}" in text:
            raise SystemExit(f"Unfilled placeholder in {rel}")
        md_path = MD_OUT / rel
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(text + f"\n\n_{DISCLAIMER}_\n", encoding="utf-8")
        md_to_docx(text, (FOLDER / rel).with_suffix(".docx"))
        n += 1
    (FOLDER / "Drafts").mkdir(parents=True, exist_ok=True)
    print(f"Wrote {n} documents to {FOLDER} (plus an empty Drafts folder)")
    print(f"Legacy Reports recent users: {v['lr_recent']} | grandfathered at v4.0: {v['gf_total']}")


if __name__ == "__main__":
    main()
