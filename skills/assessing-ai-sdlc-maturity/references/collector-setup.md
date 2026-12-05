# 証拠収集器のセットアップ・互換性・実行準備

`SKILL.md` の手順 2（および書き込みなしモードの手順 6）で、以下の分岐に該当したときに参照する。

証拠収集器は 0.3.6 から Python 版（`templates/collect_evidence.template.py`。Python 3.8 以上・標準ライブラリのみ）が正である。jq・bash・grep・sed などのコマンドは使わず、Windows でも PowerShell・コマンドプロンプトからそのまま動く。0.3.5 までの bash 版（`templates/collect-evidence.template.sh`）は凍結しており、新しく生成するときは使わない。両者は同じ証拠 JSON を出す（`header.preflight` を除く。`tests/collector_parity_test.py` で検査している）ので、bash 版で取った過去の証拠 JSON とそのまま比べられる。

## 収集スクリプトの探索順序

1. エージェント向け指示書（`AGENTS.md` / `CLAUDE.md` / `GEMINI.md` / `.github/copilot-instructions.md` / `.github/instructions/*.instructions.md` 等）や README に書かれた収集スクリプトのパス
2. 標準パス（`scripts/ai-sdlc/collect_evidence.py`、`scripts/collect_evidence.py`、`.agents/collect_evidence.py`）
3. 旧版の bash 版の標準パス（`scripts/ai-sdlc/collect-evidence.sh`、`scripts/collect-evidence.sh`、`.agents/collect-evidence.sh`）。見つかったら下の「旧版（bash）収集器からの移行」に進む
4. 書き込みなしモードでの再評価なら、ベースラインの証拠 JSON の `header.config` と `header.skill_version` から再生成する（`header.skill_version` が 0.3.5 以前でも、`header.config` のキー名は同じなので Python 版のテンプレートに埋められる）

## 評価対象コミットと実行準備

実行前に、対象リポジトリの現在のブランチ、未コミットの変更（`git status --short`）、既定ブランチとのずれ（`git rev-list --count HEAD..origin/<既定ブランチ>`）、最後に fetch した日時を確かめる。

- 既定ブランチの最新と違えば、そのことをユーザーに知らせ、どれを評価するかを決める。
- 最新を評価するときは作業ツリーに触れず、`git fetch` のうえで `git worktree add <一時ディレクトリ> origin/<既定ブランチ>` で取り出し、そのディレクトリを対象に実行する（終了後に `git worktree remove` で片付ける）。
- 実行後に標準エラーへ既定ブランチとのずれ警告が出たら、この確認に戻る。
- 実行後は `header.evaluated_ref` を確認し、評価したブランチとコミットをレポートの「評価の対象」に書く。

## 既存収集器の互換性検査と救済

既存の収集スクリプト（または既存の証拠 JSON）を使う場合、実行前または採点前に `CRITERIA_VERSION` / `SKILL_VERSION`（JSON の `header.criteria_version` / `header.skill_version`）と本スキルの `criteria.md` の版、および必要な必須キー（`a.rule_files_count`, `a.rule_change_commits_window`, `i.agent_hooks_count`, `i.agent_permission_denies_count`, `k.coauthored_ratio_window`, `l.ai_pr_stats_window`, `header.evaluated_ref` 等）が揃っているかを検査する。

非互換または必須キーが欠落している場合は、次の順で対処する。

1. **更新**：通常モード（または書き込みなしモードの一時生成）なら、`header.config` 等の設定を引き継いで最新テンプレート（Python 版）から再生成して収集し直す。
2. **補完**：スクリプトを更新せず旧版 JSON を使う場合は、`references/evidence-keys.md` のクエリ等で取得できる欠落キーを補完し（`"supplemented": true`）、取得できないキーは「未収集」とする。
3. **保留**：判定に必須のキーが欠落し補完もできない項目はスコアを保留（または根拠不足として低い方を採り）し、評価の限界に旧版収集器の版と未収集キーを書く。

旧版収集器が出力した JSON の `header.criteria_version` / `header.skill_version` は書き換えず元の版番号を保持し、レポートの「評価の対象」と「評価の限界」で採点基準の版と収集器の版を分けて明記する。

## 旧版（bash）収集器からの移行

対象リポジトリに bash 版の `collect-evidence.sh` しか無い場合は、次の順で Python 版に置き換える。設定の値は引き継ぐので、証拠の値は変わらない。

1. **設定の取り出し**：bash 版の設定ブロック（`ADR_DIR="…"` などの 26 項目）の値を読む。bash 版を独自に拡張して変更履歴のフラグメント（`changelog.d/` 等）を数えていた場合は、Python 版の `CHANGELOG_FRAGMENT_DIR` に、そのディレクトリを指定する。それ以外に、スクリプトがプロジェクト固有に書き換えられていて設定ブロックの外にも独自の変更がある場合は、その差分をユーザーに示し、Python 版で同じ集計にする方法（設定値で表せるか、表せなければ移行を見送るか）を決める。
2. **生成**：下の「初回スキャフォールド」の手順 4 と同じく、`templates/collect_evidence.template.py` の `CONFIG` に手順 1 の値を埋めて生成する。正規表現と find の式は同じ書き方のまま使える。
3. **一致の確認**：移行前後で、同じコミットに対して両方を実行し、`header.preflight` と取得時刻以外が一致することを確かめる（例：`tests/collector_parity_test.py` と同じ比べ方。違いがあればユーザーに示す）。
4. **置き換え**：指示書・README に書いた収集スクリプトのパスと起動コマンド（`bash …` → `python3 …`）を書き換え、bash 版を削除する。書き込みなしモードでは、対象リポジトリの外に Python 版を生成して使うだけにし、置き換えない。

## 初回スキャフォールド

対象リポジトリに収集スクリプトが無い場合、次の順で生成する。

1. **対象リポジトリの構成調査**：主要言語、テストランナーとテストファイルの命名、pre-commit・タスクランナー・CI の定義、デプロイ用ワークフロー、ADR ディレクトリ、変更履歴ファイル、エージェント向けルールの変更履歴とルールファイル、設計・運用ドキュメントのディレクトリ、ラベル体系、AI エージェントのコミット署名、AI レビュアーと PR 作成 AI エージェントのログインを調べる。
2. **既定正規表現の誤一致確認**：既定値の正規表現が誤って一致しないか確かめる。特にデプロイ系ワークフロー既定値の `release` はリリースブランチ保護等にも一致しやすいため、一致一覧を確認し必要なら `DEPLOY_WORKFLOW_REGEX` を絞る。カバレッジ下限（JVM なら JaCoCo・Kover の設定ファイル）とテストファイル命名も同様に確かめる。
3. **配置先の確認**：ユーザーに配置先のパスを確認する（既定：`scripts/ai-sdlc/collect_evidence.py`）。対話できない実行（クラウドセッション、CI 等）で応答が無いときは既定パスを使い、結果の報告にそのパスを書く。
4. **テンプレートからの生成**：`templates/collect_evidence.template.py` を読み込み、設定ブロック（`CONFIG`）の `{{...}}` を手順 1〜2 の値に置き換えてスクリプトを生成する。改行コードは LF で書き出す。該当が無い項目は空文字（既定値が使われる）にする。値は `r'''…'''` の中に書くので、`'''` を含めたり末尾を `\` にしたりしない（それ以外の引用符・`\` はそのまま書ける）。埋めていない `{{...}}` が残っていると、スクリプトは既定値を使い、標準エラーに警告を出す。ヘッダーの著作権・ライセンス表示（MIT）はそのまま残す。
5. **指示書への記録**：配置先のパスを、そのリポジトリがエージェント向けに使っている指示書（無ければ README）に 1 行記録する（例：`- AI-SDLC 成熟度アセスメントの証拠収集スクリプト: \`python3 <指定パス>\``）。書き込みなしモードでは記録しない。
6. **改行コードの固定（任意）**：Python 版は CRLF でも動くので必須ではない。差分を減らしたいときは、`.gitattributes` に `<指定パス> text eol=lf` を 1 行加えることをユーザーに提案する。承認が無いとき・書き込みなしモードでは加えない。

## 書き込みなしモードと外部リポジトリ取得

引数に `書き込みなし` / `no-write` が指定された場合、または対象リポジトリに依頼範囲外のファイルを変更しない規約がある場合は、次の制約で実行する。

- スクリプトは対象リポジトリの外（一時ディレクトリやエージェント作業用ディレクトリ）に生成し、対象リポジトリのパスを引数に渡して実行する。
- 指示書や README へのパス記録（上記ステップ 5）は行わない。設定値は証拠 JSON の `header.config` に残るため、次回は同じ値でテンプレートから再生成できる。
- レポートと証拠 JSON は GitHub へ書き込まず、対象リポジトリ外のユーザー指定場所へファイルとして保存する（ファイル名は `SKILL.md` 手順 6 を参照）。
- 外部リポジトリを一時ディレクトリ等へ clone して評価する際、対象が Git LFS を利用していると環境によって checkout が中断することがあるため、`GIT_LFS_SKIP_SMUDGE=1 git clone --depth 100 <URL> <一時ディレクトリ>`（または `git -c filter.lfs.required=false checkout`）で取得する。

## Windows

Windows では、PowerShell・コマンドプロンプト・Git Bash のどこからでも、Python で起動する（`py -3 <パス> <対象> …`。`python3` が Microsoft Store を開くだけのときは `py -3` か `python` を使う）。WSL でも動くが、その場合は Linux と同じ扱いになる。

- **プリフライト**：収集スクリプトは最初に git（2.22 以上）・gh の有無を検査し、結果を `header.preflight` に記録する。git が無いか古ければ何も収集せず、導入コマンド（`winget install --id Git.Git -e`）を示して終了コード 3 で止まる。Python 3.8 より古いときも終了コード 3 で止まる（Python が無ければ `winget install --id Python.Python.3.12 -e`）。gh が無いときは止まらず、GitHub 由来のキーを `null`（未取得）にして続ける（`winget install --id GitHub.cli -e` のあと `gh auth login`）。
- **文字コード**：証拠 JSON は UTF-8 で書き出す。ただし PowerShell は外部コマンドの出力を、リダイレクト（`>`）やパイプ（`| Out-File`）の途中でコンソールのコードページとして読み直すため、日本語の値が化けることがある。Windows では `--out evidence.json` を付け、スクリプトにファイルへ直接書かせる（`py -3 <パス> <対象> --scoring-model <版> --out evidence.json`）。
- **パスの書き換え**：Git Bash（MSYS）は `/` で始まる引数を `C:/Program Files/Git/...` に書き換えることがある。収集スクリプトは gh に `/` で始まる引数を渡さないので影響を受けない。エージェントが補完クエリを手で打つときは、`gh api repos/<owner>/<name>/...` のように先頭の `/` を付けずに書く。
- **検算**：`scripts/verify_assessment.py` も Python 3.8 以上の標準ライブラリだけで動く。起動コマンドは収集スクリプトと同じ。

## ヘッダー確認と例外対応

`evidence.json` 取得後、`header` の各項目を確認し該当する手順を実行する（各フィールドの定義は `references/evidence-keys.md` を参照）。

- **改名・リダイレクト**（`header.repository_input` ≠ `header.repository`）：スクリプトは `repos/<owner/name>` の `.full_name` で正式名を解決する。必要なら環境変数 `GH_REPO=<owner/name>` で明示して再実行し、レポートの「評価の対象」に旧名も併記する。
- **取得失敗**（`header.collection_errors` が非空）：一時的な失敗が多いためまずスクリプトを再実行する。`header.gh_available` が `false` なら `header.preflight.gh_unavailable_reason` を読み、`gh auth status` とリモートを確認する。
- **採点モデル**（`header.scoring_model` が `null`）：`--scoring-model` を付け忘れている。再実行するか、レポートの「評価の対象」に採点したモデルの版を書く。
- **`gh` を使えない環境**：まず公式リリースから `gh` バイナリを用意し `GH_TOKEN` で認証できないか試す。用意できなければ `references/evidence-keys.md` の「GitHub MCP・検索 API で補完するときのクエリ」を必読のうえ、GitHub MCP または REST API（`curl` + `GH_TOKEN`）で `null` のキーを補完する。件数だけが要るキーは `per_page=1` で取得して `total_count` のみを読む。補完したキーに `"supplemented": true`、近似値には `"approximation": "<方法>"` を付け、一覧を評価の限界に書く（GraphQL 遮断自体は REST 自動フォールバックがあるため補完理由にならない）。
- **休眠リポジトリ**（`header.last_commit_date` < `header.window.start`）：集計期間の指標は 0 や `null` になる。集計期間を広げて再実行するか（`--window-days`）、そのままにするかをユーザーに確認し、選んだ方針をレポートに書く。
- **単独メンテナ**（`header.single_author`）：`false` でも `header.authors_top5` が同一人物の別名に見えるときはユーザーに確認してから `criteria.md` の N/A 注記を当てる。
