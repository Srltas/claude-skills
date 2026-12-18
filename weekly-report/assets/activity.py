#!/usr/bin/env python3
"""What happened to CUBRID Jira issues in a report period, for weekly-report.

    activity.py [--since YYYY-MM-DD] KEY [KEY...]

For each key it prints the issue's state now, the field changes made in the period, how the
description changed over the period, the comments made in it, and the CUBRID pull requests whose
title carries the key. The period runs from --since 00:00 local time (default: seven days before
today) to now.

Jira: one REST GET with the changelog per issue, logged in with JIRA_USER / JIRA_PASSWORD from the
environment or, like jira-fetch's helper, from the downloader's .envrc. https is used directly:
http:// redirects there and double-encodes the query string. Pull requests: gh's GraphQL search,
leaving out the empty TC PRs a bot opens next to an engine PR. Python 3 standard library only.
"""
import argparse
import base64
import difflib
import json
import os
import re
import shlex
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

# Changes that say nothing about progress: the description (shown as one diff instead), comment
# edits (the comments are read in full), estimates, and workflow migrations.
SKIP = {"description", "Comment", "timeestimate", "timeoriginalestimate", "timespent", "WorklogId",
        "Workflow", "DevStatus"}
LABELS = {"Version": "Affects Version"}   # the changelog's name for Affects Version/s
DIFF_LINES = 40   # changed description lines shown per issue
CLIP = 200        # characters kept of one changed line
PR_QUERY = """query($q: String!) {
  viewer { login }
  search(query: $q, type: ISSUE, first: 50) {
    nodes { ... on PullRequest {
      number title state isDraft changedFiles createdAt mergedAt closedAt reviewDecision
      author { login __typename ... on User { name } }
      repository { nameWithOwner }
      commits(last: 1) { nodes { commit { statusCheckRollup { state } } } }
    } }
  }
}"""


def clip(text, limit=CLIP):
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit - 1] + "…"


def when(stamp):
    """A Jira (2026-12-17T10:40:23.000+0900) or GitHub (2026-12-18T08:05:35Z) time, in local time."""
    return datetime.strptime(re.sub(r"\.\d+", "", stamp).replace("Z", "+0000"),
                             "%Y-%m-%dT%H:%M:%S%z").astimezone()


def day(t):
    return t.strftime("%m/%d %H:%M")


def credentials():
    env = {n: os.environ.get(n, "") for n in ("JIRA_URL", "JIRA_USER", "JIRA_PASSWORD")}
    if not all(env.values()):
        tool = os.environ.get("JIRA_MD_TOOL_DIR") or Path.home() / ".cache/claude-skills/jira-to-md-downloader"
        envrc = Path(tool) / ".envrc"
        if envrc.is_file():
            for line in envrc.read_text().splitlines():
                m = re.match(r"\s*(?:export\s+)?(JIRA_URL|JIRA_USER|JIRA_PASSWORD)=(.*)", line)
                if m:
                    value = shlex.split(m.group(2), comments=True)
                    env[m.group(1)] = value[0] if value else ""
    if not (env["JIRA_USER"] and env["JIRA_PASSWORD"]):
        print("error: JIRA_USER / JIRA_PASSWORD not set (jira-fetch's Step 0 says where they go)", file=sys.stderr)
        sys.exit(2)
    base = (env["JIRA_URL"] or "https://jira.cubrid.org").rstrip("/")
    base = re.sub(r"^http://jira\.cubrid\.org", "https://jira.cubrid.org", base)
    token = base64.b64encode(f"{env['JIRA_USER']}:{env['JIRA_PASSWORD']}".encode()).decode()
    return base, "Basic " + token


def jira(base, auth, path):
    request = urllib.request.Request(base + path, headers={"Authorization": auth, "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.load(response)


def pull_requests(key):
    """(the gh user's login, the CUBRID pull requests whose title carries the key), or why they
    could not be read."""
    try:
        out = subprocess.run(["gh", "api", "graphql", "-f", f'q=org:CUBRID is:pr in:title "{key}"',
                              "-f", f"query={PR_QUERY}"], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as e:
        return f"gh failed: {e}"
    if out.returncode:
        return "gh failed: " + (out.stderr.strip().splitlines() or [f"exit {out.returncode}"])[-1]
    data = json.loads(out.stdout)["data"]
    title = re.compile(rf"\b{re.escape(key)}\b")
    return data["viewer"]["login"], [p for p in data["search"]["nodes"] if p and title.search(p["title"])]


def change(item, linked):
    field, old, new = item["field"], item.get("fromString") or "", item.get("toString") or ""
    if field == "duedate":
        old, new = old[:10], new[:10]
    if field == "Link":
        other = item.get("to") or item.get("from")
        about = f" ({clip(linked[other], 80)})" if other in linked else ""
        return f"Link + {new}{about}" if new else f"Link - {old}"
    if field == "Attachment":
        return f"Attachment + {clip(new, 80)}" if new else f"Attachment - {clip(old, 80)}"
    return f"{LABELS.get(field, field)} {clip(old, 80) or '(none)'} -> {clip(new, 80) or '(none)'}"


def pr_line(p, me):
    repo = p["repository"]["nameWithOwner"].split("/", 1)[1]
    if p["state"] == "MERGED":
        state = "merged " + day(when(p["mergedAt"]))
    elif p["state"] == "CLOSED":
        state = "closed unmerged " + day(when(p["closedAt"]))
    else:
        state = "draft" if p["isDraft"] else "open"
    author = p.get("author") or {}
    if author.get("login") == me:
        by = "you"
    elif author.get("__typename") == "Bot":
        by = "bot " + author["login"]
    else:
        by = (author.get("login") or "a deleted account") + (f" ({author['name']})" if author.get("name") else "")
    parts = [f"{repo}#{p['number']} {state}", f"by {by}", "opened " + day(when(p["createdAt"]))]
    if p["state"] == "OPEN":
        if p["reviewDecision"]:
            parts.append(p["reviewDecision"].lower().replace("_", " "))
        rollup = ((p["commits"]["nodes"] or [{}])[0].get("commit") or {}).get("statusCheckRollup")
        if rollup:
            parts.append("checks " + rollup["state"].lower())
    return ", ".join(parts) + ": " + p["title"]


def report(base, auth, key, since):
    try:
        issue = jira(base, auth, f"/rest/api/2/issue/{key}?expand=changelog")
    except urllib.error.HTTPError as e:
        why = {401: "the account cannot open it", 404: "no such issue"}.get(e.code, e.reason)
        print(f"== {key}: cannot read (HTTP {e.code}, {why})\n")
        return False
    except (urllib.error.URLError, OSError) as e:
        print(f"== {key}: cannot read ({e})\n")
        return False
    f = issue["fields"]
    print(f"== {key} · {f['summary']}")
    now = [f["issuetype"]["name"], f["status"]["name"] + (f" ({f['resolution']['name']})" if f.get("resolution") else ""),
           "assignee " + ((f.get("assignee") or {}).get("displayName") or "none")]
    if f.get("duedate"):
        now.append("due " + f["duedate"])
    if f.get("fixVersions"):
        now.append("fix " + ", ".join(v["name"] for v in f["fixVersions"]))
    print("now: " + ", ".join(now))

    linked = {i["key"]: i["fields"]["summary"] for link in f.get("issuelinks") or []
              for i in [link.get("inwardIssue") or link.get("outwardIssue")] if i}
    changes, edits = [], []
    if when(f["created"]) >= since:
        changes.append(f"{day(when(f['created']))} {(f.get('reporter') or {}).get('displayName', '?')}: created")
    for h in sorted(issue["changelog"]["histories"], key=lambda h: when(h["created"])):
        t, who = when(h["created"]), (h.get("author") or {}).get("displayName", "?")
        if t < since:
            continue
        items = []
        for item in h["items"]:
            if item["field"] == "description":
                edits.append((t, who, item.get("fromString") or ""))
            elif item["field"] not in SKIP:
                items.append(change(item, linked))
        if items:
            changes.append(f"{day(t)} {who}: " + "; ".join(items))
    print("changes in the period:" + ("" if changes else " none"))
    for c in changes:
        print("  " + c)

    if edits and when(f["created"]) >= since:
        print(f"description: edited {len(edits)} time(s) after it was filed in the period; no diff, "
              f"the whole issue is new")
    elif edits:
        diff = list(difflib.unified_diff(edits[0][2].splitlines(), (f.get("description") or "").splitlines(),
                                         lineterm="", n=0))[2:]
        lines = [line for line in diff if not line.startswith("@@")]
        t, who, _ = edits[-1]
        print(f"description: edited {len(edits)} time(s) in the period, last {day(t)} by {who}; "
              f"{len(lines)} line(s) changed from the period start (Jira markup):")
        for line in lines[:DIFF_LINES]:
            print("  " + clip(line))
        if len(lines) > DIFF_LINES:
            print(f"  ({len(lines) - DIFF_LINES} more)")

    comments = (f.get("comment") or {}).get("comments") or []
    recent = [c for c in comments if when(c["created"]) >= since]
    print(f"comments: {len(comments)} in total, {len(recent)} in the period"
          + (": " + ", ".join(f"{day(when(c['created']))} {(c.get('author') or {}).get('displayName', '?')}"
                              for c in recent) if recent else ""))

    found = pull_requests(key)
    if isinstance(found, str):
        print(f"pull requests: not checked ({found})\n")
        return True
    me, prs = found
    empty = sum(1 for p in prs if not p["changedFiles"])
    prs = sorted((p for p in prs if p["changedFiles"]), key=lambda p: p["createdAt"])
    active = [p for p in prs if max(when(p[k]) for k in ("createdAt", "mergedAt", "closedAt") if p[k]) >= since]
    waiting = [p for p in prs if p not in active and p["state"] == "OPEN"]
    finished = len(prs) - len(active) - len(waiting)
    print("pull requests (CUBRID, key in the title):" + ("" if active or waiting else " none in the period"))
    for label, group in (("active in the period", active), ("still open from before", waiting)):
        if group:
            print(f"  {label}:")
            for p in group:
                print("    " + pr_line(p, me))
    left_out = [f"{n} {what}" for n, what in ((empty, "with no changed files"), (finished, "finished before the period")) if n]
    if left_out:
        print("  not shown: " + ", ".join(left_out))
    print()
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--since", help="first day of the period, YYYY-MM-DD (default: seven days before today)")
    parser.add_argument("keys", nargs="+", metavar="KEY")
    args = parser.parse_args()
    first = date.fromisoformat(args.since) if args.since else date.today() - timedelta(days=7)
    since = datetime.combine(first, datetime.min.time()).astimezone()
    base, auth = credentials()
    try:
        me = jira(base, auth, "/rest/api/2/myself")["displayName"]
    except urllib.error.HTTPError as e:
        print(f"error: Jira refused the login (HTTP {e.code})", file=sys.stderr)
        sys.exit(2)
    print(f"you: {me}")
    print(f"period: {since:%Y-%m-%d %H:%M} to {datetime.now().astimezone():%Y-%m-%d %H:%M} (local time)\n")
    read = [report(base, auth, key.upper(), since) for key in args.keys]
    sys.exit(0 if all(read) else 1)


if __name__ == "__main__":
    main()
