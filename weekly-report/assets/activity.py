#!/usr/bin/env python3
"""What happened to CUBRID Jira issues in a report period, for weekly-report.

    activity.py [--since YYYY-MM-DD] [KEY...]

For each key it prints the issue's state now, the field changes made in the period, how the
description changed over the period, the comments made in it, and the CUBRID pull requests whose
title carries the key. An issue the user reported that someone else owns gets only its state: the
report gives it one line. The period runs from --since 00:00 local time (default: seven days before
today) to now.

With no key it first finds the user's work in the period: the Jira issues they changed or commented
on, their own issues that moved, the issues they reported that moved, and the issues named in the
titles of the pull requests they opened, pushed to, reviewed, or commented on anywhere on GitHub,
or in the names of branches they pushed with no pull request. It lists those issues (their own
first, the ones they only reported last) with what the user did, the pull requests and pushes with
no CUBRID Jira key, and the watched issues it left out, then reports on each issue as above.

Jira: one REST GET with the changelog per issue, logged in with JIRA_USER / JIRA_PASSWORD from the
environment or, like jira-fetch's helper, from the downloader's .envrc. https is used directly:
http:// redirects there and double-encodes the query string. Pull requests: gh's GraphQL search,
leaving out the empty TC PRs a bot opens next to an engine PR. Python 3 standard library only.
"""
import argparse
import base64
import collections
import difflib
import json
import os
import re
import shlex
import subprocess
import sys
import urllib.error
import urllib.parse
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
MINE_QUERY = """query($q: String!) {
  viewer { login }
  search(query: $q, type: ISSUE, first: 100) {
    issueCount
    nodes { ... on PullRequest {
      number title body state createdAt mergedAt closedAt headRefName
      author { login }
      repository { nameWithOwner }
      headRepository { nameWithOwner }
      mergeCommit { oid }
      commits(last: 50) { nodes { commit { committedDate authors(first: 5) { nodes { user { login } } } } } }
      reviews(last: 50) { nodes { author { login __typename } submittedAt state } }
      comments(last: 50) { nodes { author { login __typename } createdAt } }
    } }
  }
}"""
KEY = re.compile(r"\b([A-Z][A-Z0-9]+)-(\d+)\b")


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


def gh(*args):
    """(gh's output, None), or (None, why it failed)."""
    try:
        out = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, f"gh failed: {e}"
    if out.returncode:
        return None, "gh failed: " + (out.stderr.strip().splitlines() or [f"exit {out.returncode}"])[-1]
    return out.stdout, None


def graphql(query, q):
    """gh's answer to a GraphQL search for q, or why it failed."""
    out, error = gh("api", "graphql", "-f", f"q={q}", "-f", f"query={query}")
    return error or json.loads(out)["data"]


def pull_requests(key):
    """(the gh user's login, the CUBRID pull requests whose title carries the key), or why they
    could not be read."""
    data = graphql(PR_QUERY, f'org:CUBRID is:pr in:title "{key}"')
    if isinstance(data, str):
        return data
    title = re.compile(rf"\b{re.escape(key)}\b")
    return data["viewer"]["login"], [p for p in data["search"]["nodes"] if p and title.search(p["title"])]


def my_pull_requests(since):
    """(the gh user's login, [(PR, what happened on it in the period)], every PR searched) for the
    PRs on GitHub they touched, and their own PRs that others reviewed or commented on, or why gh
    failed. Search dates are UTC days, so the search starts a day early and the times decide."""
    first = (since - timedelta(days=1)).strftime("%Y-%m-%d")
    found, me = {}, None
    for q in (f"is:pr involves:@me updated:>={first}", f"is:pr reviewed-by:@me updated:>={first}"):
        data = graphql(MINE_QUERY, q)
        if isinstance(data, str):
            return data
        me = data["viewer"]["login"]
        if data["search"]["issueCount"] > len(data["search"]["nodes"]):
            print(f"pull requests: only {len(data['search']['nodes'])} of the {data['search']['issueCount']} "
                  f"found by '{q}' were read")
        for p in data["search"]["nodes"]:
            if p:
                found[p["repository"]["nameWithOwner"], p["number"]] = p

    def by(node, mine):
        author = node.get("author") or {}
        return author.get("login") == me if mine else author.get("login") != me and author.get("__typename") != "Bot"

    def tally(what, times):
        """'comment x2 12/14 to 12/17', or None for no times."""
        if not times:
            return None
        first, last = min(times).strftime("%m/%d"), max(times).strftime("%m/%d")
        return f"{what}{f' x{len(times)}' if len(times) > 1 else ''} " + (first if first == last else f"{first} to {last}")

    mine = []
    for p in found.values():
        did, own = [], (p.get("author") or {}).get("login") == me
        if own:
            for stamp, what in ((p["createdAt"], "opened"), (p["mergedAt"], "merged"),
                                (None if p["mergedAt"] else p["closedAt"], "closed")):
                if stamp and when(stamp) >= since:
                    did.append(f"{what} {day(when(stamp))}")
        reviews = [r for r in p["reviews"]["nodes"] if r["submittedAt"] and when(r["submittedAt"]) >= since]
        comments = [c for c in p["comments"]["nodes"] if when(c["createdAt"]) >= since]
        my_reviews = [r for r in reviews if by(r, True)]
        reviewed = tally("review-thread reply" if own else "review", [when(r["submittedAt"]) for r in my_reviews])
        if reviewed and not own:
            state = my_reviews[-1]["state"].lower().replace("_", " ")
            reviewed += f" ({'last ' if len(my_reviews) > 1 else ''}{state})"
        tallies = [
            tally("commit", [when(c["commit"]["committedDate"]) for c in p["commits"]["nodes"]
                             if when(c["commit"]["committedDate"]) >= since
                             and me in [(a.get("user") or {}).get("login") for a in c["commit"]["authors"]["nodes"]]]),
            reviewed,
            tally("comment", [when(c["createdAt"]) for c in comments if by(c, True)])]
        if own:
            tallies += [tally("review by others", [when(r["submittedAt"]) for r in reviews if by(r, False)]),
                        tally("comment by others", [when(c["createdAt"]) for c in comments if by(c, False)])]
        did += [t for t in tallies if t]
        if did:
            mine.append((p, did))
    return me, mine, list(found.values())


def my_pushes(login, since, prs):
    """{(repo, branch): [push times]} for the user's pushes in the period that no pull request
    explains (a push to a PR's branch, or a PR's merge), from GitHub's event feed, or why it could
    not be read."""
    out, error = gh("api", "--paginate", f"/users/{login}/events?per_page=100", "--jq",
                    '.[] | select(.type == "PushEvent") | [.created_at, .repo.name, .payload.ref, .payload.head] | @tsv')
    if error:
        return error
    branches = {((p.get("headRepository") or {}).get("nameWithOwner"), p["headRefName"]) for p in prs}
    merges = {p["mergeCommit"]["oid"] for p in prs if p.get("mergeCommit")}
    pushes = collections.defaultdict(list)
    for line in out.splitlines():
        stamp, repo, ref, head = line.split("\t")
        branch = re.sub(r"^refs/heads/", "", ref)
        if when(stamp) >= since and head not in merges and (repo, branch) not in branches:
            pushes[repo, branch].append(when(stamp))
    return pushes


def name_of(user):
    return (user or {}).get("name")


def display(user):
    return (user or {}).get("displayName") or "nobody"


def by_key(key):
    project, number = key.rsplit("-", 1)
    return project, int(number)


def discover(base, auth, since, me):
    """Print the user's work in the period and return the keys to report, their own issues first."""
    projects = {p["key"] for p in jira(base, auth, "/rest/api/2/project")}
    jql = (f'updated >= "{since:%Y-%m-%d %H:%M}" AND '
           "(assignee = currentUser() OR reporter = currentUser() OR watcher = currentUser())")
    query = urllib.parse.urlencode({"jql": jql, "fields": "assignee,reporter,created,comment",
                                    "expand": "changelog", "maxResults": 200})
    issues, left_out = {}, []
    result = jira(base, auth, "/rest/api/2/search?" + query)
    if result["total"] > len(result["issues"]):
        print(f"jira: only {len(result['issues'])} of the {result['total']} issues found were read")
    for issue in result["issues"]:
        f = issue["fields"]
        did, others = collections.Counter(), set()
        if name_of(f.get("reporter")) == me and when(f["created"]) >= since:
            did["created"] += 1
        for h in issue["changelog"]["histories"]:
            if when(h["created"]) >= since:
                if name_of(h.get("author")) == me:
                    did.update(item["field"] for item in h["items"])
                else:
                    others.add(display(h.get("author")))
        for c in (f.get("comment") or {}).get("comments") or []:
            if when(c["created"]) >= since:
                if name_of(c.get("author")) == me:
                    did["comment"] += 1
                else:
                    others.add(display(c.get("author")))
        yours = name_of(f.get("assignee")) == me
        reported = name_of(f.get("reporter")) == me and not yours
        if did or yours or reported:
            issues[issue["key"]] = {"yours": yours, "reported": reported, "owner": display(f.get("assignee")),
                                    "did": did, "others": others, "github": []}
        else:
            left_out.append(issue["key"])

    def add(key, what):
        if key not in issues:
            try:
                f = jira(base, auth, f"/rest/api/2/issue/{key}?fields=assignee,reporter")["fields"]
            except (urllib.error.URLError, OSError):
                f = {}
            yours = name_of(f.get("assignee")) == me
            issues[key] = {"yours": yours, "reported": name_of(f.get("reporter")) == me and not yours,
                           "owner": display(f.get("assignee")), "did": collections.Counter(), "others": set(),
                           "github": []}
        issues[key]["github"].append(what)

    def keys_in(text):
        return {m.group() for m in KEY.finditer(text) if m.group(1) in projects}

    found = my_pull_requests(since)
    if isinstance(found, str):
        print(f"pull requests: not checked ({found})")
        found = (None, [], [])
    login, mine, searched = found
    outside, no_pr = [], []
    for p, did in sorted(mine, key=lambda pair: pair[0]["createdAt"]):
        where = f"{p['repository']['nameWithOwner']}#{p['number']} {p['state'].lower()}"
        keys = keys_in(p["title"])
        for key in keys:
            add(key, f"PR {where} ({', '.join(did)})")
        if not keys:
            author = (p.get("author") or {}).get("login")
            outside.append(f"{where}, by {'you' if author == login else author}: {p['title']}; "
                           f"in the period: {', '.join(did)}")
            about = re.sub(r"<!--.*?-->", "", p.get("body") or "", flags=re.S).strip().split("\n\n")[0]
            if about:
                outside.append("  about: " + clip(about, 400))
    pushes = my_pushes(login, since, searched) if login else {}
    if isinstance(pushes, str):
        print(f"pushes: not checked ({pushes})")
        pushes = {}
    for (repo, branch), times in sorted(pushes.items()):
        what = (f"{repo} {branch}, pushed {len(times)} time{'s' if len(times) > 1 else ''}"
                f" {day(min(times))}" + (f" to {day(max(times))}" if len(times) > 1 else ""))
        keys = keys_in(branch.upper())
        for key in keys:
            add(key, "branch " + what + ", no PR")
        if not keys:
            no_pr.append(what)

    order = sorted(issues, key=lambda k: (0 if issues[k]["yours"] else 2 if issues[k]["reported"] else 1, by_key(k)))
    print(f"found {len(order)} issue(s): yours, then others' with your part, then the ones you reported "
          f"that others own (line only):")
    for key in order:
        i = issues[key]
        if i["reported"]:
            print(f"  {key}: reported by you, assignee {i['owner']} · line only")
            continue
        parts = ["yours" if i["yours"] else f"assignee {i['owner']}"]
        if i["did"]:
            parts.append("you: " + ", ".join(f"{field} x{n}" if n > 1 else field for field, n in i["did"].items()))
        if i["github"]:
            parts.append("GitHub: " + "; ".join(i["github"]))
        if not i["did"] and not i["github"]:
            parts.append("only others: " + (", ".join(sorted(i["others"])) or "no change or comment"))
        print(f"  {key}: " + " · ".join(parts))
    if outside:
        print("pull requests outside CUBRID Jira (line only):")
        for line in outside:
            print("  " + line)
    if no_pr:
        print("pushes with no PR and no CUBRID key (GitHub's event feed, can lag a few hours):")
        for line in no_pr:
            print("  " + line)
    left_out = [key for key in left_out if key not in issues]
    if left_out:
        print("left out, only watched with nothing of yours in the period: " + ", ".join(left_out))
    print()
    return order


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


def report(base, auth, key, since, me):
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
    if name_of(f.get("reporter")) == me and name_of(f.get("assignee")) != me:
        print("line only: you reported it and someone else owns it\n")
        return True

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
    for label, group in (("opened, merged, or closed in the period", active), ("opened before, still open", waiting)):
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
    parser.add_argument("keys", nargs="*", metavar="KEY",
                        help="the issues to report (default: find the ones you worked on in the period)")
    args = parser.parse_args()
    first = date.fromisoformat(args.since) if args.since else date.today() - timedelta(days=7)
    since = datetime.combine(first, datetime.min.time()).astimezone()
    base, auth = credentials()
    try:
        me = jira(base, auth, "/rest/api/2/myself")
    except urllib.error.HTTPError as e:
        print(f"error: Jira refused the login (HTTP {e.code})", file=sys.stderr)
        sys.exit(2)
    print(f"you: {me['displayName']}")
    print(f"period: {since:%Y-%m-%d %H:%M} to {datetime.now().astimezone():%Y-%m-%d %H:%M} (local time)\n")
    try:
        keys = [key.upper() for key in args.keys] or discover(base, auth, since, me["name"])
    except urllib.error.URLError as e:
        print(f"error: Jira search failed ({e})", file=sys.stderr)
        sys.exit(2)
    read = [report(base, auth, key, since, me["name"]) for key in keys]
    sys.exit(0 if all(read) else 1)


if __name__ == "__main__":
    main()
