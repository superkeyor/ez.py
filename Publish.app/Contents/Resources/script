#!/usr/bin/env bash

usage() {
    cat <<'HELP'
Prepare, build, and publish ez to PyPI using uv.

Usage:
    bash publish.sh [VERSION]
    VERSION       The new version, such as 13.0.0. Default: the next one.
    -h, --help    Show this help and exit.

Notes:
    1. Updates catalogs/CLI metadata, sets VERSION or the next version (12.1.9 -> 12.2.0), and
       publishes a fresh sdist and universal wheel.
    2. The PyPI token is UV_PUBLISH_TOKEN, from the environment or from pypi.env in the ep vault.
       Without ep, it is the [pypi] token in ~/.pypirc.
    3. After upload, stages all changes, commits with the version as message, pushes
       origin/main, and runs ezupdate three times. Requires uv, Git, and ezupdate from ~/.bash_profile.
    4. Failures stop the release. An uploaded version cannot be rolled back.

Example:
    bash /path/to/ez/publish.sh
    bash /path/to/ez/publish.sh 13.0.0

See also:
    python scripts/prepublish.py --help
HELP
}

case "${1:-}" in
    -h|--help)
        usage
        exit 0
        ;;
    ""|[0-9]*)
        ;;
    *)
        usage >&2
        exit 2
        ;;
esac
if (( $# > 1 )); then
    usage >&2
    exit 2
fi

csd="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)" || exit 1
if [[ "$csd" == *.app/Contents/Resources ]]; then
    csd="$(cd "$csd/../../.." && pwd)" || exit 1
fi
cd "$csd" || exit 1

if [[ -f "$HOME/.bash_profile" ]]; then
    if ! source "$HOME/.bash_profile"; then
        printf 'Could not load ~/.bash_profile; release stopped.\n' >&2
        exit 1
    fi
fi
export PYTHONDONTWRITEBYTECODE=1
export PYTHONUNBUFFERED=1
shopt -s expand_aliases
export PATH="$PATH:$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin"

set -e -o pipefail
stage="checking prerequisites"
trap 'status=$?; printf "Release failed while %s (exit %s). Any completed PyPI upload remains published.\n" "$stage" "$status" >&2; exit "$status"' ERR
for required in uv git ezupdate; do
    if ! command -v "$required" >/dev/null 2>&1; then
        printf 'Required command not found: %s\n' "$required" >&2
        exit 1
    fi
done

stage="preparing, building, or uploading the release"
with_token=()
if [[ -z "${UV_PUBLISH_TOKEN:-}" ]] && command -v ep >/dev/null 2>&1; then
    with_token=(ep run pypi --)     # only this stage gets the token
fi
"${with_token[@]}" uv run --no-project --python '>=3.14' "$csd/scripts/publish.py" "$@"

stage="reading the released version (PyPI upload already completed)"
ver="$(uv version --short)"
stage="staging release changes (PyPI upload already completed)"
git add -A
stage="committing release changes (PyPI upload already completed)"
git commit -m "$ver"
stage="pushing origin/main (PyPI upload already completed)"
git push origin main

stage="upgrading the local installation (PyPI upload already completed)"
for _ in 1 2 3; do
    ezupdate
done

stage="reporting distribution and installed versions (PyPI upload already completed)"

distfiles="$(ls "$csd/dist" 2>/dev/null | tr '\n' ',' | sed 's/,$//' | sed 's/,/, /g')"
printf 'Distribution: %s (%s)\n' "$ver" "$distfiles"

eval "$(uv pip show ez 2>/dev/null | awk -F': ' '
  /^Name:/ { name = $2 }
  /^Version:/ { version = $2 }
  /^Location:/ { location = $2 }
  END {
    print "location=\"" location "\""
    print "package=\"" name " " version "\""
  }
')"
printf 'Local: %s (%s)\n' "$package" "$location"

printf 'Done.\n'
