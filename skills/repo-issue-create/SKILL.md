---
name: repo-issue-create
description: Create GitHub Issues through a wrapper script instead of raw `gh issue create`, for any repository whose Issue Forms live in `.github/ISSUE_TEMPLATE/`. The wrapper builds the body from the matching form's fields, requires an Issue Type, a Blocked-by declaration, and an Artifact decision, sets them all in one run, and verifies by reading back. Also provides `set` for fixing metadata on existing issues and a read-only `audit` that lists open issues missing a Type or whose dependency note is not reflected in native Blocked-by. Use whenever creating, fixing, or sweeping issues in a form-based repository.
---

# repo-issue-create

`gh issue create` alone leaves three gaps, and they fail silently:

- **No Issue Type.** Types cannot be set at creation time from the CLI; the follow-up PATCH is a separate step that gets forgotten.
- **No native dependencies.** A body can *say* "blocked by #12" while the native Blocked-by relationship — the one GitHub actually renders and computes on — is never set.
- **No form shape.** Nothing checks the body against the repository's Issue Form: headings drift, required fields end up empty, and every agent invents its own layout.

The bundled script, `scripts/repo_issue.py`, closes all three for any repository that keeps Issue Forms in `.github/ISSUE_TEMPLATE/`. It is deliberately thin: everything repository-specific is read from the repository itself at run time.

## The script

Python 3, no dependencies beyond the GitHub CLI (`gh`, authenticated).

```bash
python3 scripts/repo_issue.py --repo <owner>/<name> <command> ...
```

### create

```bash
python3 scripts/repo_issue.py --repo <owner>/<name> create \
  --title "<title, no type prefix>" \
  --type <Issue Type> \
  --field problem="<text>" --field acceptance="<text>" \
  --artifact <yes|no:code> \
  --blocked-by <numbers|none:code> \
  [--form <file.yml>] [--values <file.json>] \
  [--status <suffix>] [--priority <option>] \
  [--label <label>]... [--milestone <name>] [--assignee <user>]... \
  [--dry-run]
```

What happens, in order:

1. **Validation, before anything exists.** `--type` is checked against the repository's Issue Types (`GET /repos/{owner}/{repo}/issue-types`). `--status` is checked against the repository's `status:` labels; `--priority` against the owner organization's Issue field named "Priority". Passing `--status` or `--priority` for a repository that does not define them is an error — the wrapper never silently drops metadata.
2. **Body assembly.** The form matching `--type` is fetched from `.github/ISSUE_TEMPLATE/` (its top-level `type:` field wins; the file name is the fallback) and the body is assembled in form order: a `### <label>` heading per field, `_No response_` for empty optional fields — the same shape the web form produces. Field values come from `--field <id>=<text>` (repeatable) and `--values <file.json>` (a JSON object mapping field ids to text; `--field` wins). A required field with no value aborts before creation.
3. **Decision lines.** Two lines are appended to the body: the Artifact decision and the Blocked-by declaration (see below). They make "considered and skipped, with a reason" distinguishable from "never considered".
4. **Create, set, verify.** The issue is created, then Type is PATCHed, Priority set, Blocked-by dependencies added, and the issue is read back. Every set field is compared; any mismatch exits non-zero and the run must not be reported as done.

`--dry-run` prints the assembled body and the gh calls that would run, and creates nothing. Use it to check a form's shape in a new repository.

### The two mandatory declarations

- **`--artifact`**: `yes`, or `no:<code>` where the code is one of `small-single-fact`, `body-suffices` — the same codes the lean-pr skill uses for its Artifact line. "Yes" records the decision in the body; attaching the artifact itself is the github-issue-artifacts skill's job.
- **`--blocked-by`**: comma-separated issue numbers, or `none:independent`. If the blocking work has no issue yet, create that issue first; do not hide it behind a reason code.

### set

```bash
python3 scripts/repo_issue.py --repo <owner>/<name> set <number> \
  [--type <Issue Type>] [--blocked-by <numbers>] \
  [--status <suffix>] [--priority <option>]
```

Applies any combination of the four to an existing issue and verifies by reading back. Dependencies are add-only — `set` never removes one — and re-running with the same values is safe.

### audit

```bash
python3 scripts/repo_issue.py --repo <owner>/<name> audit
```

Read-only. Lists open issues that have no Type, and issues whose dependency note (the form field with id `dependency_note`) names issue numbers that are not set as native Blocked-by. Exits 1 when anything is found, 0 when clean. Run it after filing several issues, and periodically as a sweep.

## Rules

- **Never file with raw `gh issue create` in a form-based repository.** The wrapper exists because the manual follow-up steps are exactly the ones that get skipped.
- **Validation happens before creation.** If the script errors, fix the inputs; do not create the issue by hand and patch it up afterwards.
- **A non-zero exit means "not filed".** The read-back is part of the operation. Report success only after it passes.
- **Repository rules still win.** Body language, title conventions, and which Type to choose come from the repository's own docs and forms; this skill governs only the mechanics of filing.

## Tests

`scripts/test_repo_issue.py` exercises argument parsing, the form parser, body assembly, and all three commands against a fake `gh` (no network):

```bash
cd scripts && python3 -m unittest test_repo_issue
```
