#!/usr/bin/env python3
"""Check a CUBRID/cubrid engine PR against what the force-merge bot checks, before asking it.

  merge_context.py PR      PR = number or https://github.com/CUBRID/cubrid/pull/<n> URL

The bot answers a "@mhoh3963 강제 머지" comment on an engine PR (its replies end in "(자동 확인)").
It merges the TC PRs, then the engine PR, once the engine PR targets develop, has no conflict, is
approved after its last code change (a develop merge is not one), has no review thread left
unanswered, its TC PRs that carry changes are approved, and every CI failure is shown to be
unrelated. This prints those facts and the blockers among them, grouped in the order they are
fixed (STAGES), the TC PRs and submodule moves the comment names, the failed checks, and earlier
requests with the bot's replies. Read-only: it never comments, approves, or merges. Classifying
the CI failures is ci-check's ci_check.py.
"""
import json
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone

BOT = "mhoh3963"
TC_REPOS = {"pub": "cubrid-testcases", "priv": "cubrid-testcases-private-ex"}
SUBMODULE_REPOS = {"cubrid-jdbc": "CUBRID/cubrid-jdbc", "cubrid-cci": "CUBRID/cubrid-cci",
                   "cubridmanager": "CUBRID/cubrid-manager-server"}
CI_CONFIG = re.compile(r"^(\.github/|\.circleci/|Jenkinsfile)")
STATIC_CHECKS = {"license", "pr-style", "code-style", "cppcheck", "memory-monitor-check"}
REQUEST = re.compile(r"강제\s*(머지|merge)|force\s*merge", re.I)
KST = timezone(timedelta(hours=9))
OK_STATES = {"SUCCESS", "SKIPPED", "NEUTRAL"}
PENDING_STATES = {"QUEUED", "IN_PROGRESS", "PENDING", "WAITING", "REQUESTED", "EXPECTED"}
# Blockers in the order they are fixed: a push resets the approval and the CI results, and a new
# CI run can turn up a failure that needs a push, so approvals come last.
STAGES = {1: "① PR 상태", 2: "② push가 필요한 것", 3: "③ CI 근거가 모자란 것", 4: "④ push 없이 해결되는 것"}

PR_FIELDS = """
  number url state isDraft baseRefName headRefName headRefOid mergeable reviewDecision
  isCrossRepository headRepositoryOwner { login }
  author { login __typename }
  commits(last: 100) { totalCount nodes { commit {
    oid committedDate messageHeadline parents(first: 3) { nodes { oid } } } } }
  latestOpinionatedReviews(first: 50) { nodes { author { login } state submittedAt body commit { oid } } }
"""

QUERY = """
query($n: Int!, $tc: String!) {
  engine: repository(owner: "CUBRID", name: "cubrid") {
    pullRequest(number: $n) {
      %(pr)s
      title body mergeStateStatus
      reviewThreads(first: 100) { totalCount nodes { isResolved path line originalLine
        first: comments(first: 1) { nodes { author { login } body } }
        last: comments(last: 1) { nodes { author { login } } } } }
      comments(last: 100) { nodes { author { login } createdAt lastEditedAt body } }
      files(first: 100) { totalCount nodes { path } }
      head: commits(last: 1) { nodes { commit { statusCheckRollup { contexts(first: 100) { nodes {
        __typename
        ... on CheckRun { name status conclusion detailsUrl startedAt }
        ... on StatusContext { context state targetUrl createdAt } } } } } } }
    }
  }
  pub: repository(owner: "CUBRID", name: "cubrid-testcases") { ...TcPulls }
  priv: repository(owner: "CUBRID", name: "cubrid-testcases-private-ex") { ...TcPulls }
}
fragment TcPulls on Repository {
  pullRequests(headRefName: $tc, first: 5, orderBy: {field: CREATED_AT, direction: DESC}) {
    nodes { %(pr)s changedFiles files(first: 10) { nodes { path } } } }
}
""" % {"pr": PR_FIELDS}

SEARCH = """
query($q: String!) {
  search(query: $q, type: ISSUE, first: 10) { nodes { ... on PullRequest {
    number url title state headRefName repository { name } } } }
}
"""


def die(msg):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(2)


def gh(*args):
    p = subprocess.run(["gh", *args], capture_output=True, text=True)
    return p.returncode, p.stdout, p.stderr


def graphql(query, required=True, **variables):
    """The data of a GraphQL query. A repo the user cannot read comes back as null with an
    error, and gh then exits non-zero, so partial data is kept rather than thrown away."""
    args = ["api", "graphql", "-f", f"query={query}"]
    for k, v in variables.items():
        args += ["-F" if isinstance(v, int) else "-f", f"{k}={v}"]
    code, out, err = gh(*args)
    try:
        data = json.loads(out) if out else {}
    except json.JSONDecodeError:
        data = {}
    if not data.get("data") and required:
        die(f"GitHub GraphQL failed: {(err or out).strip()[:300]}")
    return data.get("data") or {}


def parse_pr(arg):
    m = re.search(r"github\.com/([^/]+)/([^/]+)/pulls?/(\d+)", arg)
    if m:
        if (m.group(1).lower(), m.group(2).lower()) != ("cubrid", "cubrid"):
            die(f"{m.group(1)}/{m.group(2)} is not CUBRID/cubrid: the force-merge bot handles engine PRs only")
        return int(m.group(3))
    if re.fullmatch(r"#?\d+", arg):
        return int(arg.lstrip("#"))
    die(f"not a PR number or CUBRID/cubrid PR URL: {arg}")


def kst(iso):
    if not iso:
        return "?"
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(KST).strftime("%m-%d %H:%M")


def login(node):
    return ((node or {}).get("author") or {}).get("login") or "ghost"


def approval_state(pr):
    """The last code change of a PR and the latest approval of each reviewer with whether it
    covers that change. A merge commit that brings the base in (a parent outside the PR's own
    commits) is not a code change. An approval on a commit no longer in the PR (rebased or
    force-pushed away) covers nothing."""
    commits = [n["commit"] for n in pr["commits"]["nodes"]]
    own = {c["oid"] for c in commits}
    index = {c["oid"]: i for i, c in enumerate(commits)}
    last = None
    for i, c in enumerate(commits):
        parents = [p["oid"] for p in c["parents"]["nodes"]]
        if not (len(parents) > 1 and any(p not in own for p in parents)):
            last = i
    approvals = []
    for r in pr["latestOpinionatedReviews"]["nodes"]:
        if r["state"] == "APPROVED":
            oid = (r.get("commit") or {}).get("oid") or ""
            fresh = oid in index and (last is None or index[oid] >= last)
            approvals.append((login(r), r["submittedAt"], oid, fresh, r.get("body") or ""))
    changes = [login(r) for r in pr["latestOpinionatedReviews"]["nodes"] if r["state"] == "CHANGES_REQUESTED"]
    return (commits[last] if last is not None else None), approvals, changes, commits


def check_states(pr):
    """Latest state of each check and status on the PR head: {name: (state, url)}."""
    heads = pr["head"]["nodes"]
    rollup = (heads[0]["commit"].get("statusCheckRollup") or {}) if heads else {}
    latest = {}
    for c in (rollup.get("contexts") or {}).get("nodes") or []:
        if c["__typename"] == "CheckRun":
            name, when, url = c["name"], c.get("startedAt") or "", c.get("detailsUrl") or ""
            state = c["conclusion"] or c["status"]
        else:
            name, when, url, state = c["context"], c.get("createdAt") or "", c.get("targetUrl") or "", c["state"]
        if name not in latest or when > latest[name][0]:
            latest[name] = (when, state, url)
    return {k: (v[1], v[2]) for k, v in latest.items()}


def submodule_moves(n):
    """{submodule: (old sha, new sha)} from the PR's file patches."""
    code, out, _ = gh("api", "--paginate", f"repos/CUBRID/cubrid/pulls/{n}/files?per_page=100",
                      "--jq", '.[] | select(.filename | IN("cubrid-jdbc", "cubrid-cci", "cubridmanager"))'
                              ' | [.filename, (.patch // "")] | @json')
    moves = {}
    for ln in out.splitlines() if code == 0 else []:
        path, patch = json.loads(ln)
        old = re.search(r"^-Subproject commit ([0-9a-f]{40})", patch, re.M)
        new = re.search(r"^\+Subproject commit ([0-9a-f]{40})", patch, re.M)
        moves[path] = (old.group(1) if old else "", new.group(1) if new else "")
    return moves


def main():
    if len(sys.argv) != 2:
        die("usage: merge_context.py <PR number or URL>")
    n = parse_pr(sys.argv[1])
    data = graphql(QUERY, n=n, tc=f"tc/pr-{n}")
    pr = (data.get("engine") or {}).get("pullRequest")
    if not pr:
        die(f"CUBRID/cubrid#{n} not found")
    code, me, _ = gh("api", "user", "--jq", ".login")
    me = me.strip() if code == 0 else ""
    author = login(pr)
    author_is_bot = (pr.get("author") or {}).get("__typename") == "Bot"
    key = re.match(r"^\[([A-Z][A-Z0-9]*-\d+)\]", pr["title"])
    key = key.group(1) if key else ""
    blockers, notes = [], []

    print(f"# PR #{n}  {key}  (CUBRID/cubrid)")
    print(f"title: {pr['title']}")
    print(f"url: {pr['url']}")
    print(f"author: {author}{' (bot)' if author_is_bot else ''}   requester (you): {me or '?'}")
    print(f"state: {pr['state']}   draft: {'yes' if pr['isDraft'] else 'no'}   base: {pr['baseRefName']}"
          f"   head: {pr['headRefName']} @ {pr['headRefOid'][:10]}")
    print(f"mergeable: {pr['mergeable']} ({pr['mergeStateStatus']})   reviewDecision: {pr['reviewDecision'] or '-'}")

    if pr["state"] != "OPEN":
        blockers.append((1, f"PR이 열려 있지 않다({pr['state']}): 요청할 대상이 아니다."))
    if pr["isDraft"]:
        blockers.append((1, "엔진 PR이 Draft다: Ready for review로 바꿀 것."))
    if pr["baseRefName"] != "develop":
        blockers.append((1, f"base가 develop이 아니다({pr['baseRefName']}): 자동 강제 머지 대상이 아니므로 담당자에게 Teams로 물을 것."))
    if pr["mergeable"] == "CONFLICTING":
        blockers.append((2, "develop과 충돌한다: develop을 병합(또는 rebase)해 충돌을 푼 뒤 요청할 것."))
    elif pr["mergeable"] == "UNKNOWN" and pr["state"] == "OPEN":
        notes.append("GitHub가 충돌 여부를 아직 계산 중이다(UNKNOWN): 잠시 뒤 다시 확인할 것.")

    # Approvals
    last, approvals, changes, commits = approval_state(pr)
    print("\n## approvals")
    if last:
        print(f"  last code change: {last['oid'][:10]} {kst(last['committedDate'])} KST  {last['messageHeadline'][:90]}")
    merges_after = [c for c in commits[commits.index(last) + 1:]] if last else []
    if merges_after:
        print(f"  after it, {len(merges_after)} develop merge commit(s) only (not a code change)")
    if pr["commits"]["totalCount"] > 100:
        notes.append(f"커밋이 {pr['commits']['totalCount']}개라 최근 100개만 봤다: 승인 판정이 틀릴 수 있다.")
    for who, when, oid, fresh, body in approvals:
        print(f"  {who}: APPROVED {kst(when)} KST on {oid[:10] or '?'}: "
              + ("covers the last code change" if fresh else "older than the last code change (or on a commit no longer in the PR)"))
        # The bot reads these: a condition here (merge order, a PR to land first) holds the request.
        for ln in [ln for ln in body.splitlines() if ln.strip()][:4]:
            print(f"    | {ln[:200]}")
    if not approvals:
        print("  (no approval)")
    if not any(a[3] for a in approvals):
        blockers.append((4, "마지막 코드 변경 뒤의 승인이 없다: 리뷰어에게 다시 승인을 받을 것(develop 병합은 코드 변경으로 보지 않는다)."))
    for who in changes:
        blockers.append((4, f"{who}의 Changes requested가 남아 있다: 해결하고 다시 리뷰를 받을 것."))

    # Review threads
    threads = pr["reviewThreads"]["nodes"]
    open_threads = [t for t in threads if not t["isResolved"]]
    print(f"\n## review threads: {len(threads)} total, {len(open_threads)} unresolved")
    answered_by = {author, me} - {""}
    for t in open_threads:
        first = (t["first"]["nodes"] or [{}])[0]
        last_by = login((t["last"]["nodes"] or [{}])[0])
        where = f"{t['path']}:{t['line'] or t['originalLine'] or '?'}"
        text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", first.get("body") or ""))[:110]
        ok = last_by in answered_by
        print(f"  {'answered' if ok else 'UNANSWERED'}  {where}  opened by {login(first)}, last comment by {last_by}")
        print(f"    {text}")
        if not ok:
            blockers.append((4, f"답하지 않은 미해결 리뷰 스레드 {where}(마지막 댓글 {last_by}): 답글을 달거나 resolve할 것."
                                 " 봇이 다시 답글을 달면 또 막히므로 resolve가 확실하다."))
    if pr["reviewThreads"]["totalCount"] > 100:
        notes.append("리뷰 스레드가 100개를 넘어 일부만 봤다.")

    # TC PRs
    print(f"\n## TC PRs (branch tc/pr-{n})")
    for alias, repo in TC_REPOS.items():
        node = data.get(alias)
        if node is None:
            notes.append(f"CUBRID/{repo}를 읽지 못했다(권한): TC PR을 직접 확인할 것.")
            print(f"  CUBRID/{repo}: unreadable")
            continue
        tcs = node["pullRequests"]["nodes"]
        if not tcs:
            print(f"  CUBRID/{repo}: no TC PR from tc/pr-{n}")
        for t in tcs:
            state = t["state"] + (", draft" if t["isDraft"] else "")
            name = f"CUBRID/{repo}#{t['number']}"
            if t["changedFiles"] == 0:
                print(f"  {name} ({state}): no change, closed by the bot when the engine PR merges  {t['url']}")
                continue
            _, tc_approvals, tc_changes, _ = approval_state(t)
            fresh = [a[0] for a in tc_approvals if a[3]]
            fork = (t.get("headRepositoryOwner") or {}).get("login", "") if t.get("isCrossRepository") else ""
            print(f"  {name} ({state}, base {t['baseRefName']}, mergeable {t['mergeable']}"
                  + (f", from fork {fork}" if fork else "") + f"): {t['changedFiles']} file(s) changed,"
                  f" approved after its last change by: {', '.join(fresh) or 'nobody'}  {t['url']}")
            for f in t["files"]["nodes"]:
                print(f"    {f['path']}")
            if t["state"] == "OPEN":
                if fork:
                    blockers.append((2, f"TC PR {name}이 fork({fork})에서 왔다: 봇은 fork TC PR을 머지하지 않고, gha-ci도"
                                         f" CUBRID/{repo}의 tc/pr-{n} 브랜치만 읽는다. 변경을 그 브랜치로 옮길 것."))
                if not fresh:
                    blockers.append((4, f"TC PR {name}에 변경이 있는데 마지막 변경 뒤의 승인이 없다: 승인을 받을 것."))
                for who in tc_changes:
                    blockers.append((4, f"TC PR {name}에 {who}의 Changes requested가 남아 있다."))
                if t["mergeable"] == "CONFLICTING":
                    blockers.append((2, f"TC PR {name}이 base와 충돌한다: TC 브랜치를 고칠 것."))
                if t["isDraft"]:
                    notes.append(f"TC PR {name}이 draft다: TC 변경을 마쳤으면 Ready for review로 바꿀 것.")
    comments = pr["comments"]["nodes"]
    gate = [c for c in comments if "TC Merge Gate" in (c.get("body") or "")]
    if gate:
        lines = (gate[-1]["body"] or "").splitlines()
        title = re.sub(r"^[#\s]*\W*\s*TC Merge Gate\s*\W*\s*", "", lines[0]).strip()
        print(f"  TC Merge Gate comment ({kst(gate[-1]['createdAt'])} KST): {title}")
        for ln in lines[1:]:
            if ln.startswith("- "):
                print("    " + re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", ln.replace("\u2014", ":"))[:200])
    if key:
        found = graphql(SEARCH, required=False,
                        q=f'repo:CUBRID/cubrid-testcases repo:CUBRID/cubrid-testcases-private-ex is:pr is:open "{key}"')
        other = [p for p in (found.get("search") or {}).get("nodes") or [] if p and p.get("headRefName") != f"tc/pr-{n}"]
        for p in other:
            print(f"  candidate on another branch (mentions {key}): CUBRID/{p['repository']['name']}#{p['number']}"
                  f" from {p['headRefName']}: {p['title'][:80]}  {p['url']}")

    # Changed files
    files = [f["path"] for f in pr["files"]["nodes"]]
    print(f"\n## changed files: {pr['files']['totalCount']}")
    for f in files[:30]:
        print(f"  {f}")
    if len(files) > 30:
        print(f"  ... and {len(files) - 30} more")
    ci_cfg = [f for f in files if CI_CONFIG.match(f)]
    if ci_cfg:
        notes.append(f"CI 설정 파일을 바꾼다({', '.join(ci_cfg[:3])}): 봇은 이런 PR을 평일 07~15시(KST)에만 머지한다.")
    if files and all(f in SUBMODULE_REPOS for f in files):
        notes.append("서브모듈 포인터만 바꾸는 PR이다: 봇이 자동 리뷰 없이 머지한다.")
    if any(f in SUBMODULE_REPOS for f in files):
        print("  submodule moves:")
        for path, (old, new) in submodule_moves(n).items():
            print(f"    {path}: {old[:7]} -> {new[:7]}  https://github.com/{SUBMODULE_REPOS[path]}/compare/{old}...{new}")

    # Checks
    checks = check_states(pr)
    failed = {k: v for k, v in checks.items() if v[0] not in OK_STATES and v[0] not in PENDING_STATES}
    pending = {k: v for k, v in checks.items() if v[0] in PENDING_STATES}
    print(f"\n## checks on head {pr['headRefOid'][:10]}: {len(checks)} total, {len(failed)} failed, {len(pending)} pending")
    for name, (state, url) in sorted(failed.items()):
        kind = ("test: classify with ci_check.py" if name.startswith(("gha-ci: test_", "ci/circleci"))
                else "build failed" if name.startswith("gha-ci: build")
                else "static check" if name in STATIC_CHECKS
                else "TC gate" if name == "Check TC PRs" else "other")
        print(f"  {state}  {name}  [{kind}]  {url}")
        if kind == "build failed":
            blockers.append((2, f"{name}가 실패했다: 빌드가 안 되면 테스트도 없으니 원인부터 고칠 것."))
        elif kind == "static check":
            blockers.append((2, f"정적 검사 {name}가 실패했다: PR이 바꾼 파일만 검사하므로 고치거나, 무관하면 그 이유를 댓글에 적을 것."))
    for name, (state, url) in sorted(pending.items()):
        print(f"  {state}  {name}  {url}")
        blockers.append((3, f"{name}가 아직 끝나지 않았다({state}): 끝난 뒤 요청할 것."))
    if "Check TC PRs" in failed:
        notes.append("Check TC PRs 실패는 공지상 따로 설명하지 않아도 된다. 단 TC Merge Gate 댓글이 차단을 말하면 그 사유는 풀어야 한다.")
    if not any(k.startswith(("gha-ci: test_", "ci/circleci")) for k in checks):
        blockers.append((3, "head에 CI 테스트 결과가 없다(/run all 전이거나 그 뒤에 push함): PR에 `/run all` 코멘트를 달고 결과를 기다릴 것."))

    # Earlier requests and the bot's replies
    reqs = [c for c in comments if f"@{BOT}" in (c.get("body") or "") and REQUEST.search(c["body"]) and login(c) != BOT]
    replies = [c for c in comments if login(c) == BOT and ("(자동 확인)" in (c.get("body") or "") or "강제" in (c.get("body") or ""))]
    print(f"\n## earlier requests and bot replies: {len(reqs)} request(s), {len(replies)} reply(ies)")
    for c in sorted(reqs + replies, key=lambda c: c["createdAt"]):
        body = (c.get("body") or "").strip().splitlines()
        tag = "reply" if c in replies else "request" + (f", edited {kst(c['lastEditedAt'])}" if c.get("lastEditedAt") else "")
        print(f"  {kst(c['createdAt'])} KST  {login(c)}  ({tag})")
        for ln in [ln for ln in body if ln.strip()][:8 if c in replies else 2]:
            print(f"    {ln[:200]}")
    if reqs:
        latest = reqs[-1]
        if latest.get("lastEditedAt"):
            notes.append("마지막 요청 댓글이 수정됐다: 봇은 수정된 요청을 철회로 처리한다. 새 댓글로 다시 요청할 것.")
        later = [c for c in commits if c["committedDate"] > latest["createdAt"]]
        if later:
            notes.append(f"마지막 요청({kst(latest['createdAt'])} KST) 뒤에 커밋 {later[-1]['oid'][:10]}이 있다: 그 요청으로는 머지되지 않으니 새 댓글로 요청할 것.")
        held = [c for c in replies if c["createdAt"] > latest["createdAt"] and "보류" in (c.get("body") or "")]
        if held:
            notes.append("지난 요청이 보류됐다(위 bot reply): 새 요청은 그 사유 하나하나에 답해야 한다.")

    # PR body
    body = [ln for ln in (pr.get("body") or "").splitlines() if ln.strip()]
    print("\n## PR body (first lines)")
    for ln in body[:15]:
        print(f"  {ln[:200]}")

    print(f"\n## blockers: {len(blockers)}")
    for stage, title in STAGES.items():
        group = [b for s, b in blockers if s == stage]
        if group:
            print(f"  {title}")
            for b in group:
                print(f"    - {b}")
    print(f"\n## notes: {len(notes)}")
    for x in notes:
        print(f"  - {x}")


if __name__ == "__main__":
    main()
