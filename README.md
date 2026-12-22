# claude-skills

My personal collection of [Claude Code](https://www.claude.com/product/claude-code) skills, focused on CUBRID migration, JDBC, and Hibernate work.

## Skills

| Skill | Description |
|-------|-------------|
| `skill-create` | Scaffold a new skill in this collection from a workflow you just did |
| `commit` | Commit staged changes with a clean Conventional Commit subject |
| `submodule-bump` | (`/submodule-bump` only, manual) Show what each CUBRID submodule is pinned to and what is pending (`--status`), and pin one (cubrid-jdbc / cubrid-cci / cubridmanager) to a commit by dispatching the parent repo's bump Action, with validation before anything is dispatched |
| `cubrid-manual` | Look up CUBRID engine behavior in the version-pinned online manual |
| `cmt-manual` | Look up CUBRID Migration Toolkit (CMT) behavior in the online manual |
| `report` | Generate a CUBRID-house-style Korean analysis report as a Word (.docx): docx-js, Mermaid/SVG diagrams (Kroki) + matplotlib charts, with a structure check and a page-by-page visual render |
| `hhh-dialect-verify` | (`/hhh-dialect-verify` only, manual) Run the hibernate-core suite against CUBRID, diff pass/fail vs a baseline, classify failures by family |
| `hhh-dialect-verify-report` | (`/hhh-dialect-verify-report` only, manual) One-shot: run the suite (one/all CUBRID versions) → diff vs a baseline → always write the .docx report |
| `jdbc-ctp-verify-report` | (`/jdbc-ctp-verify-report` only, manual) One-shot: build the CUBRID JDBC driver → run the CTP suite → diff vs a baseline → classify → always write the .docx report |
| `jira-fetch` | Download a Jira Server issue (e.g. CUBRID CBRD) with its comments to a local Markdown file and load it as working context (wraps `Srltas/jira-to-md-downloader`; reads every project the configured CUBRID account can open, CUBRIDQA included; Atlassian Cloud not supported as-is) |
| `jira-draft` | Draft a CUBRID JIRA issue (bug/task) as copy-paste plain text: concise English title, Korean body in 합니다체 (Description as prose, the rest 개조식) under English section headers, checked for duplicates with jira-dup-check; a bug comes with repro files (csql, JDBC) run on every build it lists, the newest Nightly included. The reverse of jira-fetch |
| `jira-dup-check` | Check a CUBRID Jira draft for existing duplicate or related issues before it is filed: searches several Korean and English phrasings through the REST API, merges the hits, and judges each candidate (중복 / 관련 / 무관) with reasons. Its search script also runs as a plain CLI |
| `tutor` | (`/tutor` only, manual) Patient expert teacher for the current work or a topic: defines every term first, then teaches step by step, grounded in real code/manuals, with comprehension checks. Korean, chat-only |
| `blog` | (`/blog` only, manual) Draft a Korean tech blog post for velog (minimal text, visuals-first): scaffolds `work-docs/blog/<date>-<slug>/`, renders diagrams to images via Kroki (velog can't render Mermaid) + matplotlib charts |
| `java-format` | Apply google-java-format (AOSP, in place) to changed / staged / all / specific Java files of a repository whose CI checks it; takes the version from the CI, resolves the jar via `GJF_JAR`/`GJF_DIR`/cache or auto-downloads it |
| `pr-draft` | Draft a PR title (`[XXX-0000]` + easy English) and Korean body (Purpose / Implementation / Remarks) from the current branch's commits and diff; draft only |
| `self-review` | Review your own in-progress change as a hostile reviewer before any PR exists: gathers the contract (issue AC, commits, sibling conventions), runs nine passes in parallel subagents, and reports what you missed. Analysis only |
| `pr-review` | Review someone else's PR in depth from a URL (+ optional Jira key): fetches the whole repo as a detached worktree, reads every changed file, establishes why the code is that way before calling anything a defect, and reports to you. Posts nothing |
| `review-triage` | Fetch your PR's review comments (human + bot), judge each against the real code, and draft a Korean summary + fix plan (valid) or reasoned reply (not valid); analysis only |
| `ci-check` | Triage a CUBRID PR's CI: classify each failing test as 공통 / flaky / 고유 (CircleCI against other PRs' runs, gha-ci against develop's nightly verdicts at the develop each run tested and newer, then the rest of that nightly batch and other PRs' recent runs), report base staleness, and say whether to re-run, update the base, or investigate |
| `force-merge-draft` | Draft the `@mhoh3963 강제 머지` request comment for a CUBRID/cubrid engine PR: checks what the merge bot checks (approval after the last code change, unanswered threads, conflicts, TC PRs and forks, conditions in approval reviews) together with ci-check, lists the blockers in the order that avoids redoing work (pushes first, re-approval last), backs each CI failure with ci-check's evidence (case, run link, reason), and posts nothing |
| `weekly-report` | (`/weekly-report` only, manual) Turn Jira issue keys, or with none your own work of the period found in Jira and GitHub, into weekly-report text: one short Korean line per issue (via jira-fetch) for the sheet, then the same lines with nested 개조식 bullets for the period's changes, what the team lead should know, and where the comment discussion stands, read from each issue's history and CUBRID PRs |
| `worklog` | Keep one Markdown work record per issue in your public `work-docs` repo (`<KEY>/<KEY>-<slug>.md`), a shareable PR-linkable trail that complements the internal master DOCX. `--explainer` starts a figure-led note on an API or protocol change. Figures: SVG packet layouts and byte tables from measured traffic (`svgfig.py`, `tcp_log_proxy.py`), Mermaid flows, all render-checked (`render_check.sh`) |
| `note` | Record a dated study or analysis note (PoC, review, code analysis), issue-related or not, in the public `work-docs` repo (`<category>/<YYYY-MM-DD>-<slug>.md`), with figures drawn and checked the worklog way |

## Naming convention

Skills are grouped by domain prefix:

| Prefix | Domain |
|--------|--------|
| `hhh-` | Hibernate ORM upstream / dialect work |
| `cmt-` | CUBRID Migration Toolkit (runs, schema/data parity) |
| `jdbc-` | CUBRID JDBC driver |
| `cubrid-` | General CUBRID (e.g. manual lookup) |
| _(none)_ | Skills whose name already says what they do, whether general-purpose (`commit`, `note`) or workflow-specific (`pr-review`, `ci-check`, `submodule-bump`) |

## Install

Where you edit the skills, clone the repo and link each skill into `~/.claude/skills/`, so edits here are live without reinstalling:

```bash
git clone https://github.com/Srltas/claude-skills.git
cd claude-skills
just install      # link every skill (an old copy that matches the repo goes to the Trash)
just list         # list the skills and whether each one is linked
just check        # check every skill against the conventions
just remove NAME  # unlink one skill
```

Anywhere else, install copies with the [`skills`](https://github.com/vercel-labs/skills) CLI:

```bash
npx skills add Srltas/claude-skills -y -g
```

Use one way per machine: `npx skills` manages copies, `just install` links to this repo.

## Trigger evals

`evals/` checks that Claude picks the right skill among neighbors that are easy to mix up (worklog, note, report; self-review, pr-review, review-triage; jira-fetch, jira-draft, jira-dup-check; ci-check, force-merge-draft) and picks none for a nearby general question. Each case is a prompt a user might type, a `graders/fires-<skill>.md` for the skill that must be invoked, and a `graders/not-<skill>.md` for each skill that must not be. `just eval` runs the cases with [`claude plugin eval`](https://code.claude.com/docs/en/plugin-evals) on a temporary plugin built from these skills:

```bash
just eval                              # every case, 3 runs each
just eval --case 'review-*' --runs 1   # one group, one run each
```

Every run is a real model call on your account, about $0.10 each with Opus. Claude can pick a skill but not carry it out, so each run ends right after the pick. Reports go to `evals/results/`, which is not committed. After changing a description, re-run its cases.

## License

MIT. See [`LICENSE`](LICENSE).
