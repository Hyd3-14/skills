#!/usr/bin/env python3
"""Generic GitHub Issue creation wrapper: form-shaped bodies, metadata in one run.

`gh issue create` alone cannot set an Issue Type, cannot set native
Blocked-by dependencies, and happily accepts a body that ignores the
repository's Issue Form headings. This wrapper closes those gaps for any
repository whose Issue Forms live in `.github/ISSUE_TEMPLATE/`:

- create: builds the body from the matching form's fields (headings in
  form order, required fields validated before anything is created),
  appends the Artifact and Blocked-by decision lines, creates the issue,
  then sets Type / Blocked-by / Status / Priority and reads everything
  back. Any mismatch exits non-zero.
- set: applies Type / Blocked-by / Status / Priority to an existing
  issue and reads back. Add-only for dependencies; idempotent.
- audit: read-only. Lists open issues with no Type, and issues whose
  dependency note names issue numbers that are not set as native
  Blocked-by dependencies.

Repository-specific metadata is only used when the repository actually
has it: `--status` is validated against the repository's `status:`
labels, and `--priority` against the owner organization's Issue field
named "Priority". Passing either for a repository that does not define
it is an error, raised before any issue is created.

`--dry-run` on create prints the assembled body and the gh calls that
would run, and creates nothing.
"""

import argparse
import base64
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

# Artifact decision codes, shared with the lean-pr skill: an issue that
# gets no HTML artifact still records why, in its body's last lines.
ARTIFACT_SKIP_CODES = ["small-single-fact", "body-suffices"]
# "No dependencies" is declared with a reason code, so a missing
# Blocked-by setting and a deliberate "none" stay distinguishable.
BLOCKED_BY_SKIP_CODES = ["independent"]

# Fallback form lookup by file name, used when a form has no top-level
# `type:` field. The form's own `type:` wins whenever it exists.
FILENAME_TYPE_HINTS = {
    "bug": "Bug",
    "bug_report": "Bug",
    "feature": "Feature",
    "chore": "Chore",
    "documentation": "Documentation",
    "test": "Test",
    "security": "Security",
}


def parse_artifact(value):
    """Validate --artifact: 'yes' or 'no:<reason code>'."""
    if value == "yes":
        return ("yes", None)
    if value.startswith("no:"):
        code = value[len("no:"):]
        if code in ARTIFACT_SKIP_CODES:
            return ("no", code)
    raise argparse.ArgumentTypeError(
        f"--artifact must be 'yes' or 'no:<code>' "
        f"(codes: {', '.join(ARTIFACT_SKIP_CODES)}): {value!r}"
    )


def artifact_footer(artifact):
    decision, code = artifact
    if decision == "yes":
        return "Artifact: yes"
    return f"Artifact: none ({code})"


def parse_blocked_by(value):
    """Validate --blocked-by: comma-separated numbers or 'none:<code>'."""
    if value.startswith("none:"):
        code = value[len("none:"):]
        if code in BLOCKED_BY_SKIP_CODES:
            return ("none", code)
        raise argparse.ArgumentTypeError(
            f"--blocked-by reason code must be one of "
            f"{', '.join(BLOCKED_BY_SKIP_CODES)}: {value!r}"
        )
    numbers = []
    for part in value.split(","):
        part = part.strip().lstrip("#")
        if not part.isdigit() or int(part) <= 0:
            raise argparse.ArgumentTypeError(
                f"--blocked-by must be comma-separated issue numbers or "
                f"'none:<code>': {value!r}"
            )
        numbers.append(int(part))
    return ("list", numbers)


def blocked_by_footer(blocked_by):
    kind, payload = blocked_by
    if kind == "none":
        return f"Blocked-by: none ({payload})"
    return "Blocked-by: " + ", ".join(f"#{n}" for n in payload)


class Gh:
    """Thin subprocess wrapper around the gh CLI.

    Every GitHub call in this script goes through `run`, so tests can
    substitute a fake and exercise create/set/audit without a network.
    """

    def run(self, cmd, check=True):
        p = subprocess.run(cmd, capture_output=True, text=True)
        if check and p.returncode != 0:
            raise RuntimeError(
                f"command failed: {' '.join(cmd)}\n{p.stdout}\n{p.stderr}"
            )
        return p.stdout.strip()

    def api(self, path, *extra):
        return self.run(["gh", "api", path, *extra])

    def api_json(self, path, *extra):
        return json.loads(self.api(path, *extra))


# ---------------------------------------------------------------- forms

def _scalar(raw):
    raw = raw.strip()
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'":
        return raw[1:-1]
    return raw


def parse_form(text):
    """Parse the subset of Issue Form YAML this wrapper needs.

    Returns {"type": <top-level type or None>, "fields": [...]} where
    each field is {"kind", "id", "label", "required"}. This is a
    targeted parser, not a YAML implementation: it understands the
    indentation shape GitHub Issue Forms use (body items at two spaces,
    their keys at four, nested keys at six) and ignores everything
    else, including block scalars, whose content sits deeper still.
    """
    form = {"type": None, "fields": []}
    field = None
    section = None
    in_body = False
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        stripped = line.strip()
        if indent == 0:
            in_body = stripped.startswith("body:")
            section = None
            if stripped.startswith("type:"):
                form["type"] = _scalar(stripped[len("type:"):])
            continue
        if not in_body:
            continue
        if indent == 2 and stripped.startswith("- "):
            field = {"kind": _scalar(stripped[2:].split(":", 1)[1])
                     if ":" in stripped[2:] else "",
                     "id": None, "label": None, "required": False}
            form["fields"].append(field)
            section = None
            continue
        if field is None:
            continue
        if indent == 4:
            if stripped.startswith("id:"):
                field["id"] = _scalar(stripped[len("id:"):])
            section = stripped.rstrip(":") if stripped.endswith(":") else None
            continue
        if indent == 6 and section == "attributes" and stripped.startswith("label:"):
            field["label"] = _scalar(stripped[len("label:"):])
        elif indent == 6 and section == "validations" and stripped.startswith("required:"):
            field["required"] = _scalar(stripped[len("required:"):]).lower() == "true"
    return form


def load_forms(gh, repo):
    """Fetch and parse every Issue Form of the repository via gh api."""
    entries = gh.api_json(f"repos/{repo}/contents/.github/ISSUE_TEMPLATE")
    forms = {}
    for entry in entries:
        name = entry.get("name", "")
        if entry.get("type") != "file" or not name.endswith((".yml", ".yaml")):
            continue
        if name == "config.yml":
            continue
        data = gh.api_json(f"repos/{repo}/contents/.github/ISSUE_TEMPLATE/{name}")
        text = base64.b64decode(data["content"]).decode("utf-8")
        form = parse_form(text)
        form["file"] = name
        forms[name] = form
    return forms


def select_form(forms, type_name, form_file=None):
    """Pick the form for an Issue Type.

    An explicit file wins; otherwise the form whose top-level `type:`
    matches, then the file-name hint table.
    """
    if form_file:
        if form_file not in forms:
            raise RuntimeError(
                f"form not found: {form_file} (available: {', '.join(sorted(forms))})"
            )
        return forms[form_file]
    for form in forms.values():
        if form["type"] and form["type"].lower() == type_name.lower():
            return form
    for name, form in forms.items():
        hint = FILENAME_TYPE_HINTS.get(Path(name).stem)
        if hint and hint.lower() == type_name.lower():
            return form
    available = sorted(
        {f["type"] or Path(n).stem for n, f in forms.items()}
    )
    raise RuntimeError(
        f"no Issue Form matches type {type_name!r} "
        f"(forms: {', '.join(available)}); pass --form to choose one"
    )


def assemble_body(form, values, artifact, blocked_by):
    """Build the issue body from form fields, in form order.

    Mirrors what the web form produces: a `### <label>` heading per
    field, `_No response_` for empty optional fields. Required fields
    with no value are an error, raised before anything is created.
    """
    parts = []
    missing = []
    for field in form["fields"]:
        if field["kind"] == "markdown" or not field["id"]:
            continue
        label = field["label"] or field["id"]
        value = (values.get(field["id"]) or "").strip()
        if not value:
            if field["required"]:
                missing.append(field["id"])
                continue
            value = "_No response_"
        parts.append(f"### {label}\n\n{value}")
    if missing:
        raise RuntimeError(
            f"required form fields have no value: {', '.join(missing)} "
            f"(pass them with --field <id>=<text> or --values <file.json>)"
        )
    body = "\n\n".join(parts)
    return (
        body.rstrip()
        + "\n\n" + artifact_footer(artifact)
        + "\n" + blocked_by_footer(blocked_by) + "\n"
    )


# ------------------------------------------------------------ repo data

def repo_issue_types(gh, repo):
    try:
        types = gh.api_json(f"repos/{repo}/issue-types")
    except RuntimeError:
        return []
    return [t["name"] for t in types if t.get("is_enabled", True)]


def repo_labels(gh, repo):
    data = gh.api_json(f"repos/{repo}/labels?per_page=100")
    return [label["name"] for label in data]


def status_label_for(gh, repo, status):
    """Resolve a --status value to the repository's exact label name.

    Returns None when the repository defines no `status:` labels at
    all; raises when it defines some but not the requested one.
    """
    labels = [n for n in repo_labels(gh, repo) if n.startswith("status:")]
    if not labels:
        return None
    for name in labels:
        if name[len("status:"):].strip() == status:
            return name
    raise RuntimeError(
        f"status {status!r} is not one of this repository's status labels: "
        f"{', '.join(labels)}"
    )


def priority_field(gh, owner):
    """The owner's Issue field named "Priority", or None.

    Issue fields exist on organizations only. A user owner, or an
    organization without the field, yields None.
    """
    account = gh.api_json(f"users/{owner}")
    if account.get("type") != "Organization":
        return None
    query = (
        'query { organization(login: "%s") { issueFields(first: 20) { nodes {'
        " __typename"
        " ... on IssueFieldSingleSelect { id name options { id name } }"
        " } } } }" % owner
    )
    data = json.loads(gh.run(["gh", "api", "graphql", "-f", f"query={query}"]))
    for node in data["data"]["organization"]["issueFields"]["nodes"]:
        if node.get("name") == "Priority":
            options = {o["name"]: o["id"] for o in node["options"]}
            return node["id"], options
    return None


def get_issue(gh, repo, number):
    return gh.api_json(f"repos/{repo}/issues/{number}")


def set_type(gh, repo, number, type_name):
    out = gh.api(
        f"repos/{repo}/issues/{number}",
        "--method", "PATCH", "-f", f"type={type_name}", "--jq", ".type.name",
    )
    if out != type_name:
        raise RuntimeError(f"#{number}: setting Type failed: got {out!r}")


def set_priority(gh, owner, issue, priority_name):
    resolved = priority_field(gh, owner)
    if resolved is None:
        raise RuntimeError(
            "this repository's owner has no Issue field named 'Priority'"
        )
    field_id, options = resolved
    if priority_name not in options:
        raise RuntimeError(
            f"Priority has no option {priority_name!r} "
            f"(options: {', '.join(sorted(options))})"
        )
    mutation = (
        "mutation { setIssueFieldValue(input: {issueId: \"%s\", "
        "issueFields: [{fieldId: \"%s\", singleSelectOptionId: \"%s\"}]}) "
        "{ issue { number } } }"
        % (issue["node_id"], field_id, options[priority_name])
    )
    gh.run(["gh", "api", "graphql", "-f", f"query={mutation}"])


def read_priority(issue):
    for v in issue.get("issue_field_values") or []:
        if v.get("issue_field_name") == "Priority":
            return (v.get("single_select_option") or {}).get("name")
    return None


def read_status(issue):
    for label in issue.get("labels") or []:
        name = label.get("name") or ""
        if name.startswith("status:"):
            return name[len("status:"):].strip()
    return None


def read_blocked_by(gh, repo, number):
    out = gh.api(f"repos/{repo}/issues/{number}/dependencies/blocked_by")
    return {i["number"] for i in json.loads(out)}


def apply_blocked_by(gh, repo, number, blockers):
    """Add Blocked-by dependencies and read back. Add-only, idempotent."""
    current = read_blocked_by(gh, repo, number)
    for blocker in blockers:
        if blocker in current:
            continue
        blocker_id = get_issue(gh, repo, blocker)["id"]
        gh.run(["gh", "api", "--method", "POST",
                f"repos/{repo}/issues/{number}/dependencies/blocked_by",
                "-F", f"issue_id={blocker_id}"])
    actual = read_blocked_by(gh, repo, number)
    missing = [b for b in blockers if b not in actual]
    if missing:
        raise RuntimeError(
            f"#{number}: Blocked-by read-back failed: missing {missing} "
            f"(current: {sorted(actual)})"
        )


def verify(gh, repo, number, type_name=None, status_label=None, priority=None):
    """Read the issue back and compare every field that was set."""
    issue = get_issue(gh, repo, number)
    problems = []
    if type_name is not None:
        actual = (issue.get("type") or {}).get("name")
        if actual != type_name:
            problems.append(f"type={actual!r} (expected {type_name!r})")
    if status_label is not None:
        actual = None
        for label in issue.get("labels") or []:
            if label.get("name") == status_label:
                actual = status_label
        if actual is None:
            problems.append(f"label {status_label!r} not present")
    if priority is not None:
        actual = read_priority(issue)
        if actual != priority:
            problems.append(f"priority={actual!r} (expected {priority!r})")
    if problems:
        raise RuntimeError(f"#{number}: read-back failed: " + "; ".join(problems))
    return issue


# -------------------------------------------------------------- commands

def collect_values(args):
    values = {}
    if args.values:
        values.update(json.loads(Path(args.values).read_text(encoding="utf-8")))
    for item in args.field or []:
        if "=" not in item:
            raise RuntimeError(f"--field must be <id>=<text>: {item!r}")
        key, text = item.split("=", 1)
        values[key.strip()] = text
    return values


def prepare_metadata(gh, repo, args):
    """Validate Type / Status / Priority against the repository.

    Runs before creation, so an invalid combination never leaves a
    half-configured issue behind. Returns (status_label, priority_ok).
    """
    types = repo_issue_types(gh, repo)
    if types and args.type not in types:
        raise RuntimeError(
            f"type {args.type!r} is not an Issue Type of {repo} "
            f"(types: {', '.join(types)})"
        )
    status_label = None
    if getattr(args, "status", None):
        status_label = status_label_for(gh, repo, args.status)
        if status_label is None:
            raise RuntimeError(
                f"{repo} defines no 'status:' labels; --status is not available"
            )
    if getattr(args, "priority", None):
        owner = repo.split("/")[0]
        if priority_field(gh, owner) is None:
            raise RuntimeError(
                f"{repo}'s owner has no Issue field named 'Priority'; "
                f"--priority is not available"
            )
    return status_label


def cmd_create(gh, args):
    repo = args.repo
    status_label = prepare_metadata(gh, repo, args)
    forms = load_forms(gh, repo)
    form = select_form(forms, args.type, args.form)
    body = assemble_body(form, collect_values(args), args.artifact, args.blocked_by)

    create_cmd = ["gh", "issue", "create", "--repo", repo, "--title", args.title,
                  "--body-file", "<assembled-body>"]
    for label in args.label or []:
        create_cmd += ["--label", label]
    if status_label:
        create_cmd += ["--label", status_label]
    if args.milestone:
        create_cmd += ["--milestone", args.milestone]
    for assignee in args.assignee or []:
        create_cmd += ["--assignee", assignee]

    if args.dry_run:
        print("=== assembled body ===")
        print(body)
        print("=== planned gh calls ===")
        print(" ".join(create_cmd))
        print(f"gh api repos/{repo}/issues/<number> --method PATCH -f type={args.type}")
        if args.blocked_by[0] == "list":
            for n in args.blocked_by[1]:
                print(f"gh api --method POST repos/{repo}/issues/<number>"
                      f"/dependencies/blocked_by -F issue_id=<id of #{n}>")
        if args.priority:
            print(f"gh api graphql (set Priority={args.priority})")
        print(f"gh api repos/{repo}/issues/<number>  (read-back verification)")
        return 0

    with tempfile.NamedTemporaryFile(
        "w", suffix=".md", encoding="utf-8", delete=False
    ) as tmp:
        tmp.write(body)
        tmp_path = tmp.name
    create_cmd[create_cmd.index("<assembled-body>")] = tmp_path
    url = gh.run(create_cmd)
    number = int(url.rstrip("/").split("/")[-1])

    set_type(gh, repo, number, args.type)
    if args.priority:
        owner = repo.split("/")[0]
        set_priority(gh, owner, get_issue(gh, repo, number), args.priority)
    if args.blocked_by[0] == "list":
        apply_blocked_by(gh, repo, number, args.blocked_by[1])
    verify(gh, repo, number, type_name=args.type,
           status_label=status_label, priority=args.priority)
    print(f"{url} type={args.type} "
          f"artifact={artifact_footer(args.artifact)} "
          f"blocked-by={blocked_by_footer(args.blocked_by)} (verified)")
    return 0


def cmd_set(gh, args):
    repo = args.repo
    if not any([args.type, args.blocked_by, args.status, args.priority]):
        raise RuntimeError("set needs at least one of --type / --blocked-by / "
                           "--status / --priority")
    status_label = None
    if args.status:
        status_label = status_label_for(gh, repo, args.status)
        if status_label is None:
            raise RuntimeError(
                f"{repo} defines no 'status:' labels; --status is not available"
            )
    if args.type:
        types = repo_issue_types(gh, repo)
        if types and args.type not in types:
            raise RuntimeError(
                f"type {args.type!r} is not an Issue Type of {repo} "
                f"(types: {', '.join(types)})"
            )
        set_type(gh, repo, args.number, args.type)
    if status_label:
        gh.run(["gh", "issue", "edit", str(args.number), "--repo", repo,
                "--add-label", status_label])
    if args.priority:
        owner = repo.split("/")[0]
        set_priority(gh, owner, get_issue(gh, repo, args.number), args.priority)
    if args.blocked_by and args.blocked_by[0] == "list":
        apply_blocked_by(gh, repo, args.number, args.blocked_by[1])
    verify(gh, repo, args.number, type_name=args.type,
           status_label=status_label, priority=args.priority)
    print(f"https://github.com/{repo}/issues/{args.number} (verified)")
    return 0


def dependency_note_labels(forms):
    labels = set()
    for form in forms.values():
        for field in form["fields"]:
            if field["id"] == "dependency_note" and field["label"]:
                labels.add(field["label"])
    return labels


def memo_blockers(body, labels):
    """Issue numbers named in the body's dependency-note section."""
    if not body:
        return set()
    found = set()
    current = None
    for line in body.splitlines():
        m = re.match(r"^#{2,4}\s+(.*\S)\s*$", line)
        if m:
            current = m.group(1)
            continue
        if current in labels:
            found.update(int(n) for n in re.findall(r"#(\d+)", line))
    return found


def cmd_audit(gh, args):
    repo = args.repo
    out = gh.api("--paginate", "--slurp",
                 f"repos/{repo}/issues?state=open&per_page=100")
    pages = json.loads(out)
    issues = [i for p in pages for i in p if "pull_request" not in i]
    labels = dependency_note_labels(load_forms(gh, repo))
    findings = []
    for issue in issues:
        problems = []
        if not issue.get("type"):
            problems.append("type=NONE")
        memo = memo_blockers(issue.get("body"), labels)
        if memo:
            native = read_blocked_by(gh, repo, issue["number"])
            missing = sorted(memo - native)
            if missing:
                problems.append(
                    "dependency note names "
                    + ", ".join(f"#{n}" for n in missing)
                    + " but native Blocked-by does not include them"
                )
        if problems:
            findings.append((issue["number"], problems, issue["title"]))
    print(f"open issues: {len(issues)}")
    if not findings:
        print("no missing Type, no dependency-note / Blocked-by mismatch")
        return 0
    print(f"findings: {len(findings)}")
    for number, problems, title in sorted(findings):
        print(f"  #{number} {' | '.join(problems)} | {title}")
    return 1


def main(argv=None, gh=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, help="owner/name")
    sub = parser.add_subparsers(dest="command", required=True)

    p_create = sub.add_parser(
        "create", help="create an issue from its form, set metadata, verify")
    p_create.add_argument("--title", required=True)
    p_create.add_argument("--type", required=True,
                          help="Issue Type name (validated against the repo)")
    p_create.add_argument("--form",
                          help="Issue Form file name, when the type does not "
                               "select one unambiguously")
    p_create.add_argument("--values",
                          help="JSON file mapping form field ids to text")
    p_create.add_argument("--field", action="append",
                          help="<id>=<text>; repeatable, overrides --values")
    p_create.add_argument("--artifact", required=True, type=parse_artifact,
                          help="'yes' or 'no:<code>' "
                               f"(codes: {', '.join(ARTIFACT_SKIP_CODES)})")
    p_create.add_argument("--blocked-by", required=True, type=parse_blocked_by,
                          help="comma-separated issue numbers, or 'none:<code>' "
                               f"(codes: {', '.join(BLOCKED_BY_SKIP_CODES)})")
    p_create.add_argument("--status",
                          help="suffix of one of the repo's 'status:' labels")
    p_create.add_argument("--priority",
                          help="option of the owner's Issue field 'Priority'")
    p_create.add_argument("--label", action="append")
    p_create.add_argument("--milestone")
    p_create.add_argument("--assignee", action="append")
    p_create.add_argument("--dry-run", action="store_true",
                          help="print the assembled body and planned gh "
                               "calls; create nothing")
    p_create.set_defaults(func=cmd_create)

    p_set = sub.add_parser(
        "set", help="set metadata on an existing issue and verify")
    p_set.add_argument("number", type=int)
    p_set.add_argument("--type")
    p_set.add_argument("--blocked-by", type=parse_blocked_by,
                       help="add dependencies (add-only, never removes)")
    p_set.add_argument("--status")
    p_set.add_argument("--priority")
    p_set.set_defaults(func=cmd_set)

    p_audit = sub.add_parser(
        "audit", help="list open issues missing a Type, or whose dependency "
                      "note is not reflected in native Blocked-by")
    p_audit.set_defaults(func=cmd_audit)

    args = parser.parse_args(argv)
    gh = gh or Gh()
    try:
        return args.func(gh, args)
    except RuntimeError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
