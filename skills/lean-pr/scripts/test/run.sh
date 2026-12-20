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
expect 0 "a corrected real body passes" --body fixture-pass.md --files files-pass.json --template template-fixture.md --template template-fixture.md
# The original PR body (plain fence, no leading +, counts outside a comment) fails.
expect 1 "the original real body fails" --body fixture-fail.md --files files-pass.json --template template-fixture.md
# The canonical example from the skill passes.
expect 0 "the canonical example passes" --body fixture-example.md --files files-example.json --template template-fixture.md

# Counts with no summary fail.
sed 's/# +37 -219.*/# +37 -219/' fixture-pass.md > /tmp/check-pr-tree-no-summary.md
expect 1 "counts without a summary fails" --body /tmp/check-pr-tree-no-summary.md --files files-pass.json --template template-fixture.md

# Counts with only the new-file marker and no summary fail.
sed 's/# +117 新規。.*/# +117 新規。/' fixture-pass.md > /tmp/check-pr-tree-marker-only.md
expect 1 "marker without a summary fails" --body /tmp/check-pr-tree-marker-only.md --files files-pass.json --template template-fixture.md

# A wrong count fails.
sed 's/+37/+38/' fixture-pass.md > /tmp/check-pr-tree-wrong-count.md
expect 1 "wrong count fails" --body /tmp/check-pr-tree-wrong-count.md --files files-pass.json --template template-fixture.md

# A missing file fails.
sed '/writing-details/d' fixture-pass.md > /tmp/check-pr-tree-missing.md
expect 1 "missing file fails" --body /tmp/check-pr-tree-missing.md --files files-pass.json --template template-fixture.md

# A wrong leading sign fails (additions-only file with a blank sign).
sed 's/^+        └──/         └──/' fixture-pass.md > /tmp/check-pr-tree-wrong-sign.md
expect 1 "wrong sign fails" --body /tmp/check-pr-tree-wrong-sign.md --files files-pass.json --template template-fixture.md

# A misaligned '#' comment column fails.
sed '/README\.md/s/ #/  #/' fixture-pass.md > /tmp/check-pr-tree-misaligned.md
expect 1 "misaligned comment column fails" --body /tmp/check-pr-tree-misaligned.md --files files-pass.json --template template-fixture.md

# --fix rewrites the misaligned body back to the aligned fixture and passes.
cp /tmp/check-pr-tree-misaligned.md /tmp/check-pr-tree-fix.md
expect 0 "--fix aligns the comment column" --fix --body /tmp/check-pr-tree-fix.md --files files-pass.json --template template-fixture.md
if cmp -s /tmp/check-pr-tree-fix.md fixture-pass.md; then
  echo "ok   (--fix output matches the aligned fixture)"
else
  echo "FAIL (--fix output differs from the aligned fixture)"
  fail=1
fi

# A row far longer than the rest is an outlier: it is excluded from the
# shared column and passes with just two spaces before its '#'.
expect 0 "outlier row passes" --body fixture-outlier.md --files files-outlier.json --template template-fixture.md

# The skip marker exempts the tree, but not the Artifact decision line.
printf '## 変更点\n\n<!-- pr-tree: skip -->\nArtifact: none (small-single-fact)\n' > /tmp/check-pr-tree-skip.md
expect 0 "skip marker with an artifact line passes" --body /tmp/check-pr-tree-skip.md --files files-pass.json --template template-fixture.md --template template-fixture.md

# A missing Artifact decision line fails.
sed '/^Artifact:/d' fixture-pass.md > /tmp/check-pr-tree-no-artifact.md
expect 1 "missing artifact line fails" --body /tmp/check-pr-tree-no-artifact.md --files files-pass.json --template template-fixture.md

# An unknown reason code fails.
sed 's/(body-suffices)/(not-a-code)/' fixture-pass.md > /tmp/check-pr-tree-bad-code.md
expect 1 "unknown artifact reason code fails" --body /tmp/check-pr-tree-bad-code.md --files files-pass.json --template template-fixture.md

# Declaring an artifact without a link fails.
sed 's/^Artifact:.*/Artifact: yes/' fixture-pass.md > /tmp/check-pr-tree-artifact-no-link.md
expect 1 "artifact without a link fails" --body /tmp/check-pr-tree-artifact-no-link.md --files files-pass.json --template template-fixture.md

# A skip marker without an Artifact decision line fails.
printf '## 変更点\n\n<!-- pr-tree: skip -->\n' > /tmp/check-pr-tree-skip-no-artifact.md
expect 1 "skip marker without an artifact line fails" --body /tmp/check-pr-tree-skip-no-artifact.md --files files-pass.json --template template-fixture.md --template template-fixture.md

# Heading checks: with no template, the fallback pair (ELI5, Evidence) is required.
printf '## ELI5\n\n## Evidence\n\n<!-- pr-tree: skip -->\nArtifact: none (body-suffices)\n' > /tmp/check-pr-tree-headings-fallback.md
expect 0 "fallback headings pass" --body /tmp/check-pr-tree-headings-fallback.md --files files-pass.json

printf '## ELI5\n\n<!-- pr-tree: skip -->\nArtifact: none (body-suffices)\n' > /tmp/check-pr-tree-headings-missing.md
expect 1 "missing fallback heading fails" --body /tmp/check-pr-tree-headings-missing.md --files files-pass.json

# Heading checks: a template's headings are all required, in order.
printf '## 検証結果\n\n## 変更点\n\n<!-- pr-tree: skip -->\nArtifact: none (body-suffices)\n' > /tmp/check-pr-tree-headings-order.md
expect 1 "template headings out of order fails" --body /tmp/check-pr-tree-headings-order.md --files files-pass.json --template template-two-headings.md

printf '## 変更点\n\n## 検証結果\n\n<!-- pr-tree: skip -->\nArtifact: none (body-suffices)\n' > /tmp/check-pr-tree-headings-template.md
expect 0 "template headings in order passes" --body /tmp/check-pr-tree-headings-template.md --files files-pass.json --template template-two-headings.md

exit $fail
