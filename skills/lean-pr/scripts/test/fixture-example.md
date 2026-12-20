## 変更点

```diff
 .github/
+├── PULL_REQUEST_TEMPLATE/
+│   └── default.md            # +49 新規。基準になるテンプレ（自動読み込み用と同一内容）
+├── pull_request_template.md  # +49 新規。同上
+├── labels.yml                # +34 新規。review:* 4種と agent:* 4種の宣言
+├── repo-baseline.yml         # +14 新規。採用範囲の宣言（profile: base、最小ベースラインのみ）
 └── workflows/
+    └── pr-body-check.yml     # +31 新規。PR本文の6見出しの有無を検査
+AGENTS.md                     # +1 -0 PR作成時の規則
```

Artifact: none (body-suffices)
