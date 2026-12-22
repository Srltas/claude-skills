#!/usr/bin/env bash
# Apply google-java-format (AOSP style, in place) to Java files of a repository whose CI checks that format.
#   format.sh [--version <ver>] <changed|staged|all|FILE...>
# version: the one that the repository's .github files name. When they name none, nothing is formatted (exit 3)
#   unless --version is given.
# jar resolution: $GJF_JAR -> $GJF_DIR/<name> (if set) -> ~/.cache/<name> -> auto-download from GitHub releases into ~/.cache
#   ($GJF_JAR may also name the folder that holds the jars)
set -uo pipefail

VER=""; SCOPE=""; FILES=()
while [ $# -gt 0 ]; do
  case "$1" in
    --version) VER="${2:-}"; shift 2;;
    changed|staged|all) SCOPE="$1"; shift;;
    -h|--help) echo "usage: format.sh [--version <ver>] <changed|staged|all|FILE...>"; exit 0;;
    -*) echo "error: unknown option: $1" >&2; exit 2;;
    *) FILES+=("$1"); shift;;
  esac
done

[ -n "$SCOPE" ] || [ "${#FILES[@]}" -gt 0 ] || { echo "error: give a scope (changed|staged|all) or file paths" >&2; exit 2; }
command -v java >/dev/null 2>&1 || { echo "error: java not found on PATH" >&2; exit 2; }

repo_root() { git -C "$1" rev-parse --show-toplevel 2>/dev/null || true; }

if [ -n "$SCOPE" ]; then
  ROOT="$(repo_root .)"
else
  # One run takes its version from one repository, so files of a second one would get the wrong style.
  ROOT="$(repo_root "$(dirname "${FILES[0]}")")"
  for f in "${FILES[@]}"; do
    [ -f "$f" ] || { echo "error: not a file: $f" >&2; exit 2; }
    [ "$(repo_root "$(dirname "$f")")" = "$ROOT" ] || { echo "error: the files belong to different repositories; run once per repository" >&2; exit 2; }
  done
fi

if [ -z "$VER" ] && [ -n "$ROOT" ]; then
  VER="$(grep -rhoE 'google-java-format-[0-9.]+-all-deps' "$ROOT/.github" 2>/dev/null | sed -E 's/^google-java-format-(.+)-all-deps$/\1/' | sort -u | paste -sd ' ' -)"
fi
case "$VER" in
  "") echo "stop: the CI of ${ROOT:-this folder} does not check google-java-format, so no file was changed" >&2; exit 3;;
  *" "*) echo "error: the CI of $ROOT names several versions: $VER" >&2; exit 2;;
esac

name="google-java-format-$VER-all-deps.jar"
JAR="${GJF_JAR:-}"
if [ -z "$JAR" ] || [ -d "$JAR" ]; then
  # search the local jar folders (if set) then the cache; no hardcoded personal path
  folder="$JAR"; JAR=""
  for dir in "${GJF_DIR:-}" "$folder" "$HOME/.cache/claude-skills/google-java-format"; do
    [ -n "$dir" ] || continue
    [ -f "$dir/$name" ] && { JAR="$dir/$name"; break; }
  done
fi
if [ -z "$JAR" ]; then
  cache="$HOME/.cache/claude-skills/google-java-format"; mkdir -p "$cache"
  JAR="$cache/$name"
  url="https://github.com/google/google-java-format/releases/download/v$VER/$name"
  command -v curl >/dev/null 2>&1 || { echo "error: need curl to download $name" >&2; exit 2; }
  echo "· downloading $name from GitHub releases" >&2
  curl -fsSL "$url" -o "$JAR" || { echo "error: download failed ($url) - check the version number" >&2; rm -f "$JAR"; exit 2; }
fi
[ -f "$JAR" ] || { echo "error: jar not found: $JAR" >&2; exit 2; }
echo "· jar: $JAR" >&2

if [ -n "$SCOPE" ]; then
  FILES=()
  # git reports paths relative to the repo root, so run from there: called in a subdirectory the
  # paths would not resolve and every file would be silently unreadable.
  [ -n "$ROOT" ] && cd "$ROOT"
  if [ "$SCOPE" = changed ]; then
    [ -n "$ROOT" ] || { echo "error: 'changed' needs a git repository" >&2; exit 2; }
    while IFS= read -r f; do [ -n "$f" ] && FILES+=("$f"); done < <(git diff --name-only --diff-filter=ACM -- '*.java')
  elif [ "$SCOPE" = staged ]; then
    [ -n "$ROOT" ] || { echo "error: 'staged' needs a git repository" >&2; exit 2; }
    while IFS= read -r f; do [ -n "$f" ] && FILES+=("$f"); done < <(git diff --cached --name-only --diff-filter=ACM -- '*.java')
  elif [ "$SCOPE" = all ]; then
    # tracked sources only: a bare find also sweeps build output (target/, build/), which is
    # thousands of generated files in a big checkout.
    if [ -n "$ROOT" ]; then
      while IFS= read -r f; do [ -n "$f" ] && FILES+=("$f"); done < <(git ls-files '*.java')
    else
      while IFS= read -r f; do [ -n "$f" ] && FILES+=("$f"); done < <(
        find . \( -path '*/target/*' -o -path '*/build/*' -o -path '*/.git/*' \) -prune -o -name '*.java' -print)
    fi
  fi
fi
[ "${#FILES[@]}" -gt 0 ] || { echo "no .java files for scope '${SCOPE:-files}'"; exit 0; }

echo "· formatting ${#FILES[@]} file(s) with google-java-format $VER (AOSP, in place)" >&2
# Report the formatter's own status: a trailing echo would mask a total failure as success.
if ! printf '%s\0' "${FILES[@]}" | xargs -0 java -jar "$JAR" -a -r; then
  echo "error: google-java-format failed; files may be partially formatted (check the output above)" >&2
  exit 1
fi
echo "done: ${#FILES[@]} file(s) processed"
