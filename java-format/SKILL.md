---
name: java-format
description: "Format Java files in place with google-java-format, only in a repository whose CI checks that format, such as the CUBRID JDBC driver, CMT, or the engine: the changed, staged, or all files, or given paths. Use it there before committing Java changes. Test case repositories, Hibernate, and other Java code keep their own style. Triggers on phrases like '포맷 확인해줘', 'google-java-format 적용', '자바 포맷 맞춰줘'."
argument-hint: "<changed|staged|all|FILE...> [--version <ver>]"
allowed-tools:
  - "Bash(bash ${CLAUDE_SKILL_DIR}/assets/format.sh *)"
---

# Apply google-java-format

Format Java files with google-java-format in **AOSP style, replaced in place** (`-a -r`). Handles the four scopes: changed, staged, all, or explicit paths.

Only a repository whose CI checks this format gets it. The helper reads the version from the repository's `.github` files. When they name none, it stops and changes nothing (exit 3): test case repositories, Hibernate, and other Java code have their own style, and reformatting them buries the real change in the diff.

## Step 1: Run

```bash
bash ${CLAUDE_SKILL_DIR}/assets/format.sh <changed|staged|all|FILE...>
```

- `changed`: working-tree changes (`git diff --diff-filter=ACM -- '*.java'`)
- `staged`: staged files (`git diff --cached …`)
- `all`: every tracked `*.java` of the repository
- or one or more file paths, all of one repository

`--version <ver>` takes the place of the version from the CI and also formats where the CI has no such check. Pass it only when the user named a version.

The helper resolves the jar in this order (no hardcoded personal path): `GJF_JAR` (explicit jar path) → `google-java-format-<ver>-all-deps.jar` in your local jar folder, set with `GJF_DIR` or `GJF_JAR` (e.g. `export GJF_DIR="$HOME/Driver/google-java-format"`) → the cache `~/.cache/claude-skills/google-java-format/` → otherwise auto-download that version from GitHub releases into the cache. Needs `java` on PATH (and `curl` only if it has to download).

## Step 2: Report

Say how many files were formatted, or that the repository's CI does not check this format. This edits files **in place**, so suggest reviewing `git diff` before staging. For the `all` scope on a large tree, confirm the scope with the user first (it can touch many files).

Notes: style is AOSP (4-space) via `-a`, matching your convention. To format a specific file, pass its path instead of a scope word.
