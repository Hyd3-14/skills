# Catalog

English | [日本語](CATALOG.ja.md)

Every skill in this repository, written for people seeing it for the first time: the problem each one solves, what it actually does, and when to reach for it. The short index is in the [README](README.md).

---

## github-issue-artifacts

Attach an HTML summary to a GitHub Issue so it renders in place — diagrams and all — instead of burying it in a comment.

**The problem.** GitHub Issue Artifacts (public preview) can render an HTML document right next to an issue, which makes it the best place for an investigation summary or a decision brief. But the preview is a sandboxed iframe: scripts may not run, icon libraries that swap in SVGs at runtime show nothing, a JavaScript theme toggle silently does nothing, and a table that looks fine on a wide screen can collapse in the narrow preview pane — one character per line. GitHub's official `issue-artifacts` skill covers basic API access and does not touch any of this.

**What it does.** A field guide to authoring `embedded_html` artifacts that survive the preview: inline SVG icons instead of runtime icon libraries, CSS-only toggles via `:has()`, light/dark color pairs defined per filled element with contrast ratios checked to at least 4.5:1, tables that stay readable at 390px, and an API workflow that updates artifacts in place with PATCH and verifies the result by reading it back.

**When to use it.** Whenever you save a summary, report, plan, or diagram-heavy write-up to a GitHub Issue — or when an existing HTML artifact renders broken in the preview.

**Requirements.** GitHub CLI (`gh`). The dedicated artifact commands need 2.103.0+; the skill includes the REST route for older versions.

→ [skills/github-issue-artifacts/SKILL.md](skills/github-issue-artifacts/SKILL.md)

---

## temp-workspace-hygiene

Stop agent scratch work from piling up in `/tmp` and your home directory with no record of what it is or when it can go.

**The problem.** Agents create temporary files constantly — scratch clones, caches, verification output, drafts. They scatter across `/tmp` and `~` with names that say nothing about who made them, why, or whether deleting them is safe. Cleanup becomes archaeology, so nobody cleans up.

**What it does.** A discipline plus a small pruner script. Two homes with the same layout: `~/agent-tmp/<host>/<owner>/<repo>/<date>-<task>/` for throwaway work, `~/artifacts/…` for deliverables a human will review. `/tmp` work gets one session root and a `manifest.tsv` recording kind, path, purpose, owner, retention, and status for everything created. Scratch units declare `expires=YYYY-MM-DD` in a `MANIFEST`; the pruner moves expired units — and units idle for 7 days — into `.trash`, and deletes them 7 days later, so every deletion is reversible for a week. Deleting anything requires five conditions to hold at once (yours, unused, clean, unneeded, retention met).

**When to use it.** When setting up how an agent should handle temporary files, when a scratch tree has already become a pile, or when you want cleanup to be a routine instead of an excavation.

**Requirements.** Python 3 for the pruner script (Linux; its in-use check reads `/proc`).

→ [skills/temp-workspace-hygiene/SKILL.md](skills/temp-workspace-hygiene/SKILL.md)

---

## prune-merged-branches

Delete local branches whose pull requests are merged — squash merges included — without ever deleting a branch that still matters.

**The problem.** `git branch --merged` cannot see squash merges, so finished branches pile up. The common workaround, force-deleting branches that look merged, is how an unmerged branch with real work gets eaten. Worktrees make it worse: a merged branch's worktree may still hold uncommitted files you cannot afford to lose.

**What it does.** A 900-line bash tool, `gprune-merged`, that decides from GitHub's PR state rather than git ancestry. A branch is a candidate only when its merged PR head contains it (exact SHA match, or ancestry for the squash case). Closed-but-unmerged PRs get local-only cleanup under a strict three-way SHA match, and their remote branches are never deleted. Clean worktrees are removed; dirty ones have their regenerable directories (`node_modules`, `dist`, …) dropped and the rest moved to the `~/agent-tmp/.trash` lifecycle. Before anything destructive happens, the tool re-reads PR states, worktree registrations, and local and remote OIDs and compares them with the snapshot it collected — any change aborts the run. Dry-run is the default.

**When to use it.** When merged branches and their worktrees pile up, especially in a squash-merge workflow with heavy worktree use.

**Requirements.** `git` and an authenticated `gh`. Optional: `gwq` for worktree removal (plain `git worktree remove` otherwise), `ghq` for the cross-repository `--all` sweep, `mise` for trust cleanup.

→ [skills/prune-merged-branches/SKILL.md](skills/prune-merged-branches/SKILL.md)

---

## write-readme

Write a README a new reader can trust, built from what the repository actually does instead of from a template filled in by guesswork.

**The problem.** A README written from a generic template keeps sections nobody maintains, such as a Roadmap or a Contact block copied from the template, and states things the code never promised. An agent asked to write one from memory does worse. It invents install commands, documents flags that do not exist, and adds badges that point at workflows the repository does not have. The reader finds out by following the instructions and watching them fail.

**What it does.** A procedure with a fixed shape. Read first (the manifest, the entry points and public surface, the existing docs, `CONTRIBUTING.md`, `LICENSE`, the CI configuration, the examples, and the tests), then classify the project as a CLI tool, a library, a web app or service, an Agent Skill collection, a repository template, or other, because each type has its own section order and its own first success. The header is centered, with a one-line description, at most four badges, and a centered language switch when the repository is bilingual. Every badge must be verified against the repository, so a CI badge names a workflow file that exists and a license badge matches the `LICENSE` file. Sections with nothing true to say are omitted, Contributing links to `CONTRIBUTING.md` instead of copying it, and a bilingual repository updates both READMEs in the same change.

**When to use it.** When a project has no README, when a README has drifted from the code, or before publishing a repository.

**Requirements.** None for the procedure itself. Running the verification step needs the project's own toolchain, and only for the Quick Start commands the README documents.

→ [skills/write-readme/SKILL.md](skills/write-readme/SKILL.md)

---

## lean-pr

Write a pull request body that a reader who has not seen the code can grasp in one minute.

**The problem.** PR bodies drift into two failure modes: prose walls that nobody reads, and checklists whose headings are all present while the content follows no shape — the change shown as a table instead of a diagram, no before/after evidence, no statement of what breaks if the merge goes wrong. The detailed parts, like the file tree's notation, depend on the author remembering the rules, so they fail silently and repeatedly.

**What it does.** A writing shape with a strict precedence: the repository's PR template wins for headings and order, and the skill governs how each section is written — an ELI5 opening, a Summary that is one visual rather than prose, Evidence as Before/After, and Merge Danger as Door (one-way or two-way) and Blast Radius. File trees are written as `diff` blocks whose leading signs state each file's direction of change and whose trailing comments carry the line counts. A bundled checker script (`scripts/check-pr-tree.mjs`, Node.js with no dependencies, fixture tests included) compares the tree against the PR's real changed-file list, so a wrong sign, a wrong count, or a file missing from the tree fails in CI instead of in review.

**When to use it.** When creating or updating a pull request, or when drafting or fixing a PR body — especially in a repository whose template specifies headings but not how each section should be written.

**Requirements.** Node.js, only for the bundled checker script. The GitHub CLI (`gh`) is used in the checker's documented commands to fetch a PR's file list; the script itself also accepts a local git range.

→ [skills/lean-pr/SKILL.md](skills/lean-pr/SKILL.md)

---

## repo-issue-create

File GitHub Issues whose bodies follow the repository's Issue Form and whose metadata is actually set — Type, native Blocked-by dependencies, and an explicit Artifact decision — instead of relying on follow-up steps that get forgotten.

**The problem.** `gh issue create` cannot set an Issue Type, cannot set native Blocked-by dependencies, and accepts any body shape. The follow-ups live in a procedure document, so they are skipped exactly when work is busy: issues pile up with no Type, bodies that mention "blocked by #12" while the native dependency GitHub renders and computes on was never set, and headings that match no form, so the next sweep has to re-file or rewrite them by hand.

**What it does.** A thin wrapper script (`scripts/repo_issue.py`, Python 3 with no dependencies, driving the GitHub CLI) that reads everything repository-specific from the target repository at run time: the Issue Form matching the requested Type is fetched from `.github/ISSUE_TEMPLATE/` and the body is assembled in form order with required fields validated before anything is created; `--type`, `--blocked-by`, and `--artifact` are mandatory arguments, with "none" answers requiring a reason code so a deliberate skip is distinguishable from an omission; after creation it sets Type, Blocked-by, and — only where the repository defines them — a `status:` label and the owner's Priority Issue field, then reads the issue back and fails non-zero on any mismatch. A `set` command repairs metadata on existing issues (dependencies add-only), and a read-only `audit` lists open issues missing a Type or whose dependency note names issues not set as native Blocked-by. `--dry-run` prints the assembled body and planned gh calls without creating anything.

**When to use it.** Whenever filing, fixing, or sweeping issues in a repository that uses Issue Forms — especially when an agent files issues from the CLI, where the web form's guardrails do not apply.

**Requirements.** Python 3 and an authenticated GitHub CLI (`gh`).

→ [skills/repo-issue-create/SKILL.md](skills/repo-issue-create/SKILL.md)

---

## Related projects

- [muse-widgets](https://github.com/Hyd3-14/muse-widgets) — a component catalog, templates, a validator, and the `chat-intelligent-ui` skill for interactive chat widgets in Muse. The skill lives in that repository, not here, so the catalog and the skill can evolve together.
