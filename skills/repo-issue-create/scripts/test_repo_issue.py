#!/usr/bin/env python3
"""Unit tests for repo_issue.py. All gh calls go to FakeGh; no network.

Run: python3 -m unittest test_repo_issue -v   (from this directory)
"""

import base64
import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import repo_issue as ri

FEATURE_FORM = """\
name: 機能追加・改善
description: 新しい機能やrepoの改善を提案する
type: Feature
body:
  - type: textarea
    id: problem
    attributes:
      label: 背景
      description: 解決したい課題を書いてください。
    validations:
      required: true
  - type: textarea
    id: acceptance
    attributes:
      label: 完了条件
      description: 観測可能で検証できる完了条件を書いてください。
      placeholder: |
        - [ ] ...
        - [ ] ...
    validations:
      required: true
  - type: textarea
    id: dependency_note
    attributes:
      label: 依存メモ
      description: 辺の理由と強さだけを書いてください。
    validations:
      required: false
"""

BUG_FORM = """\
name: バグ報告
description: 不具合を報告する
type: Bug
body:
  - type: markdown
    attributes:
      value: |
        秘密情報を含めないでください。
  - type: textarea
    id: summary
    attributes:
      label: 概要
    validations:
      required: true
"""


def b64(text):
    return base64.b64encode(text.encode()).decode()


class FakeGh:
    """Records every call and answers from canned fixtures."""

    def __init__(self):
        self.calls = []
        self.issues = {}          # number -> issue dict (mutable state)
        self.blocked = {}         # number -> set of blocker numbers
        self.types = ["Feature", "Bug"]
        self.labels = ["status: ready", "status: needs-discussion", "bug"]
        self.next_number = 100

    # -- plumbing ------------------------------------------------------
    def run(self, cmd, check=True):
        self.calls.append(cmd)
        joined = " ".join(cmd)
        if cmd[:2] == ["gh", "api"]:
            rest = cmd[2:]
            idx = next(i for i, a in enumerate(rest) if a.startswith("repos/"))
            return self.api(rest[idx], *(rest[:idx] + rest[idx + 1:]))
        if cmd[:3] == ["gh", "issue", "create"]:
            number = self.next_number
            labels = [{"name": cmd[i + 1]} for i, a in enumerate(cmd)
                      if a == "--label"]
            self.issues[number] = {
                "number": number, "node_id": f"I_{number}", "id": 1000 + number,
                "type": None, "labels": labels, "issue_field_values": [],
                "title": "new", "body": "",
            }
            self.blocked[number] = set()
            return f"https://github.com/o/r/issues/{number}"
        if cmd[:3] == ["gh", "issue", "edit"]:
            number = int(cmd[3])
            if "--add-label" in cmd:
                name = cmd[cmd.index("--add-label") + 1]
                self.issues[number]["labels"].append({"name": name})
            return ""
        raise AssertionError(f"unexpected command: {joined}")

    def api(self, path, *extra):
        extra = list(extra)
        while path.startswith("--"):
            path, extra = extra[0], extra[1:]
        extra = tuple(extra)
        self.calls.append(["gh", "api", path, *extra])
        if path.endswith("/issue-types"):
            return json.dumps([{"name": t, "is_enabled": True} for t in self.types])
        if "/contents/.github/ISSUE_TEMPLATE" in path and path.endswith("TEMPLATE"):
            return json.dumps([
                {"name": "feature.yml", "type": "file"},
                {"name": "bug.yml", "type": "file"},
                {"name": "config.yml", "type": "file"},
            ])
        if path.endswith("/contents/.github/ISSUE_TEMPLATE/feature.yml"):
            return json.dumps({"content": b64(FEATURE_FORM)})
        if path.endswith("/contents/.github/ISSUE_TEMPLATE/bug.yml"):
            return json.dumps({"content": b64(BUG_FORM)})
        if "/labels" in path:
            return json.dumps([{"name": n} for n in self.labels])
        if path == "users/o":
            return json.dumps({"type": "User"})
        if "/dependencies/blocked_by" in path and "--method" not in extra:
            number = int(path.split("/issues/")[1].split("/")[0])
            return json.dumps([{"number": n} for n in self.blocked[number]])
        if "/dependencies/blocked_by" in path:
            number = int(path.split("/issues/")[1].split("/")[0])
            blocker_id = int(extra[extra.index("-F") + 1].split("=")[1])
            blocker = blocker_id - 1000
            self.blocked[number].add(blocker)
            return "{}"
        if "--method" in extra and "PATCH" in extra:
            number = int(path.split("/issues/")[1].split("/")[0])
            type_name = extra[extra.index("-f") + 1].split("=", 1)[1]
            self.issues[number]["type"] = {"name": type_name}
            return type_name
        if "/issues/" in path and path.split("/")[-1].isdigit():
            number = int(path.split("/")[-1])
            return json.dumps(self.issues[number])
        if path.startswith("repos/o/r/issues?"):
            return json.dumps([[i for i in self.issues.values()]])
        raise AssertionError(f"unexpected api path: {path} {extra}")

    def api_json(self, path, *extra):
        return json.loads(self.api(path, *extra))


def make_issue(fake, number, type_name="Feature", body=""):
    fake.issues[number] = {
        "number": number, "node_id": f"I_{number}", "id": 1000 + number,
        "type": {"name": type_name} if type_name else None,
        "labels": [], "issue_field_values": [], "title": f"issue {number}",
        "body": body,
    }
    fake.blocked[number] = set()


def argv(*items):
    return ["--repo", "o/r", *items]


class ParseTests(unittest.TestCase):
    def test_artifact(self):
        self.assertEqual(ri.parse_artifact("yes"), ("yes", None))
        self.assertEqual(ri.parse_artifact("no:body-suffices"), ("no", "body-suffices"))
        with self.assertRaises(Exception):
            ri.parse_artifact("no:whatever")
        with self.assertRaises(Exception):
            ri.parse_artifact("maybe")

    def test_blocked_by(self):
        self.assertEqual(ri.parse_blocked_by("3, #5"), ("list", [3, 5]))
        self.assertEqual(ri.parse_blocked_by("none:independent"), ("none", "independent"))
        with self.assertRaises(Exception):
            ri.parse_blocked_by("none:busy")
        with self.assertRaises(Exception):
            ri.parse_blocked_by("abc")


class FormTests(unittest.TestCase):
    def test_parse_feature_form(self):
        form = ri.parse_form(FEATURE_FORM)
        self.assertEqual(form["type"], "Feature")
        fields = {f["id"]: f for f in form["fields"] if f["id"]}
        self.assertEqual(fields["problem"]["label"], "背景")
        self.assertTrue(fields["problem"]["required"])
        self.assertTrue(fields["acceptance"]["required"])
        self.assertFalse(fields["dependency_note"]["required"])

    def test_parse_bug_form_skips_markdown(self):
        form = ri.parse_form(BUG_FORM)
        self.assertEqual(form["type"], "Bug")
        ids = [f["id"] for f in form["fields"]]
        self.assertEqual(ids, [None, "summary"])

    def test_select_form_by_type_and_file(self):
        forms = {"feature.yml": ri.parse_form(FEATURE_FORM),
                 "bug.yml": ri.parse_form(BUG_FORM)}
        self.assertEqual(ri.select_form(forms, "bug")["type"], "Bug")
        self.assertEqual(ri.select_form(forms, "Bug", "feature.yml")["type"], "Feature")
        with self.assertRaises(RuntimeError):
            ri.select_form(forms, "Chore")

    def test_assemble_body(self):
        form = ri.parse_form(FEATURE_FORM)
        body = ri.assemble_body(
            form, {"problem": "困っている", "acceptance": "- [ ] 直る"},
            ("no", "body-suffices"), ("list", [3]))
        self.assertIn("### 背景\n\n困っている", body)
        self.assertIn("### 依存メモ\n\n_No response_", body)
        self.assertTrue(body.rstrip().endswith("Blocked-by: #3"))
        self.assertIn("Artifact: none (body-suffices)", body)

    def test_assemble_body_missing_required(self):
        form = ri.parse_form(FEATURE_FORM)
        with self.assertRaises(RuntimeError):
            ri.assemble_body(form, {"problem": "x"}, ("yes", None), ("none", "independent"))


class CreateTests(unittest.TestCase):
    def base_args(self, *extra):
        return argv("create", "--title", "t", "--type", "Feature",
                    "--field", "problem=背景です", "--field", "acceptance=- [ ] 条件",
                    "--artifact", "no:body-suffices", *extra)

    def test_create_full_flow(self):
        fake = FakeGh()
        make_issue(fake, 3)  # blocker target
        out = io.StringIO()
        with redirect_stdout(out):
            rc = ri.main(self.base_args("--blocked-by", "3", "--status", "ready"),
                         gh=fake)
        self.assertEqual(rc, 0)
        issue = fake.issues[fake.next_number]
        self.assertEqual(issue["type"]["name"], "Feature")
        self.assertIn(3, fake.blocked[fake.next_number])
        self.assertIn("status: ready", [l["name"] for l in issue["labels"]])

    def test_create_dry_run_creates_nothing(self):
        fake = FakeGh()
        out = io.StringIO()
        with redirect_stdout(out):
            rc = ri.main(self.base_args("--blocked-by", "none:independent",
                                        "--dry-run"), gh=fake)
        self.assertEqual(rc, 0)
        self.assertIn("### 背景", out.getvalue())
        self.assertFalse(any(c[:3] == ["gh", "issue", "create"] for c in fake.calls))

    def test_create_rejects_unknown_type(self):
        fake = FakeGh()
        rc = ri.main(argv("create", "--title", "t", "--type", "Chore",
                          "--artifact", "yes", "--blocked-by", "none:independent"),
                     gh=fake)
        self.assertEqual(rc, 1)
        self.assertFalse(any(c[:3] == ["gh", "issue", "create"] for c in fake.calls))

    def test_create_rejects_status_without_labels(self):
        fake = FakeGh()
        fake.labels = ["bug"]
        rc = ri.main(self.base_args("--blocked-by", "none:independent",
                                    "--status", "ready"), gh=fake)
        self.assertEqual(rc, 1)
        self.assertFalse(any(c[:3] == ["gh", "issue", "create"] for c in fake.calls))

    def test_create_rejects_priority_for_user_owner(self):
        fake = FakeGh()
        rc = ri.main(self.base_args("--blocked-by", "none:independent",
                                    "--priority", "High"), gh=fake)
        self.assertEqual(rc, 1)
        self.assertFalse(any(c[:3] == ["gh", "issue", "create"] for c in fake.calls))


class SetTests(unittest.TestCase):
    def test_set_type_and_blocked_by(self):
        fake = FakeGh()
        make_issue(fake, 7, type_name=None)
        make_issue(fake, 3)
        rc = ri.main(argv("set", "7", "--type", "Bug", "--blocked-by", "3"), gh=fake)
        self.assertEqual(rc, 0)
        self.assertEqual(fake.issues[7]["type"]["name"], "Bug")
        self.assertIn(3, fake.blocked[7])

    def test_set_requires_something(self):
        fake = FakeGh()
        make_issue(fake, 7)
        rc = ri.main(argv("set", "7"), gh=fake)
        self.assertEqual(rc, 1)


class AuditTests(unittest.TestCase):
    def test_audit_flags_missing_type_and_memo_mismatch(self):
        fake = FakeGh()
        make_issue(fake, 1, type_name=None)
        make_issue(fake, 2, body="### 依存メモ\n\n#3 が終わるまで止まる")
        make_issue(fake, 3)
        make_issue(fake, 4, body="### 依存メモ\n\n#3 に依存")
        fake.blocked[4] = {3}
        out = io.StringIO()
        with redirect_stdout(out):
            rc = ri.main(argv("audit"), gh=fake)
        self.assertEqual(rc, 1)
        text = out.getvalue()
        self.assertIn("#1", text)
        self.assertIn("#2", text)
        self.assertNotIn("#4", text)

    def test_audit_clean(self):
        fake = FakeGh()
        make_issue(fake, 1)
        out = io.StringIO()
        with redirect_stdout(out):
            rc = ri.main(argv("audit"), gh=fake)
        self.assertEqual(rc, 0)


if __name__ == "__main__":
    unittest.main()
