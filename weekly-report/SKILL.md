---
name: weekly-report
description: "Turn Jira issue keys, or with none the user's own work of the period found in Jira and GitHub, into weekly-report text: one short Korean line per issue saying what it is, then the same lines with nested 개조식 bullets for the period's changes, what the team lead should know, and where the comment discussion stands."
argument-hint: "[ISSUE-KEY...] [--since YYYY-MM-DD]"
disable-model-invocation: true
allowed-tools:
  - Bash
  - Read
  - Grep
  - Glob
---

# Weekly-report text from Jira issues

Two blocks for the weekly report, issues in the order the keys were given: one line per issue saying what it is (one line per cell of the sheet), then the same lines with nested bullets on what the period brought: the changes, what the team lead should know, and where the comment discussion stands. With no keys, the skill first finds the user's own work of the period in Jira and on GitHub. Draft only, nothing is posted anywhere.

## Step 0: Prereqs

- The **jira-fetch** skill, installed next to this one (this skill calls its helper). Its constraints apply: it reads only what the configured CUBRID account can open, and an issue it cannot open fails with `HTTP 401`.
- `gh`, logged in, for the pull requests. Without it the bullets come from Jira alone.

## Step 1: Parse the arguments

- **Keys**: every `PROJECT-NUMBER` in `$ARGUMENTS`. Accept commas or spaces, a pasted issue URL, and lower case (`apis-1111` -> `APIS-1111`). Drop duplicates and **keep the order given**: the report rows should match what the user typed. **No keys** means auto mode: the script finds them (Step 2).
- **Period**: `--since YYYY-MM-DD` when given (`MM-DD` means the latest such date up to today), otherwise seven days before today, so last week's report day is covered again rather than missed. It runs from 00:00 that day to now.

## Step 2: Fetch

With keys, two calls at once:

```bash
bash ${CLAUDE_SKILL_DIR}/../jira-fetch/assets/fetch_jira.sh APIS-1111 TOOLS-4324 ...
```

```bash
python3 ${CLAUDE_SKILL_DIR}/assets/activity.py --since 2026-12-11 APIS-1111 TOOLS-4324 ...
```

- `fetch_jira.sh` writes `./jira/<KEY>.md`: the title as `# heading`, the description, then `## Comments` with one `### <author> · <time>` heading per comment. Fetch every key each time, even one whose `.md` exists: an older file lacks the period's comments. A key it lists as `(missing: ...)` was not read this time; never fall back to an older file.
- `activity.py` prints `you:` (the user's Jira name) and the period, then per issue: its state now, the field changes in the period (a new link with the linked issue's title), the description's diff from the period start (Jira markup, capped; none for an issue filed in the period), which comments fall in the period, and the CUBRID pull requests whose title carries the key, split into those opened, merged, or closed in the period and those opened before and still open, each `by you`, `by <login> (<GitHub name>)`, or `by bot <login>` (the empty TC PRs a bot opens are left out). An issue the user reported that someone else owns stops after its state with `line only`.

**Auto mode** (no keys): run the script alone first, then `fetch_jira.sh` with the keys it found, in its order:

```bash
python3 ${CLAUDE_SKILL_DIR}/assets/activity.py --since 2026-12-11
```

Before the per-issue part it prints these lists:

- `found`: their own issues first, then others' issues they worked on, then the issues they reported that someone else owns (`line only`, listed whenever they moved). Per issue: the fields they changed and their comments (`you:`, dated in the per-issue part), and on GitHub, dated, the PRs whose title names the issue that they opened, pushed to, reviewed (with the verdict), or commented on, or a branch named after it that they pushed with no PR. Their own issues and PRs that only others moved are in too (`only others`, `by others`).
- `pull requests outside CUBRID Jira (line only)`: PRs whose title names no CUBRID issue, such as Hibernate upstream, each with `about:`, the first paragraph of its body.
- `pushes with no PR and no CUBRID key`, such as a fork's branch. GitHub's event feed can lag a few hours, so the last pushes may be missing.
- `left out`: issues the user only watches, with nothing of theirs in the period.

## Step 3: Write the line (what the issue is)

Compress the `.md`'s title and description into one line. **The line answers "what is this issue", not "what did I do" or "what is its status"**: the period goes in the bullets.

```text
APIS-1088 JDBC 구버전 PROTOCOL 호환성 코드 제거
TOOLS-4888 CMT 단위 테스트 라이브러리 Java 8 지원 버전으로 업그레이드
```

- **Form**: `<KEY> <요약>`, key first, one space, then the summary. No trailing period (it goes in a cell).
- **명사형 종결**: end on a noun form ("추가", "제거", "업그레이드", "검토"), the usual weekly-report register.
- **Length**: around 60 characters after the key, 80 at the very most.
- **Content**: 대상 + 무엇을 하는가. One thread only.
- **Never list** the description's steps, checklists, sub-items, or affected files. Those belong in the issue, not the report line.
- **Do not just copy the title.** Titles are often vague (`[JDBC] PROTOCOL 호환성 제거 관련`): use the description to make the line concrete. If the title is already specific and complete, reusing its substance is fine.
- Drop the `[AREA]` bracket from the title; the key already identifies the area.
- **Work outside CUBRID Jira** (auto mode): one line per issue key in the PR titles (`HHH-21457 ...`), or per PR (`<repo>#<n> ...`) when there is none, written from the title and `about:`. For CUBRID work done upstream, say what it changes for CUBRID. A push with no PR gets no line: nothing says what it was for.

## Step 4: Write the bullets (what the period brought)

Under each line, one to four bullets the team lead should hear. Take the facts from `activity.py` and from the `.md` (the description and every comment), then keep what matters, in this order:

1. **Progress**: the step the work reached, in plain words rather than the status name: 접수 (Confirmed), 분석 착수 (Analysis), 개발 착수 (Develop), 개발 완료 (Handover: merged, then the test spec and manual), 해결 (Resolved), QA 테스트 (Test), 종료 (Tested, Closed). **The pull requests outrank the status**: Handover is often set the day a PR opens, and a fix can merge while the issue still says Develop. Write 머지 only for a merged PR, and name a PR by what it changes, not by number: 드라이버 PR, 엔진 PR, TC PR, and 엔진 반영 PR for a `cubrid` PR that only moves a driver submodule.
2. **Schedule and scope**: a due date set or moved (목표일), a fix or planned version changed, scope added or cut, a new linked issue, a new assignee. Plans come from the fields: a version or date someone hopes for in a comment is a proposal, neither a plan nor an open question. Claim an added or cut item only from the lines the description diff shows: a capped diff (`(N more)`) hides the rest, so call it 사양 보강 and name only what is visible. Text that left the description for a comment was moved, not cut.
3. **Discussion**: each topic in the comments that moved in the period: what was proposed or asked, and where it stands (합의, 결정, 답변 대기, 검토 중). Report the conclusion, not the exchange. A link, a log, or a test result can back a bullet but is not a topic.
4. **Waiting or blocked**: what the issue now waits on: a review, a failing CI, another team or issue, a decision the lead has to make (판단 필요), or a question to the assignee still unanswered, even one from before the period (답변 대기 when someone else owes the answer, 대응 필요 when the user does). An ask in the description or a comment is open only while nothing after it settles it: a later section of the description, a reply, or a status change that answers it (a triage that accepts a proposal settles it; an unrelated step does not).

When nothing happened in the period: one bullet, `변경 없음`, followed by what the issue still waits on, if anything.

**Someone else's issue** (auto mode lists its assignee): write only the user's part, such as the review (with its verdict), the TC fix, or the answer, dated from the `found` list, and what came of it. The owner's own progress stays out.

**Line only**: an issue the user reported that someone else owns (`line only` in the script's output, with keys or without) and work outside CUBRID Jira get the line and no bullets, even when the user worked on them in the period.

For the period 2026-12-11 to 2026-12-18 (the form only: these facts are that week's and go stale, so never reuse them):

```text
APIS-1150 첫 요청 전 lazy 연결의 isValid()가 false를 돌려주는 문제 수정
  - 접수 (12/17) 후 분석 착수 (12/18), 목표일 1/31
  - 논의: 확인 방식은 브로커 PING(B안)으로 합의 (12/17), Taehwan Seo가 구현 때 확인할 경우 4건 제시
  - 논의: lazy 옵션 단계적 폐기는 방향 합의 (12/17), 폐기 이슈 별도 등록은 대응 필요
APIS-1154 JDBC 미지원 메서드의 규격 기본값 반환과 잘못된 인자의 SQLException 처리
  - 드라이버 PR 머지 (12/18), 엔진 반영 PR은 CI 실패로 머지 대기
  - 사양 보강: 바뀌는 곳을 11개 항목으로 정리, null 인자와 닫힌 연결의 오류 추가
```

- **Form**: two spaces, `- `, then the point. 개조식 ending on a noun (머지, 착수, 합의, 대기), around 60 characters, no trailing period.
- **Dates** as `12/18`, in parentheses after the fact.
- **People**: a bullet without a name reads as the user's own work (`you:` in the script's output). Name anyone else whose work a bullet reports, such as a fix, a review, or an answer, by their Jira display name: the issue's assignee when they wrote the PR, otherwise the GitHub name next to the PR's login, which usually matches (`Hong Gildong 수정 PR 머지`). Status steps (접수, 담당 배정) and a bot's PR (`by bot ...`) take no name.
- **Leave out** run IDs, commit SHAs, file paths, test names, and a PR's inner steps (pushes, rebases, CI re-runs).
- **Only what Jira and the PRs show.** Work recorded in neither (local analysis, a meeting) goes in only when the user supplies it.

## Step 5: Output

The period first, then the two blocks, each under its label and in a `text` code block so it copies cleanly:

1. `기간: 2026-12-11 ~ 2026-12-18`
2. `한 줄 요약`, then the lines alone, nothing interleaved, for the sheet's one-line cells: the Jira issues in the script's order, then (auto mode) the work outside CUBRID Jira.
3. `보고 항목`, then the same lines in the same order, each with its bullets; a line-only item stands alone.
4. Auto mode only: after the blocks, one line `제외 (지켜보기만 함): <KEY>, ...` with the left-out issues, and, when the script listed any, one line `PR 없는 push: <repo> <branch> (<N>회), ...`, so the user can ask for any of them.

Then, if any key could not be read, list those separately with the reason and what would unblock them:

```
읽지 못함: CUBRIDQA-1509 (이 계정으로 열람할 수 없음, 내용을 알려주시면 그 줄만 채웁니다)
```

Do not invent a line or bullets for an issue you could not read, and do not guess from the key alone. If the pull requests could not be checked, say so in one line.

## Notes

- The line stays the same week to week because it describes the issue; the bullets carry the week.
- The skill keeps no history. If the user names the day of the last report, pass it as `--since`: the overlap of that one day is safer than a gap.
