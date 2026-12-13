#!/bin/sh
# Fixture tests for check-pr-tree.mjs. Each case states the expected exit code.
set -u
cd "$(dirname "$0")"
SCRIPT="../check-pr-tree.mjs"
fail=0

expect() {
  want="$1"; shift
  desc="$1"; shift
  out=$(node "$SCRIPT" "$@" 2>&1)
  got=$?
  if [ "$got" -eq "$want" ]; then
    echo "ok   ($desc)"
  else
    echo "FAIL ($desc): exit=$got want=$want"
    echo "$out" | sed 's/^/     /'
    fail=1
  fi
}

# The fixed PR body passes against its real diff.
expect 0 "a corrected real body passes" --body fixture-pass.md --files files-pass.json
# The original PR body (plain fence, no leading +, counts outside a comment) fails.
expect 1 "the original real body fails" --body fixture-fail.md --files files-pass.json
# The canonical example from the skill passes.
expect 0 "the canonical example passes" --body fixture-example.md --files files-example.json

# Counts with no summary fail.
sed 's/# +37 -219.*/# +37 -219/' fixture-pass.md > /tmp/check-pr-tree-no-summary.md
expect 1 "counts without a summary fails" --body /tmp/check-pr-tree-no-summary.md --files files-pass.json

# Counts with only the new-file marker and no summary fail.
sed 's/# +117 新規。.*/# +117 新規。/' fixture-pass.md > /tmp/check-pr-tree-marker-only.md
expect 1 "marker without a summary fails" --body /tmp/check-pr-tree-marker-only.md --files files-pass.json

# A wrong count fails.
sed 's/+37/+38/' fixture-pass.md > /tmp/check-pr-tree-wrong-count.md
expect 1 "wrong count fails" --body /tmp/check-pr-tree-wrong-count.md --files files-pass.json

# A missing file fails.
sed '/writing-details/d' fixture-pass.md > /tmp/check-pr-tree-missing.md
expect 1 "missing file fails" --body /tmp/check-pr-tree-missing.md --files files-pass.json

# A wrong leading sign fails (additions-only file with a blank sign).
sed 's/^+        └──/         └──/' fixture-pass.md > /tmp/check-pr-tree-wrong-sign.md
expect 1 "wrong sign fails" --body /tmp/check-pr-tree-wrong-sign.md --files files-pass.json

# A misaligned '#' comment column fails.
sed '/README\.md/s/ #/  #/' fixture-pass.md > /tmp/check-pr-tree-misaligned.md
expect 1 "misaligned comment column fails" --body /tmp/check-pr-tree-misaligned.md --files files-pass.json

# --fix rewrites the misaligned body back to the aligned fixture and passes.
cp /tmp/check-pr-tree-misaligned.md /tmp/check-pr-tree-fix.md
expect 0 "--fix aligns the comment column" --fix --body /tmp/check-pr-tree-fix.md --files files-pass.json
if cmp -s /tmp/check-pr-tree-fix.md fixture-pass.md; then
  echo "ok   (--fix output matches the aligned fixture)"
else
  echo "FAIL (--fix output differs from the aligned fixture)"
  fail=1
fi

# A row far longer than the rest is an outlier: it is excluded from the
# shared column and passes with just two spaces before its '#'.
expect 0 "outlier row passes" --body fixture-outlier.md --files files-outlier.json

# The skip marker exempts the body.
printf '<!-- pr-tree: skip -->\n' > /tmp/check-pr-tree-skip.md
expect 0 "skip marker passes" --body /tmp/check-pr-tree-skip.md --files files-pass.json

exit $fail
