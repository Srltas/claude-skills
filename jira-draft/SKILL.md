---
name: jira-draft
description: "Draft a CUBRID Jira issue (bug or task) from the current work, or redraft an existing one: a short English title and a Korean body under English section headers, ready to paste. Draft only, never posts. To read an issue, use jira-fetch. Triggers on phrases like 'jira 이슈 초안 작성해줘', 'CBRD 이슈 초안', '이 작업 jira 이슈로 정리'."
argument-hint: "bug|task [subject]"
---

# Draft a CUBRID JIRA issue

Write a ready-to-paste CUBRID JIRA issue from the current work. **Title in concise English; section headers in English; body in Korean 합니다체, as plain text.** The **Description** is connected, easy-to-understand prose (a reader new to the issue should get it); the **other sections are 개조식** (bullet points, 핵심만). This produces a draft only. You paste it into JIRA; the skill does not post.

## Step 1: Pick the type

- **bug**: something is broken / misbehaving.
- **task**: non-bug work (개선 / 기능 / 일반 작업).

Infer from the context; ask only if it is genuinely unclear.

## Step 2: Gather the facts

Pull the specifics from the session (or ask the user):

- bug: 증상, 빌드/버전, 재현 절차, 기대 vs 실제.
- task: 무엇을·왜, 사양 변경 여부, 구현 방향, 완료 조건.

Do not invent. If a field is unknown, write `(확인 필요)` rather than guessing. (Optional: verify CUBRID behavior or terms with **cubrid-manual** before asserting.)

## Step 3: Write the draft

**Title (English, concise):** `[<AREA>] <short summary>`: one line, specific, no trailing period. Example: `[JDBC] getObject(LocalDateTime) throws on TIMESTAMP column`.

**Body (Korean, plain text)** under the English headers for the chosen type. Plain text means no Markdown (`##`, `**`, tables) and no Jira wiki markup (`h2.`, `{code}`, `||`, `*` bullets): a header is a line of its own, an item is a `- ` line (a nested one indented two spaces), and SQL or a command sits on its own line indented four spaces. The user pastes it as it is and finds markup harder to read.

### bug

```text
Description
처음 보는 사람도 이해할 수 있게 문제 상황을 합니다체 문장으로 이어서 설명 (한두 문단)

Test Build
- 첨부한 재현 파일로 확인한 빌드와 클라이언트 (최신 Nightly 포함, 예: 11.4.6.1963-0e7d3c1 csql, JDBC 11.3.1.0050)
- (있으면) 재현 파일 없이 실패만 확인한 빌드 (CI 등)

Repro
- 첨부한 재현 파일과 실행 명령
    csql -u dba <db_name> -i <파일>.sql
- 파일의 핵심 질의
    핵심 SQL

Expected Result
- 기대 동작

Actual Result
- 실제 동작 (에러/로그 요약)

Additional Information
- (선택) 로그, 환경, 참고 링크
```

#### Repro files and Test Build

A developer or QA engineer should reproduce the bug by running a file, not by copying statements out of the issue, so a bug draft comes with repro files run on every build it names.

- **Files**: an `.sql` file for csql, a single-file Java program when JDBC is involved, and a shell script only for what neither can do (a server restart, a utility). Each file creates and drops its own objects and numbers its cases; the Java one prints `FAIL` for a wrong result and exits 1. They run on Linux too: ASCII with LF line endings, no local paths, Java 8 compatible.
- **Where**: `./jira/<short-name>-repro/` (jira-fetch's `./jira`), unless the user names another place. Not the session scratchpad, which is cleared.
- **Run each file on every build Test Build lists, the newest Nightly included.** A released build is the latest patch of its branch, `cubrid/cubrid:<ver>`: compare a local image's digest with `docker buildx imagetools inspect cubrid/cubrid:<ver>` first, since a stale image hides fixes. The Nightly is `ghcr.io/srltas/cubrid-nightly`, whose local tags lag: pull the newest version's build tag, which `gh api "/users/Srltas/packages/container/cubrid-nightly/versions?per_page=1" --jq '.[0].metadata.container.tags'` prints. Every image has the database `cubdb` and the user `dba` with no password:

  ```bash
  docker run --rm -d --name repro -p 33100:33000 <image>
  docker cp <file>.sql repro:/tmp/ && docker exec -u cubrid repro csql -u dba cubdb -i /tmp/<file>.sql
  docker cp -L repro:/home/cubrid/CUBRID/jdbc/cubrid_jdbc.jar .
  java -cp cubrid_jdbc.jar <Name>.java jdbc:cubrid:localhost:33100:cubdb:::
  docker rm -fv repro
  ```

  csql keeps going after a failing statement, so one run shows every case. The jar is a link to the versioned driver file, hence `-L`; that file's name (`docker exec repro ls -l /home/cubrid/CUBRID/jdbc`) gives the driver version for Test Build. On Java 8, `javac <Name>.java` first, then `java -cp cubrid_jdbc.jar:. <Name> <url>`. Remove an image pulled only for this run (`docker rmi`).
- **Test Build** lists the builds the files ran on, each with its client (csql, or JDBC and the driver version). Builds where the failure was only seen elsewhere (CI, another report) go in a separate bullet.
- **Repro** gives each file's run command on its own indented line, written for the reader's server (`<db_name>`, broker port 33000, not this container's), and keeps the core statements inline, so the issue reads without the attachments.

### task

```text
Description
이 작업이 무엇이고 왜 필요한지 합니다체 문장으로 이어서 설명 (한두 문단)

Specification Changes
- 바뀌는 것의 현재 → 목표 (무엇이 달라지는가)

Implementation
- 그것을 어떻게 구현하는가 (내부 흐름·범위)

Acceptance Criteria
- 완료로 인정되는 조건 (검증 가능하게)

Definition of Done
- 코드 / 테스트 / 문서 등 완료 기준
```

#### What belongs in Specification Changes

QA and the manual writers read this section, so there is one test: **does this work force a test or a document to change?** Do not read "사양" narrowly as "an SQL syntax change". If any of these differs, the answer is **not 없음**:

- **동작**: query results, default behavior, error codes and messages, log or output format
- **인터페이스**: SQL syntax, function and API signatures, JDBC behavior, CLI options
- **설정**: parameters added or removed, defaults, allowed ranges
- **산출물·의존성**: library versions, the shipped jar set, file paths and names, supported JDK and platforms
- **제약**: supported scope, compatibility, performance guarantees

**Form**: write each item as `현재 → 목표`, concrete down to the version, path, or value, and use a row list (below) once there are several. Pinning down what does *not* change helps too (e.g. "그 외 라이브러리·경로 변경 없음").

**Genuinely 없음** covers only a pure internal refactor where nothing observable from outside changes. Even then, do not write a bare "없음": say in one line what stayed the same (e.g. "없음 (동작·인터페이스·산출물 구성 동일)").

#### Write it to be read (shape rules)

The reader should get it by skimming. Shape is not a matter of taste: **the shape of the data decides it.**

- **Row list / bullets / sentence**: plain text has no tables, so the same field repeated across several targets is a **row list**: a lead line that names the columns, then one `- ` line per target (e.g. `- 대상: 현재 → 변경 후`); two or three unrelated facts are bullets; one fact is just a sentence.
- **One bullet = one fact**: never cram `현재 → 목표` into a single sentence. When the result differs by condition, make each condition a row, grouped by version when versions differ.
- **Pull a list of four or more out of the sentence**: do not chain more than four class/file/option names with commas. Split them into a list when the reader needs each name; compress to **기준 + 개수** when they only need the scope (e.g. "Wrapper를 구현하는 7개 클래스, 상속 포함 12개 타입").
- **Say a shared fact once, up front**: when several rows share the same current state, state it once in the lead line and leave only what differs in the rows.
- **Split blocks that differ in kind**: do not mix behavior, scope, exclusions, and no-change into one bullet list.

Rules: **Description is 합니다체 prose** (one or two easy paragraphs), never 했다체 and never a run of short sentences: join related facts with connectives (예를 들어, ~하지만, ~하므로). **Every other section is 개조식** (one line per item, essentials only), each item a noun phrase or a 합니다체 sentence. Do not drop an empty section: leave `없음` or `(확인 필요)` (only `Additional Information` may be omitted when there is nothing). No em-dash (`—`): use commas, colons, parentheses, periods.

## Step 4: Check for duplicates

For a new issue (not a redraft of an existing one), run the **jira-dup-check** skill on the draft's title and Description, searching the project it will be filed in. Put its report under the draft. If it judges an existing issue 중복, say so before the draft and recommend adding to that issue instead of filing a new one.

## Step 5: Output

Print the title and the body as two copy-paste `text` blocks, labelled 제목 and 본문, since each goes into its own JIRA field. For a bug, list the repro files' full paths after the body, to attach to the issue. Do not post to JIRA: tell the user to paste them into a new CUBRID JIRA issue.
