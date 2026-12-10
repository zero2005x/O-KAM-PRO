#!/bin/sh
#
# install.sh — install the pre-commit secret check into this clone.
#
#     hooks/install.sh
#
# Equivalent one-liner, if you prefer to do it by hand:
#
#     git config core.hooksPath hooks
#
# This script exists because the one-liner is not quite enough. Git **silently
# ignores** a hook that is not executable — it prints a one-line "hint" and
# commits anyway — so an install that only sets `core.hooksPath` can leave the
# check not running while looking installed. That is the exact shape of failure
# this repository keeps having to fix, so the install verifies itself:
#
#   1. make hooks/pre-commit executable (the mode is tracked by git, so a fresh
#      clone already has it; this repairs a checkout that lost it)
#   2. point this clone's hooks directory at hooks/
#   3. run the scanner's self-test, so "installed" means "it ran"
#   4. report what a commit will do
#
set -u

root=$(git rev-parse --show-toplevel 2>/dev/null) || {
    echo "install.sh: not inside a git repository" >&2
    exit 1
}
cd "$root" || exit 1

if [ ! -f hooks/pre-commit ]; then
    echo "install.sh: hooks/pre-commit is missing" >&2
    exit 1
fi

chmod +x hooks/pre-commit || exit 1
chmod +x tools/secret-scan/okam-secret-scan.py 2>/dev/null || true
git config core.hooksPath hooks || exit 1

echo "install.sh: core.hooksPath = $(git config core.hooksPath)"
echo "install.sh: hooks/pre-commit = $(test -x hooks/pre-commit && echo executable || echo 'NOT executable')"
echo

if ! python3 tools/secret-scan/okam-secret-scan.py --self-test; then
    echo "install.sh: the self-test failed; the hook is installed but needs attention." >&2
    exit 1
fi

echo
echo "install.sh: done. Your next 'git commit' scans the staged content."
echo "install.sh: exceptions live in tools/secret-scan/okam-secret-allowlist.json;"
echo "install.sh: see tools/secret-scan/README.md for the escape hatch (budgeted + logged)."
