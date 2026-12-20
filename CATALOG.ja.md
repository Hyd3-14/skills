# カタログ

[English](CATALOG.md) | 日本語

このリポジトリの全スキルを、初めて見る人向けに書いたカタログ。各スキルの「解く問題」「実際にやること」「使う場面」をそろえてある。短い一覧は [README](README.ja.md) にある。

---

## github-issue-artifacts

HTML のまとめを GitHub Issue に添付して、コメントに埋もれさせず、その場で描画して読めるようにする。

**解く問題.** GitHub Issue Artifacts（パブリックプレビュー）は HTML 文書を Issue の横に描画でき、調査のまとめや判断を仰ぐ資料の置き場所として最適。ところがプレビューはサンドボックス化された iframe で、スクリプトは動かないことがあり、実行時に SVG へ差し替えるアイコンライブラリは何も表示されず、JavaScript のテーマ切り替えは無言で効かず、広い画面で問題ない表も細いプレビューペインでは1文字ずつ改行して崩れる。GitHub 公式の `issue-artifacts` スキルが担うのは API アクセスの基本だけで、ここには触れていない。

**実際にやること.** プレビューで崩れない `embedded_html` の作り方の実践集。アイコンは実行時ライブラリではなく SVG 埋め込み、切り替えは `:has()` を使った CSS のみ、塗りの要素ごとにライトとダークの色の組を定義してコントラスト比 4.5:1 以上を確認、表は 390px 幅でも読める形に。API は PATCH で同じ URL のまま差し替え、読み戻して検証する。

**使う場面.** まとめ、報告書、計画、図解の多い文書を GitHub Issue に残すとき全般。既存の HTML アーティファクトがプレビューで崩れているときも。

**前提.** GitHub CLI（`gh`）。アーティファクト専用コマンドは 2.103.0 以降が必要で、それ未満向けの REST 経由の手順も含む。

→ [skills/github-issue-artifacts/SKILL.md](skills/github-issue-artifacts/SKILL.md)

---

## temp-workspace-hygiene

エージェントの一時作業が、正体も削除可否も分からないまま `/tmp` とホームディレクトリに溜まっていくのを止める。

**解く問題.** エージェントは一時ファイルを常時作る。検証用クローン、キャッシュ、検証出力、下書き。それらが `/tmp` と `~` に散らかり、名前からは作った人、理由、消してよいかが分からない。掃除が発掘作業になるため、誰も掃除しなくなる。

**実際にやること.** 規律と小さな整理スクリプトのセット。置き場所は2つに分け、形をそろえる。捨てる作業は `~/agent-tmp/<host>/<owner>/<repo>/<日付>-<作業名>/`、人間が確認する成果物は `~/artifacts/…`。`/tmp` の作業は session root を1つだけ使い、`manifest.tsv` に種類、パス、用途、所有者、保持期限、状態を記録する。agent-tmp 側の作業単位は `MANIFEST` に `expires=YYYY-MM-DD` を持ち、期限切れと7日間放置されたものを整理スクリプトが `.trash` へ移し、さらに7日後に消す。削除は1週間は可逆。何かを消すには5条件（自分の作成物、使用中でない、dirty でない、不要、保持期限を満たす）の同時成立を求める。

**使う場面.** エージェントの一時ファイルの扱い方を決めるとき、すでに溜まった一時領域を片付けるとき、掃除を発掘ではなく定期作業にしたいとき。

**前提.** 整理スクリプトに Python 3（Linux。使用中判定で `/proc` を読む）。

→ [skills/temp-workspace-hygiene/SKILL.md](skills/temp-workspace-hygiene/SKILL.md)

---

## prune-merged-branches

Pull Request が merge 済みのローカルブランチを、squash merge 込みで、大事なブランチを1本も消さずに片付ける。

**解く問題.** `git branch --merged` は squash merge を検出できないため、終わったブランチが溜まる。よくある対処の「merge 済みっぽいものを強制削除」は、未 merge の作業ブランチを消す事故の元になる。worktree が絡むとさらに悪く、merge 済みブランチの worktree に未コミットのファイルが残っていることがある。

**実際にやること.** 900行の bash ツール `gprune-merged`。判定は Git の祖先関係ではなく GitHub の PR 状態で行う。ブランチが候補になるのは、merge 済み PR の head にローカルブランチが含まれるときだけ（SHA 完全一致、または squash 用に祖先関係で確認）。未 merge で close された PR は、PR head とローカルと origin の SHA が一致するときだけローカルを片付け、リモートブランチは決して消さない。きれいな worktree は削除し、dirty な worktree は作り直せるディレクトリ（`node_modules`、`dist` など）だけ落として残りを `~/agent-tmp/.trash` のライフサイクルへ移す。破壊的な操作の直前には、PR 状態、worktree 登録、ローカルとリモートの OID を取り直して収集時のスナップショットと照合し、変化があれば中止する。既定は dry-run。

**使う場面.** merge 済みブランチとその worktree が溜まったとき。特に squash merge と worktree を多用する運用で。

**前提.** `git` とログイン済みの `gh`。任意で、worktree 削除を任せる `gwq`（なければ素の `git worktree remove`）、リポジトリ横断の `--all` 用の `ghq`、trust 整理の `mise`。

→ [skills/prune-merged-branches/SKILL.md](skills/prune-merged-branches/SKILL.md)

---

## write-readme

汎用の型を当てはめて書くのではなく、リポジトリが実際にやることから、初めて読む人が信頼できる README を書く。

**解く問題.** 汎用テンプレートから書いた README には、誰も維持しない節（テンプレートから写した Roadmap や Contact）が残り、コードが約束していないことまで書かれる。エージェントが記憶から書くとさらに悪く、存在しないインストールコマンドやフラグを書き、リポジトリに無いワークフローを指すバッジを付ける。読者は、手順どおりに進めて失敗して初めて気付く。

**実際にやること.** 形の決まった手順。まず読む（manifest、入口と公開範囲、既存の文書、`CONTRIBUTING.md`、`LICENSE`、CI 設定、examples、テスト）。次にプロジェクトを CLI ツール、ライブラリ、Web アプリとサービス、Agent Skill 集、リポジトリテンプレート、その他に分類する。種別ごとに節の順序と「最初に成功する体験」が違うためである。見出しは中央寄せで、一行説明、バッジは最大4件、2言語のリポジトリでは言語切り替えも中央寄せにする。バッジは全てリポジトリで確認する。CI バッジは実在するワークフローファイルを指し、ライセンスバッジは `LICENSE` ファイルと一致させる。書く内容のない節は省き、Contributing は `CONTRIBUTING.md` を写さずリンクにする。2言語で維持するリポジトリでは、両方の README を同じ変更で更新する。

**使う場面.** プロジェクトに README が無いとき、README がコードからずれたとき、リポジトリを公開する前に整えるとき。

**前提.** 手順自体に前提はない。検証の段だけ、README に書いた Quick Start のコマンドを実行するために、そのプロジェクトのツールチェーンが要る。

→ [skills/write-readme/SKILL.md](skills/write-readme/SKILL.md)

---

## lean-pr

コードを読んでいない人が1分で把握できるPR本文を書く。

**The problem.** PR本文は2つの形で崩れる。1つは誰も読まない文章の壁。もう1つは、見出しは全部そろっているのに中身の形が決まっていない形で、変更点が図ではなく表になり、変更前と変更後の証拠がなく、マージが失敗したときに何が壊れるかも書かれない。ファイルツリーの表記のような細部は書き手が規則を覚えているかに依存するため、静かに何度も失敗する。

**What it does.** 優先順位を固定した書き方の型。見出しと順序はrepoのPRテンプレが勝ち、このSkillは各節の中の書き方を担う。入口はELI5、Summaryは文章ではなく視覚1つが本体、EvidenceはBefore／After、Merge DangerはDoor（戻せるか戻せないか）とBlast Radiusで書く。ファイルツリーは `diff` ブロックで書き、行頭の符号が各ファイルの変化の向きを、行末コメントが行数を表す。同梱のチェッカースクリプト（`scripts/check-pr-tree.mjs`、Node.js製で依存なし、フィクスチャのテスト付き）が、木をPRの実diffと突き合わせ、本文末尾のArtifact行の有無を確認し、見出しがrepoのPRテンプレ（無い場合はフォールバックの組）と合っているかも検査するため、符号や行数の間違い、木への載せ忘れ、テンプレ見出しの欠落はレビューではなくCIで落ちる。

**When to use it.** PRを作る、更新するとき、PR本文の下書きや直しをするとき。特に、見出しはテンプレで決まっているのに各節の中身の書き方が決まっていないrepoで使う。

**Requirements.** Node.js（同梱チェッカースクリプトの実行にだけ必要）。チェッカーの使い方に載せたコマンドではPRのファイル一覧の取得にGitHub CLI（`gh`）を使うが、スクリプト自体はローカルのgit範囲でも動く。

→ [skills/lean-pr/SKILL.md](skills/lean-pr/SKILL.md)

---

## 関連プロジェクト

- [muse-widgets](https://github.com/Hyd3-14/muse-widgets) — Muse のチャット内ウィジェットのための部品カタログ、雛形、検査ツールと、Skill `chat-intelligent-ui` のリポジトリ。Skill はカタログと一緒に育てるため、こちらには複製を持たずリンクだけを置く。
