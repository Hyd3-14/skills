---
name: lean-pr
description: Write a pull request body that a reader who has not seen the code can grasp in one minute. Use when creating or updating a PR, or drafting or fixing a PR body. Built on Matt Pocock's pr skill (the Summary is a visual, Evidence is Before/After, Merge Danger is Door and Blast Radius), plus two additions: an ELI5 opening, and "when the repository has a PR template, its headings and order win". Opening the PR itself (push, merge, labels) is out of scope and follows each repository's own procedure.
---

# lean-pr

This skill covers only how the PR body is written. Keep the body short enough that a reader who has not read the code can grasp the change in one minute.

The base is the `pr` skill in [mattpocock/skills](https://github.com/mattpocock/skills) (`skills/engineering/pr/SKILL.md`). The template-first rule is a deliberate difference: upstream leaves that question to each repository's agent docs; this skill fixes it as "the template wins".

## Check before you write

Before writing a body, check the target repository for:

1. Its PR template (`.github/pull_request_template.md`, `.github/PULL_REQUEST_TEMPLATE/`, or wherever the repository keeps it)
2. The PR rules in `CONTRIBUTING.md`
3. The repository's `AGENTS.md` and any repository-local writing skill

Where the repository's rules and this skill disagree, the repository wins. Do not write from this skill's shape alone without checking.

## Precedence

- When a template exists, its headings and order win. This skill governs only how each section is written inside. Do not add new headings.
- When no template exists, use the fallback shape below.
- With a template, the ELI5 does not get its own heading: it becomes the first paragraph of the template's top summary-like section. When the template has no such section, put it as a paragraph at the very top of the body.

## Fallback defaults when the repository has no rules

Only while the repository has neither a template nor writing rules:

- **Title**: Conventional Commits form (`<type>(<scope>): <summary>`), the summary in the repository's working language. Keep official spellings for product names, APIs, and identifiers, and do not append issue numbers such as `(#123)`.
- **Body**: the fallback shape below.

## The fallback shape

1. **ELI5**: the change and its effect in plain words, at most three lines, for a reader who has not seen the code. Put the purpose and the issue link in one line at the end of this section.
2. **Summary**: the visual is the body, not prose. Pick exactly one of the six forms below.
3. **Evidence**: Before / After (see the Evidence section).
4. **Merge Danger**: always write Door and Blast Radius (see the Merge Danger section). Never drop this section, even when it is short.
5. **Artifact line**: the Artifact decision line (see “The Artifact decision line” below), at the end of the body. Never dropped, even in small PRs; when no artifact is attached, the line carries the reason code.

Small PRs may drop sections (ELI5 and Evidence only, for example). A one-line change or a single-fact PR does not need a diagram. The Artifact line is the exception: it stays.

## Summary: pick one of six forms

Pick the one form that carries the point of the change. Do not line several up. Put a short explanation next to the visual, and do not repeat in prose what the visual already shows. Bullets carry only what the visual cannot: reasons, constraints, and what was left out of scope.

- Logic or algorithm change: pseudocode
- Runtime flow change: a call tree
- UI structure change: a component tree
- File responsibilities or a large refactor: a shallow file tree
- Interaction between components or data flow: Mermaid
- A change next to an existing shape: a tidied diff

A change that involves a comparison, a staged flow, several files or layers, or a breakdown of state is never prose-only.

### Trees and diffs

Write file trees, component trees, and call trees as `diff` blocks, with the hierarchy drawn in branch glyphs (`├──`, `└──`, `│`) — never as a flat list of paths. GitHub highlights a leading `+` green and a leading `-` red, so the sign carries the direction and the numbers carry the detail: a double encoding.

- The leading sign states the direction of that file's change: `+` for additions only, `-` for deletions only, a leading space for both.
- A new file is also `+`, and its trailing comment says so explicitly (for example `# +49 新規` in a Japanese repository, `# +49 new file` in an English one) so it is not confused with an additions-only edit. A deleted file is `-` and its comment says `削除` / `deleted` likewise.
- Every file row carries both its line counts and a short summary in the trailing `#` comment — both are required. A one-sided change may write only the non-zero side (`# +49 new file. The canonical template`); a two-sided change writes both (`# +40 -2 Rules for opening PRs`).
- Align the `#` comments in one shared column across the whole tree: the column is the longest file row (sign + branch glyphs + file name, counted in characters) plus two spaces, so even the longest row keeps two spaces before its `#`. A row is an outlier when removing it would shrink that maximum by 20 or more characters; outlier rows are excluded, the column is recomputed without them (repeating the test), and an outlier row itself carries just two spaces before its `#`. Directory rows take no part in the column. Exact alignment is not hand work: the checker’s `--fix` mode rewrites the body into alignment, so write the rows roughly and let the tool align them.
- The summary states that file's role or what changed in it, in a few words. A comment with counts only, or with only the new/deleted marker, does not satisfy the rule.
- Directory rows follow the same sign rule (existing directory: space, new: `+`, deleted: `-`) and carry no counts.
- Keep only the files, functions, states, and boundaries that matter. Prune unrelated surroundings instead of listing everything.

Canonical example:

```diff
 .github/
+├── PULL_REQUEST_TEMPLATE/
+│   └── default.md            # +49 new file. The canonical template (same content as the auto-loaded one)
+├── pull_request_template.md  # +49 new file. Same as above
+├── labels.yml                # +34 new file. Declarations for the review:* and agent:* labels
+├── repo-baseline.yml         # +14 new file. Adoption scope (profile: base, minimal baseline only)
 └── workflows/
+    └── pr-body-check.yml     # +31 new file. Checks the PR body for the required headings
+AGENTS.md                     # +1 -0 Rules for opening PRs
```

### Verify the tree mechanically

The notation above is mechanical enough to check against the real diff, and it should be checked by a machine, not by memory: a bundled script, `scripts/check-pr-tree.mjs` (Node.js, no dependencies), compares the tree in a PR body with the PR's changed-file list and fails on a missing `diff` block, a file missing from or extra in the tree, a wrong leading sign, counts that disagree with the diff, a file row whose comment has counts but no summary, a `#` comment that does not start at the tree’s shared column, a missing new/deleted marker, or counts on a directory row. With `--fix` it first rewrites the body file in place, aligning every tree’s `#` column, and then runs the same checks.

```bash
# Local, against a git range
node scripts/check-pr-tree.mjs --body pr-body.md --git-diff origin/main...HEAD

# Against the GitHub API file list
gh api repos/<owner>/<repo>/pulls/<number>/files --paginate \
  | jq -s 'add' > files.json
node scripts/check-pr-tree.mjs --body pr-body.md --files files.json
```

Directory signs need to know which directories already exist; pass `--base-dirs <file>` (the base tree's directories, one per line with a trailing slash), or use `--git-diff`, which derives them from the range's base ref. Without base information the directory sign check is skipped, never guessed.

A body containing `<!-- pr-tree: skip -->` is exempt, for the typo-only and wording-only PRs where a template allows omitting the tree. The exemption is printed, never silent.

The checker also verifies two things beyond the tree, and the skip marker exempts neither. The body must carry exactly one Artifact decision line (next section). And it checks the body's level-2 headings: when the repository has a PR template — passed with `--template`, or auto-detected at `.github/pull_request_template.md` or `.github/PULL_REQUEST_TEMPLATE/default.md` — every `## ` heading of the template must appear in the body, in the template's order. Without a template, the fallback minimum is `## ELI5` followed by `## Evidence`. Headings outside the expectation are warnings, not failures; `--no-headings` turns this check off.

### The Artifact decision line

End the body with exactly one line recording whether an HTML summary artifact (GitHub PR / Issue Artifacts) is attached:

- Attached: `Artifact: [name](URL)`. Add ` (preview-not-enabled)` when the artifact had to be placed on the linked issue because the reader has not enabled PR Artifacts.
- Not attached: `Artifact: none (small-single-fact)` for a one-line change or a single fact, or `Artifact: none (body-suffices)` when the body and the diff close the matter.

Never omit the line silently: not attaching an artifact is a decision, and the line is its record.

In CI, run the checker on `pull_request` events of types `opened`, `edited`, and `synchronize` (`edited` matters: body fixes are edits). Check this skill out at a pinned ref alongside the target repository, feed the script the PR body from the event payload and the file list from the API, and let a mismatch fail the check.

## Evidence

Write Before / After: the state or output before the change, and the state or output after it, side by side. "Tests pass" alone is a claim, not evidence; show what was run and what it produced, or the screenshot, measurement, or log that changed.

When the repository's template has a dedicated section for screen changes (for example `## 画面の変更`), the before/after screenshots of the screen go in that section, not in Evidence; Evidence then covers behavior, output, and measurements. A change that does not touch the screen fills that section with a single line saying so — never leave it blank.

## Merge Danger

- **Door**: is this change a one-way door (cannot be undone by a revert: data deletion or migration, an external send, a production or secret change) or a two-way door (a revert restores the previous state)? Say which, and why.
- **Blast Radius**: who and what the merge can affect — the readers, features, and processes in range, stated in one or two lines.

## Sources

- [mattpocock/skills](https://github.com/mattpocock/skills) — the base `pr` skill: Summary as a visual, Evidence as Before/After, Merge Danger as Door and Blast Radius.
