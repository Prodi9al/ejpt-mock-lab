#!/usr/bin/env bash
set -euo pipefail

# Build the tester pack: the four documents a tester needs, and nothing else.
# The pack deliberately contains no server addresses, credentials, seeds, or flags.

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OUT="${1:-${REPO_DIR}/../ejpt-mock-lab-tester-pack.zip}"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

mkdir -p "${WORK}/docs"
cp "${REPO_DIR}/docs/TESTER-README.md" "${WORK}/README.md"
cp "${REPO_DIR}/ejpt_mock_questions.md"   "${WORK}/docs/QUESTION-SHEET.md"
cp "${REPO_DIR}/docs/SOLVE-PATH.md"        "${WORK}/docs/SOLVE-PATH.md"
cp "${REPO_DIR}/docs/STUDENT-HANDOUT.md"   "${WORK}/docs/STUDENT-HANDOUT.md"

# Leak scan: no host addresses, passwords, Tailscale keys, or real flags.
if grep -rniE "1q2w3e4r5t6y|100\.104\.198\.95|tskey-|EJPT\{[0-9a-f]{8,}" "$WORK"; then
    echo "error: tester pack contains server details or flags" >&2
    exit 1
fi

rm -f "$OUT"
( cd "$WORK" && zip -q -r "$OUT" README.md docs )
echo "wrote $OUT"
unzip -l "$OUT"
