"""Write the answering kit to ..\\pulse-answering (outside this repo, so nothing there can see the expected answers).

    .\\.venv\\Scripts\\python.exe scripts\\make_answer_kit.py --agent-context-id ac-XXXX [--out ..\\pulse-answering]

Re-running it refreshes the kit files and keeps results/. The kit holds only question texts, resource IDs and
instructions: no expected answers, no SQL, no credentials.
"""
import argparse
import json
import re
from pathlib import Path

from lab_aws import ROOT, load_state
from setup_aws import READER_CREDS_NAME

TODAY_TEXT = "Today is 15 December 2026."

ASK_AGENTIC = r'''r"""Ask the Pulse questions through AWS Context agentic retrieval, one fresh call per question.

    ..\pulse-poc\.venv\Scripts\python.exe ask_agentic.py --round 1              # all questions
    ..\pulse-poc\.venv\Scripts\python.exe ask_agentic.py --round 1 --only Q05   # one question

Saves results/round-N/agentic/<Q>.json (full response) and <Q>.md, and results/round-N/agentic/summary.csv.
"""
import argparse
import base64
import csv
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

HERE = Path(__file__).resolve().parent


def plain(o):
    if isinstance(o, dict):
        return {k: plain(v) for k, v in o.items() if k != "ResponseMetadata"}
    if isinstance(o, list):
        return [plain(v) for v in o]
    if isinstance(o, (bytes, bytearray)):
        return {"base64": base64.b64encode(o).decode()}
    if hasattr(o, "isoformat"):
        return o.isoformat()
    return o


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--round", required=True, type=int)
    ap.add_argument("--only", default="", help="comma-separated IDs, e.g. Q01,Q05")
    ap.add_argument("--max-iterations", type=int, default=None, help="2-50; service default 30")
    args = ap.parse_args()
    cfg = json.loads((HERE / "config.json").read_text(encoding="utf-8"))
    if not cfg.get("agent_context_id"):
        raise SystemExit("config.json has no agent_context_id: re-run make_answer_kit.py with --agent-context-id.")
    questions = json.loads((HERE / "questions.json").read_text(encoding="utf-8"))
    only = {q.strip().upper() for q in args.only.split(",") if q.strip()}
    if only:
        questions = [q for q in questions if q["id"] in only]
    session = boto3.Session(profile_name=cfg["profile"], region_name=cfg["region"])
    print("Asking as", session.client("sts").get_caller_identity()["Arn"].split("/")[-2])
    ctx = session.client("context", config=Config(read_timeout=330, connect_timeout=20,
                                                  retries={"max_attempts": 4, "mode": "standard"}))
    out = HERE / "results" / f"round-{args.round}" / "agentic"
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    for q in questions:
        content = f"{cfg['today_text']} {q['text']}"
        req = {"agentContextId": cfg["agent_context_id"], "messages": [{"role": "USER", "content": content}],
               "analysisConfiguration": {"emitTrace": "ENABLED"}}
        if args.max_iterations:
            req["retrievalConfiguration"] = {"maxIterations": args.max_iterations}
        print(f"\n{q['id']}: {q['text']}")
        started = datetime.now(timezone.utc)
        t0 = time.time()
        try:
            resp, err = ctx.agentic_retrieve(**req), ""
        except ClientError as e:
            resp, err = {}, f"{e.response['Error'].get('Code')}: {e.response['Error'].get('Message')}"
        secs = round(time.time() - t0, 1)
        data = plain(resp)
        raw = json.dumps(data, ensure_ascii=False, indent=2)
        (out / f"{q['id']}.json").write_text(json.dumps({"question": q, "sent": content, "started_utc": started.isoformat(),
                                                         "seconds": secs, "error": err, "response": data},
                                                        ensure_ascii=False, indent=2), encoding="utf-8")
        rc = data.get("retrievedContext", [])
        kinds = {k: sum(1 for x in rc if x.get("entityType") == k) for k in ("NODE", "EDGE", "DOCUMENT")}
        answer = data.get("answer", "")
        if data.get("authorizationRequired"):
            err = err or f"authorization required: {data['authorizationRequired']}"
        md = [f"# {q['id']}: {q['text']}", "", f"Sent: {content}", f"Time: {secs} s. Retrieved: {len(rc)} "
              f"({kinds['NODE']} nodes, {kinds['EDGE']} edges, {kinds['DOCUMENT']} documents). "
              f"Citations: {len(data.get('citations', []))}. Response size: {len(raw)} chars.", ""]
        md += [f"**Error:** {err}", ""] if err else []
        md += ["## Answer", "", answer or "(none)", "", "## Retrieved context", ""]
        for x in rc:
            ident = x.get("nodeId") or x.get("documentId") or json.dumps(x.get("edgeId"))
            md.append(f"- {x.get('entityType')} `{ident}`: {(x.get('summary') or '')[:300]}")
        (out / f"{q['id']}.md").write_text("\n".join(md) + "\n", encoding="utf-8")
        rows.append({"id": q["id"], "seconds": secs, "answer_chars": len(answer), "retrieved": len(rc),
                     "nodes": kinds["NODE"], "edges": kinds["EDGE"], "documents": kinds["DOCUMENT"],
                     "citations": len(data.get("citations", [])), "response_chars": len(raw), "error": err})
        print(f"  {secs} s, {len(rc)} retrieved, {len(answer)} chars{'  ERROR ' + err if err else ''}")
    summary = out / "summary.csv"
    old = []
    if summary.exists():
        with summary.open(encoding="utf-8") as f:
            old = [r for r in csv.DictReader(f) if r["id"] not in {r2["id"] for r2 in rows}]
    with summary.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else ["id"])
        w.writeheader()
        for r in sorted(old + rows, key=lambda r: r["id"]):
            w.writerow(r)
    print(f"\nSaved to {out}")


if __name__ == "__main__":
    main()
'''

CLAUDE_MD = """# Pulse questions: Claude + AWS Context (no agentic retrieval)

You answer business questions about Pulse, a fictional SaaS company used for an AWS test. {today}

## Where the context comes from
- Find context ONLY through the AWS Context MCP tools for agent context `{acid}` (region {region}):
  `context___SearchAgentContext`, `context___TraverseAgentContext`, `context___RetrieveKnowledgeBase`, and
  `context___ExecuteSql` for the tables it supports.
- Never use `context___AgenticRetrieve` or `context___AgenticRetrieveStream`, and never change the graph
  (no change sets, curation proposals or traces).
- Run SQL only with `context___ExecuteSql`. Don't use the AWS CLI or any other way to reach AWS.
- Don't read, list or search files outside this folder, and don't use web search.

## How to answer
- Answer only the question you're given. Put the answer first, then the tables, documents and pages you used, any
  SQL you ran, and any assumption. If sources disagree, say which you trusted and why. If it's still ambiguous after
  searching, say so instead of guessing.
- End with: number of AWS Context tool calls (by tool), number of SQL queries, and anything you couldn't find.
- Save the same text to `results/round-<N>/mcp/<ID>.md` (round number and ID are in the prompt).
"""

SETTINGS = {
    "env": {"AWS_PROFILE": "{profile}", "AWS_REGION": "{region}"},
    "permissions": {
        "deny": [f"mcp__{server}__context___{tool}"
                 for server in ("aws-context", "plugin_aws-context_aws-context")
                 for tool in ("AgenticRetrieve", "AgenticRetrieveStream", "CreateChangeSet", "UpdateChangeSet",
                              "AcceptCurationProposal", "RejectCurationProposal", "PutTrace")]
                + ["Read(//c/Users/Emumba/Desktop/Work/aws-context-poc/pulse-poc/**)", "Read(../pulse-poc/**)",
                   "Bash(*pulse-poc*)", "Bash(aws:*)", "Bash(*aws *)", "WebSearch", "WebFetch"],
        "allow": [],
    },
}

README = """# Pulse answering kit (round folder)

Made by `pulse-poc/scripts/make_answer_kit.py`. No expected answers live here; score afterwards against
`pulse-poc/answers/expected_answers.md`. Agent Context: `{acid}`. Every question is sent with "{today}" in front.

## Mode 1: AWS Context agentic retrieval (CLI/SDK)

```powershell
cd {kit}
$env:PYTHONUTF8 = "1"
..\\pulse-poc\\.venv\\Scripts\\python.exe ask_agentic.py --round 1
```

One fresh `AgenticRetrieve` call per question, as `{profile}`. Saves the full response, a readable `.md`
and `summary.csv` (time, retrieved nodes, edges, documents, citations, response size) in `results/round-1/agentic/`.

## Mode 2: Claude + AWS Context MCP, without agentic retrieval

1. Sign the AWS Context MCP server in once (`/mcp` in Claude Code), as `{profile}`.
2. For **each question**, start a **new** Claude Code session in this folder:

   ```powershell
   cd {kit}; $env:AWS_PROFILE = "{profile}"; claude
   ```

3. Check `/mcp` shows the AWS Context tools, and that the deny rules in `.claude/settings.json` use the same server
   name as `/mcp` shows (the rules cover `aws-context` and `plugin_aws-context_aws-context`).
4. Paste: `Round 1, question Q01: <question text from questions.md>`. `CLAUDE.md` tells it the rules.
5. When it's done, note the time taken and the tool calls in `results/score_sheet.csv`.

## Scoring

`results/score_sheet.csv`: one row per round, mode and question. Score 2 = correct and explained (cites the source
that settles it, handles the trap); 1 = partly right or right for the wrong reason; 0 = wrong or no answer.
"""


def questions_from_answers():
    text = (ROOT / "answers" / "expected_answers.md").read_text(encoding="utf-8")
    qs = []
    for m in re.finditer(r"^## Q(\d+)\. (.+)$", text, re.M):
        qs.append({"id": f"Q{int(m.group(1)):02d}", "text": m.group(2).strip()})
    if len(qs) != 11:
        raise SystemExit(f"Expected 11 questions in answers/expected_answers.md, found {len(qs)}")
    return qs


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--agent-context-id", default="")
    ap.add_argument("--out", default=str(ROOT.parent / "pulse-answering"))
    ap.add_argument("--profile", default="kestrel-tester")
    args = ap.parse_args()
    state = load_state()
    kit = Path(args.out).resolve()
    if ROOT.resolve() in kit.parents or kit == ROOT.resolve():
        raise SystemExit("The kit must be outside the pulse-poc repo.")
    v = dict(acid=args.agent_context_id or state.get("agent_context_id") or "AGENT-CONTEXT-ID", region="us-east-1",
             profile=args.profile, today=TODAY_TEXT, kit=str(kit))
    (kit / ".claude").mkdir(parents=True, exist_ok=True)
    (kit / "results").mkdir(exist_ok=True)
    qs = questions_from_answers()
    (kit / "questions.json").write_text(json.dumps(qs, indent=2), encoding="utf-8")
    (kit / "questions.md").write_text("# Pulse questions (Modules 3-5)\n\n" + TODAY_TEXT + "\n\n" +
                                      "\n".join(f"- **{q['id']}** {q['text']}" for q in qs) + "\n", encoding="utf-8")
    (kit / "config.json").write_text(json.dumps({
        "agent_context_id": v["acid"] if v["acid"] != "AGENT-CONTEXT-ID" else "", "region": v["region"],
        "profile": v["profile"], "today_text": TODAY_TEXT}, indent=2), encoding="utf-8")
    (kit / "ask_agentic.py").write_text(ASK_AGENTIC, encoding="utf-8")
    (kit / "CLAUDE.md").write_text(CLAUDE_MD.format(**v), encoding="utf-8")
    settings = json.loads(json.dumps(SETTINGS).replace("{profile}", v["profile"]).replace("{region}", v["region"]))
    (kit / ".claude" / "settings.json").write_text(json.dumps(settings, indent=2), encoding="utf-8")
    (kit / "README.md").write_text(README.format(**v), encoding="utf-8")
    sheet = kit / "results" / "score_sheet.csv"
    if not sheet.exists():
        lines = ["round,mode,question,score_0_1_2,seconds,context_tool_calls,sql_queries,notes"]
        lines += [f"1,{mode},{q['id']},,,,," for mode in ("agentic", "mcp") for q in qs]
        sheet.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote the answering kit to {kit}")
    if v["acid"] == "AGENT-CONTEXT-ID":
        print("No Agent Context ID yet: re-run with --agent-context-id once it is Active.")


if __name__ == "__main__":
    main()
