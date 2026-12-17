# skills

English | [日本語](README.ja.md)

Agent Skills I wrote from real work, published as open source.

Each skill lives in `skills/<name>/SKILL.md` and follows the [Agent Skills](https://agentskills.io) format, so it works across Claude Code, Codex, GitHub Copilot, and other compatible agents.

For what each skill solves and when to use it, see the [catalog](CATALOG.md).

## Skills

| Skill | What it does |
| --- | --- |
| [github-issue-artifacts](skills/github-issue-artifacts/SKILL.md) | Create and update HTML artifacts (`embedded_html`) on GitHub Issues that actually render in GitHub's sandboxed preview: inline SVG icons, CSS-only theme toggles, paired light/dark colors with checked contrast, tables that stay readable in the narrow preview pane, and read-back verification through the API. GitHub's official `issue-artifacts` skill covers basic API access; this one covers the HTML authoring side it leaves out. |
| [temp-workspace-hygiene](skills/temp-workspace-hygiene/SKILL.md) | Keep agent scratch work from piling up untracked: separate homes for throwaway files (`~/agent-tmp`) and human-facing deliverables (`~/artifacts`), a manifest recording owner, purpose, and retention for everything created, safe end-of-task cleanup, and a two-stage lifecycle — expired or idle units move to `.trash` and are deleted 7 days later. Includes a reference pruner script. |
| [prune-merged-branches](skills/prune-merged-branches/SKILL.md) | Delete local branches whose GitHub PRs are merged — squash merges included, which `git branch --merged` cannot detect — together with their worktrees and remote branches. Dirty worktrees are moved to the agent-tmp trash instead of deleted, closed-but-unmerged PRs get strict local-only cleanup, and every destructive step re-verifies a state snapshot first. Dry-run by default. |
| [write-readme](skills/write-readme/SKILL.md) | Create or update a project README from evidence in the repository. Read the manifest, entry points, docs, and tests first, classify the project type (CLI tool, library, web app, skill collection, repository template), build a centered header with verified badges only, follow the section order for the type, and run the documented Quick Start before calling it done. Sections with nothing true to say are omitted instead of filled, and bilingual READMEs are updated in sync in the same change. |
| [lean-pr](skills/lean-pr/SKILL.md) | Write a pull request body a reader who has not seen the code can grasp in one minute. When the repository has a PR template, its headings and order win and the skill governs only how each section is written; otherwise the body is ELI5, a Summary whose body is one visual (pseudocode, call tree, component tree, file tree, Mermaid, or a tidied diff), Evidence as Before/After, and Merge Danger as Door and Blast Radius. File trees use a `diff` block whose leading signs state the direction of each change and whose trailing comments carry the line counts, and a bundled checker script compares that tree against the PR's real diff so a wrong sign or count fails mechanically instead of relying on the author remembering the notation. |
| [repo-issue-create](skills/repo-issue-create/SKILL.md) | Create GitHub Issues through a wrapper instead of raw `gh issue create`, for any repository whose Issue Forms live in `.github/ISSUE_TEMPLATE/`. The bundled script reads the matching form at run time and assembles the body in form order (required fields validated before anything is created), requires an Issue Type, a Blocked-by declaration, and an Artifact decision as explicit arguments, then sets Type, native Blocked-by dependencies, and — only where the repository defines them — status labels and a Priority field, verifying everything by reading the issue back. A `set` command repairs metadata on existing issues, and a read-only `audit` lists open issues missing a Type or whose dependency note is not reflected in native Blocked-by. |

## Install

Copy the skill directory into the location your agent reads:

| Agent | Repository path | Personal path |
| --- | --- | --- |
| Claude Code | `.claude/skills/<name>/` | `~/.claude/skills/<name>/` |
| Codex | `.agents/skills/<name>/` | `~/.agents/skills/<name>/` |
| GitHub Copilot CLI | `.github/skills/<name>/` | `~/.copilot/skills/<name>/` |
| GitHub Copilot in VS Code | `.github/skills/<name>/` | `~/.copilot/skills/<name>/` |

```bash
git clone https://github.com/Hyd3-14/skills.git
cp -r skills/skills/github-issue-artifacts ~/.claude/skills/
```

## License

MIT — see [LICENSE](LICENSE).
