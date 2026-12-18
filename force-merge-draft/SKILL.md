---
name: force-merge-draft
description: "Draft the comment asking the merge bot to force-merge a CUBRID/cubrid engine PR (@mhoh3963 강제 머지): first check what the bot checks (approval after the last code change, unanswered threads, conflicts, TC PRs), then back each CI failure with its case, run link, and reason. Draft only, never posts. For CI triage alone, use ci-check. Triggers on phrases like '강제머지 요청 댓글 써줘', '강제 머지 요청 초안', 'force merge 요청'."
argument-hint: "[PR number or URL] [--msg]"
allowed-tools:
  - "Bash(python3 ${CLAUDE_SKILL_DIR}/assets/merge_context.py *)"
  - "Bash(python3 ${CLAUDE_SKILL_DIR}/../ci-check/assets/ci_check.py *)"
---

# Draft a force-merge request for a CUBRID engine PR

Write the `@mhoh3963 강제 머지` comment for a `CUBRID/cubrid` PR so the merge bot can act on it the first time: check what the bot checks, back every CI failure with evidence the bot can verify, and hand the user one block to paste. **Draft only**: it never posts, approves, re-runs CI, or pushes.

## Step 0: How the bot decides

The bot (comments by `mhoh3963` that end in `(자동 확인)`) reads requests every 30 minutes, around the clock, weekends included. These rules come from its two notices (the automatic one since 12-08 11:30 KST) and were checked against its replies on real PRs.

- **A request** is a new general comment on the engine PR's Conversation tab that holds `@mhoh3963` and `강제 머지` (`강제 merge` and `force merge` work too). The PR body, a review, an inline comment, or a comment on a TC PR is not read.
- **It holds the request** when any of these fails:

| Check | Holds when |
|---|---|
| Base | the PR does not target `develop` |
| Conflict | the PR conflicts with `develop` |
| Approval | no approval on or after the last code change (merging `develop` in is not a code change) |
| Review threads | an unresolved thread, bot threads included, whose last comment is not the author's |
| Review bodies | an approval asks for something not done yet, such as another PR merging first |
| TC PRs | a TC PR with changes is unapproved, conflicts, or comes from a fork: the bot merges only `tc/pr-<N>` on the CUBRID repo, the only branch gha-ci tests |
| CI | a failure without a reason it can verify, or one the PR caused |
| Automated review | the bot's own review of the diff finds a defect |

- **When it passes**, the bot merges the TC PRs that have changes and the engine PR (squash), then posts any follow-ups its review found. The commit message is the one in the comment (format normalized) or its own summary of the PR.
- **Timing**: a PR that changes `.github/`, `.circleci/`, or `Jenkinsfile` merges only on weekdays 07-15 KST. A PR that only moves the `cubrid-jdbc`, `cubrid-cci`, or `cubridmanager` pointer skips the automated review.
- **Void requests**: editing the request comment withdraws it, and a commit pushed after it stops the merge. A new request is always a new comment. Urgent cases go to the bot's owner on Teams.

## Step 1: Gather (two calls at once)

Run both scripts every time, in parallel. A blocker one of them finds does not stop the other, so the user learns everything to fix in one pass.

```bash
python3 ${CLAUDE_SKILL_DIR}/assets/merge_context.py <PR number or URL>
```

```bash
python3 ${CLAUDE_SKILL_DIR}/../ci-check/assets/ci_check.py <PR number or URL>
```

- `merge_context.py` is read-only and refuses a PR outside `CUBRID/cubrid`. For the engine PR it prints the approvals against the last code change (each approval's review body as `|` lines), the review threads, the TC PRs from `tc/pr-<N>` (files, approval, fork), the TC Merge Gate comment, the changed files and submodule moves, the checks on the head, earlier requests with the bot's replies, and the first lines of the PR body, then `blockers` grouped by stage (Step 2) and `notes`. Needs `gh`, authenticated with read access to `cubrid-testcases-private-ex`.
- `ci_check.py` is ci-check's script; its SKILL.md explains every label.

Then look past the scripts:

- **Approval bodies**: a condition in one (merge order, a PR to land first) is a ④ blocker until it is met. Check it, e.g. `gh pr view <M> --repo CUBRID/cubrid --json state`.
- **`candidate on another branch`**: a TC PR that mentions the Jira key but is not on `tc/pr-<N>`. Ask the user whether it belongs to this PR. If it does and comes from a fork, moving it to `tc/pr-<N>` is a ② blocker.
- **An earlier hold**: the new comment must answer each reason in the bot's last reply. A reason still open is a blocker of its stage.

## Step 2: Judge in the order of fixing

A push resets the approval (the bot counts only one after the last code change) and the CI results (they belong to the old head), and a new CI run can turn up a failure that needs a push. So blockers are fixed, and reported, in this order:

| Stage | Blockers | Fix |
|---|---|---|
| ① PR 상태 | not OPEN, Draft, base not `develop` | settle it first: until then nothing else matters |
| ② push가 필요한 것 | ci-check's 고유 cases, a failed build or static check, a conflict, a TC PR that conflicts or comes from a fork | fix them all in one push, then comment `/run all` |
| ③ CI 근거가 모자란 것 | ci-check's 판정 불가 or 판정 없음, a failed shard with no failed case, checks still running, no CI result on the head, a sql_by_cci count that differs from develop's | `/run rerun <run>` (same build), a new `/run all` (it merges the newer develop), or wait; for the count, the case list on the run page's Summary |
| ④ push 없이 해결되는 것 | no approval after the last code change, Changes requested, unanswered threads, unapproved TC PRs, a condition in an approval | last, once ② and ③ are clear: an approval given before a push is lost |

A thread or a change request whose answer needs a code change moves to ②.

Open the report with one line: `요청 가능`, or `아직 불가` with the stages that have blockers (`아직 불가: ② 1건, ④ 1건`). With a ① blocker, report only ①. Otherwise list every stage that has blockers, in order, each with its fix, and stop. Write the draft only when nothing is left, or when the user asks for it anyway, to post after fixing. Never write the comment as if a blocker were not there.

Every CI failure that is not a blocker needs a reason the bot accepts:

| ci-check says | Reason in the comment | Cite |
|---|---|---|
| 공통 | develop 공통 실패 | the develop run ci-check compared against: the develop the run merged, or the nearest older commit with a verdict |
| 공통, newer develop passes | develop 공통 실패 (그 뒤 develop이 고침) | both develop runs, and the fixing commit when ci-check names one |
| flaky | flaky | the run of the same build that passed |
| develop flaky | develop에서도 간헐 실패 | the develop runs ci-check lists that failed it, and the one between them that passed |
| flaky 추정 | 다른 PR run에서도 같은 실패 | every run ci-check lists |
| sql_by_cci, same count as develop | develop 공통 실패 | the develop run with the same count |

The bot re-checks every claim against the runs, so:

- Name every run by its link. A claim such as "다른 PR run 6개" with no runs gets the request held.
- Never write another PR's number (`#N`) or its link: GitHub records the mention on that PR's timeline. The run link is the evidence, and the run page names its PR.
- Use runs from the same period as the PR's run. A run older than the case's latest answer change proves nothing.
- Claim a code/TC mismatch only with the commits on both sides and the run's checkout line (`[checkout] <repo> @ <ref> -> <sha>` in its plan job log).
- `Check TC PRs` needs no explanation. A static check (`license`, `pr-style`, `code-style`, `cppcheck`, `memory-monitor-check`) looks only at the PR's own files: it is a ② blocker unless it truly is unrelated, and then the comment says why.
- sql_by_cci logs carry no case list, so cite the count. Add the list only if the user supplies it (the run page's Summary).
- A run re-run with "Re-run failed jobs" keeps its number, and its page and ci-check show the latest attempt: cite it as it is.

## Step 3: Write the comment

Korean, 합니다체. The layout of a request the bot merged on the first try:

```markdown
@mhoh3963 강제 머지 요청

<이 PR이 바꾸는 것 한 문장>. CI 실패는 모두 이 PR과 무관합니다.

- 이 PR의 run: <run 링크>
- 비교한 develop run: 이 run이 병합한 develop `<sha 7자리>`의 run <run 링크>

**gha-ci: test_<suite> (<N>건): <모든 케이스의 공통 이유, 있을 때만>**
- `<케이스 경로>`: <무관한 이유>. <근거 run 링크>

TC PR: `tc/pr-<N>`의 <저장소별 TC PR 상태>
```

- The first line is exactly `@mhoh3963 강제 머지 요청`.
- The develop run line names the commit ci-check compared against. When that is the nearest older verdict rather than the merged commit itself, say so: `이 run이 병합한 develop <merged> 직전에 판정이 있는 <ref>의 run`.
- The summary sentence: for a submodule bump, `<submodule> 서브모듈 포인터만 바꾸는 PR입니다(<old> → <new>, <Jira key>).` with the SHAs in backticks, from the script's submodule moves and the commit list in the PR body; otherwise one plain sentence from the title and the diff.
- One section per failing suite. When all its cases share a reason, put it in the heading. More than ten cases go in `<details><summary>N건 목록</summary>`.
- Cases by the full path ci-check prints, runs by full link.
- TC PRs by their branch, not their number: `변경 파일이 없습니다` for empty ones; for one with changes, its repository, what it adds, and that it is approved.
- No CI failure: replace the CI part with `CI는 모두 통과했습니다.`
- After a hold: open with how each reason was resolved.
- **Merge order**: only when a review or the user names one with another engine PR. That PR is the only one the comment names by number.
- **Commit message**: only with `--msg` or when the user asks. Use the squash format on develop, under `커밋 메시지:` in a code block:

  ```text
  [<KEY>] <PR title without the key> (#<N>)

  http://jira.cubrid.org/browse/<KEY>

  <English body: what was wrong and what changed, wrapped near 100 columns, functions written as name ()>
  ```

Plain and factual: only what the bot needs to verify, no thanks or padding, no em-dash.

## Step 4: Hand off

Give the user the blockers and notes (if any), then the comment in one copy-paste block, then what posting needs:

- Post it as a new comment on the engine PR's Conversation tab, and never edit it afterwards: to change it, post another.
- Push every commit first: one pushed after the request stops the merge.
- The bot answers within about 30 minutes; a CI-config PR merges only on weekdays 07-15 KST.

**Do not post it.** Posting starts an automatic merge, so it is the user's step. Show the command only when the user asks, and run it only on their explicit go:

```bash
gh pr comment <N> --repo CUBRID/cubrid --body-file <draft file>
```
