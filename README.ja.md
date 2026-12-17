# skills

[English](README.md) | 日本語

実際の作業から編み出した Agent Skills を、OSS として公開するリポジトリ。

各スキルは `skills/<name>/SKILL.md` に置き、[Agent Skills](https://agentskills.io) の形式に従っている。Claude Code、Codex、GitHub Copilot など、対応するエージェントで使える。

各スキルの解く問題と使う場面は[カタログ](CATALOG.ja.md)にまとめてある。

## スキル一覧

| スキル | 内容 |
| --- | --- |
| [github-issue-artifacts](skills/github-issue-artifacts/SKILL.md) | GitHub Issue の HTML アーティファクト（`embedded_html`）を、サンドボックス化されたプレビューで実際に描画される形で作り、更新する。SVG 埋め込みのアイコン、CSS のみのテーマ切り替え、コントラスト比を確認したライトとダークの色の組、細いプレビューペインでも読める表、API での読み戻し検証が中身。GitHub 公式の `issue-artifacts` スキルが担うのは API アクセスの基本で、このスキルは公式が触れていない HTML の作り方側を担う |
| [temp-workspace-hygiene](skills/temp-workspace-hygiene/SKILL.md) | エージェントの一時作業を、追跡できないまま溜め込まないための規律。捨てる作業ファイル（`~/agent-tmp`）と人間が確認する成果物（`~/artifacts`）の置き場所を分け、作ったもの全てに所有者・用途・保持期限を manifest で記録し、作業の終わりに安全に棚卸しする。保持期限切れと放置分は `.trash` へ移して7日後に消す2段ライフサイクルで、整理スクリプト付き |
| [prune-merged-branches](skills/prune-merged-branches/SKILL.md) | GitHub の PR が merge 済みのローカルブランチを、worktree とリモートブランチごと片付ける。`git branch --merged` では検出できない squash merge も対象。dirty な worktree は消さずに agent-tmp の `.trash` へ移し、未 merge で close された PR は厳格な条件でローカルだけを片付ける。破壊的な操作の直前には状態のスナップショットを取り直して照合する。既定は dry-run |
| [write-readme](skills/write-readme/SKILL.md) | プロジェクトの README を、リポジトリで確認した事実だけから作り、更新する。manifest、入口と公開範囲、文書、テストを先に読み、プロジェクトの種別（CLI ツール、ライブラリ、Web アプリ、Skill 集、リポジトリテンプレート）を判定する。見出しは中央寄せで、バッジは確認できたものだけを付け、節は種別ごとの順序で並べ、書いた Quick Start を実行してから完了にする。書く内容のない節は埋めずに省き、2言語で維持する README は同じ変更で両方をそろえる |
| [lean-pr](skills/lean-pr/SKILL.md) | コードを読んでいない人が1分で把握できるPR本文を書く。repoにPRテンプレがある場合は見出しと順序はテンプレが勝ち、このSkillは各節の中の書き方だけを担う。テンプレがない場合は、ELI5、視覚が本体のSummary（擬似コード、呼び出しの木、コンポーネントツリー、ファイルツリー、Mermaid、整えたdiffの6種から1つ）、Before／AfterのEvidence、DoorとBlast Radiusで書くMerge Dangerの順で書く。ファイルツリーは `diff` ブロックで書き、行頭の符号が変化の向きを、行末コメントが行数を表す。同梱のチェッカースクリプトがその木をPRの実diffと突き合わせるため、符号や行数の間違いは書き手の記憶ではなく機械で落とせる |
| [repo-issue-create](skills/repo-issue-create/SKILL.md) | Issue Form が `.github/ISSUE_TEMPLATE/` にある repo で、素の `gh issue create` ではなくラッパー経由で GitHub Issue を起票する。同梱スクリプトが実行時に対象 repo の Form を読み、本文を Form の項目順に組み立て（必須項目は作成前に検証）、Issue Type・Blocked-by の宣言・Artifact の要否を必須の引数として受け、作成後に Type、ネイティブの Blocked-by 依存、repo が定義している場合だけ status ラベルと Priority フィールドを設定し、読み戻して検証する。既存 Issue のメタデータを直す `set` と、Type 未設定と依存メモとネイティブ依存の不整合を列挙する読み取り専用の `audit` も備える |

## 導入

スキルフォルダを、使うエージェントが読む場所へコピーする。

| エージェント | リポジトリ内のパス | 個人のパス |
| --- | --- | --- |
| Claude Code | `.claude/skills/<name>/` | `~/.claude/skills/<name>/` |
| Codex | `.agents/skills/<name>/` | `~/.agents/skills/<name>/` |
| GitHub Copilot CLI | `.github/skills/<name>/` | `~/.copilot/skills/<name>/` |
| GitHub Copilot in VS Code | `.github/skills/<name>/` | `~/.copilot/skills/<name>/` |

```bash
git clone https://github.com/Hyd3-14/skills.git
cp -r skills/skills/github-issue-artifacts ~/.claude/skills/
```

## ライセンス

MIT — [LICENSE](LICENSE) を参照。
