# 変更履歴

このプロジェクトは [Semantic Versioning](https://semver.org/lang/ja/) に従います。スキル本体と判定基準シートは 1 つの版番号を共有します。`criteria.md` の判定基準を変えたときは、以前の採点と比較できなくなるので、少なくともマイナーバージョンを上げます。patch だけが違う版どうしの採点は比較できます。

## [0.3.8] - 2026-12-08

検算スクリプト `verify_assessment.py` で、保留の項目を扱えるようにし、項目ごとの根拠（運用証拠・質的条件の 3 要素・外部運用の確認状態）の欠けを警告するようにしました。文章の完了条件だけでは、手動確認や `gh run list` の確認を省いたまま採点を終えることを防げなかったためです。`criteria.md` の基準文言も証拠キーも変えていないため patch バージョンとし、0.3.0〜0.3.7 の採点と比較できます。

### 追加

- `verify_assessment.py --items <items.json>`：項目ごとの補足（`freeze_result.py --items` と同じファイル）を検査し、`item_checks.warnings` に出す。レベル 3 以上の運用証拠の欠落・不足（存在だけのキー、`skipped`・`action_required` のみ、未取得のキー）・代替証拠（PR ステータスのみ）、M≥3・L≥4・O≥3 の 3 要素（出どころ・対象期間・判定）の欠けと廃止済み指標、外部運用の確認状態の欠け、保留・N/A の理由の欠けを警告する。`--items` を省略しても補足が無いものとして検査する。警告では終了コードを変えない。
- `items.json` の欄 `operational_evidence`（`gh_run_list`・`pr_status`・`evidence_key`）と `qualitative`（`source`・`period`・`judgement`・`retired`）。`external` に `未回答`・`問いかけ未実施` を加えた（非対話の実行を警告にしない）。
  - `evidence_key` は、その項目自身の窓内の実績キー（名前に `_window` を含むキーと `f.deploy_runs`・`g.incident_labeled_issues_count`・`m.user_research_issues_count`）だけを数え、証拠 JSON の値が 0・空・`skipped` だけのとき、`l.ai_pr_stats_window`・`l.pr_review_stats_window` で PR はあっても AI の関与・レビューが 0 件のときは不足とする（ほかの項目のキーや値 0 のキーで警告を消せないようにするため）。F（デプロイ）は `success` が 1 件以上要る。
  - `retired`（廃止済みのゲート・指標）は M・L・O に限らず、レベル 3 以上の全項目で警告する。
  - 書式の誤り（欄の型の違い・負の件数など）はエラーにし、`freeze_result.py` も同じ書式検査を通す。
- `references/item-notes.md`：`scores.json` と `items.json` の書式、保留の集計規則、警告の意味と対処。

### 変更

- `verify_assessment.py`：スコアの `null` を保留として受け付ける。保留は N/A と同じく集計から除くが、`pending_items` に分けて出し、全体・軸に `provisional`（保留が確定すると最小値が下がりうる）を付ける。すべて保留の軸は `null`、すべて N/A の軸は `"N/A"` で区別する。確定した項目が 0 件でも保留があればエラーにしない。
- `freeze_result.py`：保留を `"N/A"` に置き換えて集計していたのをやめ、`verify_assessment.py` の集計をそのまま使う（凍結結果の `summary` に軸ごとの `pending_items`・`provisional` が加わる）。
- `SKILL.md`：手順 3 で `scores.json`・`items.json` に記録し、手順 4 で `--scores --items --evidence` を検算して警告を解消（または評価の限界に記載）することを完了条件にした。保留項目があるときに `--evidence` だけで検査する回避策を削除した。
- `templates/report.template.md`：結論に「保留にした項目」の行、評価の限界に「保留にした項目」と「検算で消せなかった警告」を加えた（見出しと表の列は変えていない）。

## [0.3.7] - 2026-12-06

`advising-ai-sdlc-improvements` を実際のリポジトリで初めて回したときに、つまずいた点を直しました。`criteria.md` の基準文言も証拠キーも変えていないため patch バージョンとし、0.3.0〜0.3.6 の採点と比較できます。凍結結果の形（`ai-sdlc-assessment-result/1`）には欄を足しただけなので、0.3.5・0.3.6 で凍結した結果もそのまま助言に使えます（現在の値が無いだけ）。

### 追加

- `freeze_result.py`：項目ごとに、参照する証拠キーと根拠にした証拠キーの現在の値を `items.<項目>.evidence_values` に写す。改善アドバイスで成功の判定の閾値を現在の値から決められるようにするため。所見・解釈は入れない。
- `check_advice.py --show-items`：問診の前に示す項目の表（記号・名前・現在の点・全体の最小値の印・次のレベルの基準文・現在の値）を出す。項目を記号だけで尋ねると、本人が「どの項目が何だったか」を思い出せず、目指す状態に答えられなかったため。
- `check_advice.py --init`：ハッシュを埋めた施策が空の `advice.json` を書き出し（既にあれば上書きせず終了コード 2）、続けて検査して候補の項目を出す。手作業で 2 つのハッシュを埋めていた手間をなくす。
- 問診の `observed_problems`（いま起きている問題と、近い項目）：申告された項目の遅延コストの代理値に 1 足す（代理値は 1〜4 になる）。項目への対応づけを助言する側がしたときは、本人が認めるまで `inferred`。
- 候補の項目の `current_values`、施策の順位の `dependents`（後の施策が依存する数）を出力に加えた。
- 警告 `success-threshold`：成功の判定に閾値（数値か比較の式）が無い。警告 `order-tie`：優先度が同点のときの並べ方（`dependents`、次に代理値の大きい方を先に）に反している。
- `templates/action-issue.template.md`：施策を 1 件の Issue にするときの雛形（背景・やること・受け入れ基準・中止の条件・決める人・範囲外）。

### 変更

- `SKILL.md`「新しいコンテキストで動く」を 2 つに分けた。読まないものは採点の物語（採点の会話・所見・証拠 JSON）に限り、施策を具体的にするために対象リポジトリの現状（ワークフロー・Issue・手順書）は読んでよいと明記した。読まないと、施策が基準文の言い換えだけになったため。
- `SKILL.md` 手順 5：Issue は公開範囲が広いことが多いので、プロファイルから決めた閾値は元の予算・人数・時間を逆算できる形で書かない。
- `references/questionnaire.md`：幅のある答えは下限を使う、金額は月あたりで尋ねる、を加えた。
- `references/theory.md`：遅延コストの代理値に「観測された問題」を加え、同点の並べ方を書いた。

## [0.3.6] - 2026-12-05

証拠収集スクリプトを bash + jq から Python に移植し、Windows でも Git Bash・jq なしで動くようにしました（[kemsakurai/my-global-agent-config#148](https://github.com/kemsakurai/my-global-agent-config/issues/148)）。`criteria.md` の基準文言も証拠キーも、証拠の値も変えていない（`header.preflight` を除き bash 版と同じ JSON を出すことを差分テストで確かめた）ため patch バージョンとし、0.3.0〜0.3.5 の採点と比較できます。

### 追加

- `templates/collect_evidence.template.py`：証拠収集スクリプトのテンプレート（Python 3.8 以上・標準ライブラリのみ）。git・gh だけを外部コマンドとして呼び、jq・bash・grep・sed・find を使わない。gh には `--jq` を渡さず、生の JSON を Python で集計する。
  - 設定ブロックはスクリプト内の `CONFIG` 辞書。キー名は bash 版と同じで、値は `r'''…'''` に書く。bash 版の `header.config` の値をそのまま埋められる。埋めていない `{{...}}` が残っていれば既定値を使い、警告を出す。
  - `TEST_FILE_FIND_EXPR` の find の式（`-name` / `-iname` / `-path` / `-ipath` / `-regex` / `-o` / `-a` / `!` / `( )`）を Python で解釈する。解釈できない述語は終了コード 1 で止める。正規表現の POSIX 文字クラス（`[[:space:]]` 等）は Python の re で読める形に置き換える。
  - 設定 `CHANGELOG_FRAGMENT_DIR`（任意）：変更履歴を PR ごとのフラグメント（`changelog.d/` 等）に分けているリポジトリで、直下の `.md`（README・index・template を除く）の数を `n.changelog_lines` に、その中の定量的な改善の行を `o.changelog_measurement_lines_count` に足す。空なら値は変わらない。bash 版を独自に拡張して同じことをしていたリポジトリ（scrum-graph.dev）が、移行で証拠を失わないようにするため。
  - `--out <ファイル>`：証拠 JSON をファイルに UTF-8 で直接書く。Windows の PowerShell はリダイレクト・パイプの途中で外部コマンドの出力をコードページとして読み直し、日本語の値を化けさせるため。
  - プリフライトは Python 3.8 以上と git 2.22 以上を検査し、足りなければ終了コード 3 で止まる。`header.preflight` は `runtime`（`"python"`）・`python_version` を持ち、`bash_version`・`jq_version` は無くなった。`platform` は `sys.platform`。
  - 同じ設定ブロックの名前・テンプレートのほか、移行中に同じリポジトリに残っている bash 版の収集器（`collect-evidence.sh`）も、設定ファイルの検索から外す。
- `tests/collector_test.py`：Python 版の回帰テスト。`template_test.sh` の検査をすべて同じ期待値で移植し、`--out`・テンプレートのままの実行・解釈できない find の式・古い git のプリフライトを加えた。jq・bash なしで動き、CI の Windows では PowerShell から実行する。
- `tests/collector_parity_test.py`：Python 版と bash 版が同じ証拠 JSON（`header.preflight` と取得時刻を除く）と同じ警告を出すかの差分テスト。fixture（偽の gh の 6 つの振る舞い・匿名化・改名・休眠・窓の変更）に加え、`--real <path>` で実在のリポジトリを本物の gh で比べる。CI ではこのリポジトリ自身を比べる。
- `tests/fake_gh.py`・`tests/collector_fixture.py`：偽の gh（Python。`--jq` が付いたときは本物の jq で評価するので bash 版にも使える）と、fixture リポジトリの作成を共通化した。
- `references/collector-setup.md`：`## 旧版（bash）収集器からの移行` 節（設定の取り出し・生成・一致の確認・置き換え）を加えた。

### 変更

- `SKILL.md` 手順 2：起動を `python3 <パス> …`（Windows は `py -3`）にし、終了コード 3 の意味を「Python 3.8 以上・git 2.22 以上の不足」に改めた。bash 版しか無いときの分岐を加えた。
- `references/collector-setup.md`：探索順序（Python 版の標準パス `scripts/ai-sdlc/collect_evidence.py` を先に、bash 版の標準パスは移行の入口として後に）、初回スキャフォールド（Python 版テンプレートから生成。`.gitattributes` の LF 固定は任意に）、`## Windows` 節（Git Bash・jq の導入・CRLF・jq の改行の注意を外し、`py -3` での起動・文字コード・`--out` に書き換え）を更新した。
- `references/evidence-keys.md`：`header.preflight` の形と説明を Python 版に合わせた。
- `templates/collect-evidence.template.sh`：凍結した。差分テストの比較対象としてだけ残し、新しい証拠キーは足さない。次の minor 版で削除する。
- `tests/consistency_test.sh`：版番号と証拠キーを Python 版のテンプレートから読み、凍結した bash 版とも一致することを検査する。
- CI：Python 版の回帰テスト（Ubuntu・Windows の PowerShell）と差分テスト（Ubuntu）を加えた。
- README：必要なものから `bash`・`jq`・`curl` を外し、収集スクリプトの既定のパスと構成図を更新した。

## [0.3.5] - 2026-12-05

改善アドバイス用のスキル `advising-ai-sdlc-improvements` を加え、採点と助言を分けました（[kemsakurai/my-global-agent-config#147](https://github.com/kemsakurai/my-global-agent-config/issues/147)）。`criteria.md` の各レベルの基準文言は変えていないため patch バージョンとし、0.3.0〜0.3.4 の採点と比較できます。

### 追加

- `skills/advising-ai-sdlc-improvements/`（新しいスキル）：凍結した採点結果（`assessment-result.json`）とチームの文脈プロファイル（`context-profile.json`）から、改善施策の順序と進め方を助言する。採点の再計算・判定基準の再解釈・昇格の断言をせず、申告（`declared`）でない回答に頼る前提は未確認として明記する。新しいコンテキストで動かし、採点の会話やレポートの所見は読まない。
  - 骨格は Evidence-Based Management（EBM）に拠る：戦略的ゴール・中間ゴール（良くしたい KVA と、項目ごとに目指す状態を意図として申告）・即時戦術ゴール（施策）の 3 段、施策を仮説として書き成功の判定を先に決める実験のループ、悪化を見張る指標と中止の条件、次回の助言での結果の記録（`followup`）。
  - 施策の順序は、遅延コストの代理値（申告との重なり＋全体の最小値の項目か）÷ 規模で決まったとおりに計算する。遅延コストと制約理論を参考にした設計上の選択で、理論から導いたものではないことを明記した。
  - `references/theory.md`：助言の理論的な根拠と限界（EBM から取り入れたもの、採点が測るのは能力でアウトカムではないこと、項目と KVA の対応、並べ方、外の判断が要る施策を分ける理由、根拠の強さ）。
  - `references/kva-map.json`：判定基準シートの項目と EBM の重要価値領域（CV・UV・T2M・A2I）の対応（設計上の対応づけ）。
  - `references/questionnaire.md`：他チームが説明なしで答えられる問診票（13 問、すべて「分からない」可）と、プロファイルの保存先・公開範囲の決まり（既定では対象リポジトリにも公開の Issue にも書かない）。
  - `references/advice-format.md`・`templates/advice.template.md`・`templates/context-profile.template.json`：助言とプロファイルの形。
  - `scripts/check_advice.py`：候補の項目と施策の優先度を計算し、助言の制約違反を機械的に検査する（凍結した結果・プロファイルのハッシュの一致、スコアを書き換える欄の禁止、「G が 3 に上がる」を含む昇格の断言の検出、候補外・N/A・保留・「上げなくてよい」と申告された項目への施策の禁止、仮説・成功の判定・中止の条件・KVA・決める人・規模の必須、優先度の順、証拠キーの実在、前提と申告の対応、前回の施策の結果、「やらない方がよいこと」の欄。規模の合計が使える時間を超えたら警告）。
- `THIRD_PARTY_NOTICES.md`：Scrum.org の EBM Guide（CC BY-SA 4.0）を、設計の根拠として参照していることを追記した（ガイドの文章は収録していない）。
- `assessing-ai-sdlc-maturity/scripts/freeze_result.py`：採点結果を凍結する。スコアと根拠にした証拠キーに、証拠 JSON の sha256 と、`criteria.md` から機械的に取り出した項目ごとの「参照する証拠キー」と次のレベルの基準文（原文）を添える。所見・物語は入れない。証拠 JSON と `criteria.md` の版（major・minor）が違えば止まる。
- `tests/advising_test.sh`：凍結と制約検査の回帰テスト。CI（Ubuntu・Windows）で実行する。

### 変更

- `assessing-ai-sdlc-maturity/SKILL.md`：手順 5 で採点結果を凍結し、手順 6 の最後に改善アドバイスの希望を尋ねるようにした（希望されたら新しいコンテキストで起動し、凍結ファイルのパスだけを渡す）。自己生成物の除外に、改善アドバイスの出力（`advice-*`）と文脈プロファイルを加えた。
- `tests/consistency_test.sh`：すべてのスキルの SKILL.md について、相対参照（`python3 scripts/…` 形式のコマンドを含む）・見出しアンカー・`name` とディレクトリ名の一致・plugin.json への登録を検査するようにした。テンプレートの JSON の妥当性も検査する。
- README：スキルの一覧、改善の助言を受ける手順、ユーザースキルとして入れるときの symlink、構成図を更新した。

## [0.3.4] - 2026-12-05

Windows で動かせるようにし、採点の揺れを測って扱えるようにしました（[kemsakurai/my-global-agent-config#146](https://github.com/kemsakurai/my-global-agent-config/issues/146)）。`criteria.md` の各レベルの基準文言は変えていないため patch バージョンとし、0.3.0〜0.3.3 の採点と比較できます。

### 追加

- `collect-evidence.template.sh`：起動時のプリフライト検査を加えた。git（2.22 以上）・jq が無ければ何も収集せず、OS に合った導入コマンド（Windows は `winget install --id jqlang.jq -e` 等）を示して終了コード 3 で止まる。gh が無いときは警告して続ける。検査結果は `header.preflight`（`platform`・`windows`・`bash_version`・`git_version`・`jq_version`・`gh_found`・`gh_unavailable_reason`）に記録する。
- `collect-evidence.template.sh`：`--scoring-model <版>` を加え、採点するモデルの版を `header.scoring_model` に記録するようにした。
- `scripts/score_agreement.py`：同じ証拠 JSON を独立に複数回採点した結果から、項目別の幅（`spread`）・完全一致率・±1 一致率・二次重み付き Cohen's κ を求める。正解スコアがあれば `--reference` で比べられる。
- `references/reassessment.md`：再現性測定の手順（独立の新しいコンテキストで 3 回以上採点し、一致度と不安定項目を親 Issue に記録する）を加えた。
- `references/collector-setup.md`：`## Windows` 節（Git Bash・jq の導入・CRLF・MSYS のパス書き換え・Python の起動コマンド）と、初回スキャフォールドで `.gitattributes` に `<パス> text eol=lf` を加える提案の手順を加えた。
- `.gitattributes`：スクリプトとスキル本文を LF で取り出すようにした。
- `collect-evidence.template.sh`：Windows を検出したら `jq` を `jq -b` に差し替える（ネイティブの `jq.exe` が CRLF を出して値の末尾に `\r` が付くのを防ぐ）。
- CI：`windows-latest`（Git Bash、`core.autocrlf=true`）で全テストを実行するジョブと、必要なコマンドが無い環境でプリフライトが正しく止まることのテストを加えた。

### 変更

- 検算スクリプトを `scripts/verify-assessment.sh`（bash + jq + awk）から `scripts/verify_assessment.py`（Python 3.8 以上・標準ライブラリのみ）に移植した。引数と出力の形は同じで、BOM 付きの JSON も読める。`verify-assessment.sh` は削除した。
- 集計から**平均を外した**（`verify_assessment.py` の出力の `overall.mean` / `overall.mean_formatted`、レポートの「全項目の中央値（平均）」）。スコアは順序尺度（−1〜5）で、平均は意味を持たないため。中央値と最小値（階層準拠）を正とする。
- `SKILL.md`：収集スクリプトは常に `bash <パス>` で起動し、`chmod +x` に頼らないようにした。レベル 3 以上へ上げる推奨アクションの受け入れ基準に、集計期間内の運用実績の閾値を必ず 1 つ以上入れるようにした（存在キーだけの体裁作りを防ぐ）。
- `references/reassessment.md`：再評価で、参照する証拠キーが変わっていない変動や再現性測定の幅以内の変動を「変化」と断定せず「揺れの範囲」として分けるようにした。従来の「校正」（同一 HEAD の 2 回目以降の採点）は較正ではないので「同一 HEAD の再採点」に改めた。
- `templates/report.template.md`：「評価の対象」に「採点したモデル」行、「評価の限界」に「採点の再現性」を加えた。

## [0.3.3] - 2026-11-25

`SKILL.md` の構造を整理し、重複の削減・分岐別リファレンスへの分割・各手順の完了条件の明文化を行いました。`criteria.md` の各レベルの基準文言は変えていないため patch バージョンとし、0.3.0〜0.3.2 の採点と比較できます。

### 変更

- `skills/assessing-ai-sdlc-maturity/SKILL.md`：三重重複していた「クイックリファレンス」「よくある間違い」を廃止して固有ルールを手順内へ統合し、核心ガードレール 8 項目を該当手順に 1 行ずつ残留。各手順（1〜6）にチェック可能な完了条件を追加し、保留項目があるときの `verify-assessment.sh --evidence` 単独実行ルールと相対参照の基準（スキルディレクトリ）を明記した。
- `skills/assessing-ai-sdlc-maturity/references/collector-setup.md`（新設）：収集スクリプトの探索順序、評価対象コミット確認、既存収集器の互換性検査と救済、初回スキャフォールド、書き込みなしモードと外部 clone（Git LFS 対策）、ヘッダー確認と例外・対話手順を集約した。
- `skills/assessing-ai-sdlc-maturity/references/reassessment.md`（新設）：フレームワーク差分確認（手順 1 から初回・3 か月以上経過時に明示参照）、再評価、校正の手順を集約した。
- `README.md` / `README.ja.md`：構成図に新設参照ファイルを追加した。
- `tests/consistency_test.sh`：`SKILL.md` 内の相対参照ファイル（引数付きコマンド表記を含む）および `#見出し` アンカーの実在チェックを追加した。

## [0.3.2] - 2026-11-20

Private リポジトリ（`kemsakurai/scrum-graph.dev`、旧名 `scrum-guides`）での 11/16 実証評価（[kemsakurai/scrum-guides#4288](https://github.com/kemsakurai/scrum-guides/issues/4288)）のフィードバックに対応しました。`criteria.md` の各レベルの基準文言自体は変えていないため patch バージョンとし、0.3.0 / 0.3.1 の採点と比較できます。

### 追加

- `skills/assessing-ai-sdlc-maturity/scripts/verify-assessment.sh`（およびテスト `tests/verify_assessment_test.sh`）を加えた。16 項目（A〜P）のスコアから N/A を除いた全体の中央値・平均・最小値（階層準拠）と軸別サマリを自動計算・検算し、証拠 JSON の未取得キー（`value == null`）・取得上限到達（`value >= limit`、`f.deploy_runs` のワークフロー別合計等）・件数矛盾（`c.adr_count < p.adr_recent_count_window` 等）を検出する。
- `header.repository_input` を追加し、改名・リダイレクトされたリポジトリの入力名と解決後の正式名（`header.repository`）を追跡できるようにした。
- `SKILL.md`：既存のプロジェクト収集器を使う際の互換性検査（`header.criteria_version` / `header.skill_version` と必須キーの確認、更新・補完・保留の判断手順、証拠 JSON の版番号を手で書き換えて整合したように見せない規定）を加えた。
- `criteria.md` / `SKILL.md` / `templates/report.template.md`：手動確認が必要な質的条件（M・L・O 等）の証拠形式（出どころ・対象期間・判定の 3 要素）と、廃止済みゲート・指標（例：`pbi-lint` 廃止）の過去実績だけで現在の運用レベルを上げない採点ルールを明記した。

### 修正

- `collect-evidence.template.sh`：疎通確認の `repos/<owner/name>` が返す `.full_name` でリポジトリ正式名を解決し、以降の検索・一覧・Actions・`gh pr list`（`-R` 明示）をすべて正式名へ向けるようにした。環境変数 `GH_REPO` による明示指定にも対応した。
- `collect-evidence.template.sh`：GraphQL（`gh pr list`）失敗後の REST フォールバック（`l_merged_prs_rest`）で、検索 API の PR 一覧が取得できた後に PR ごとの詳細（`additions` / `reviews`）が部分失敗した場合、取得済みの `l.pr_authors_window` は保持し、詳細が欠けた `l.pr_review_stats_window` と `l.ai_pr_stats_window` だけを `null` と `error` にする（0 にしない）ようにした。

## [0.3.1] - 2026-10-23

README を英語にし、GitHub の外で運用している工程を評価の最後にユーザーへ尋ねるようにした。`criteria.md` の判定基準の文言は変えていないので、patch バージョンとした。0.3.0 の採点と比較できる。

### ドキュメント

- `README.md` を英語にし、日本語版を `README.ja.md` に移した。両方の冒頭に相互リンクを置いた。スキル本体・判定基準・レポートは日本語のまま。

### 追加

- 採点の後に、G・H・M・N・O・P のうち GitHub 上に証拠が取れなかった項目について、外部での運用を 1 回まとめて尋ねる手順を加えた。回答は採点表の「外部運用」列に `申告あり` / `申告なし` として書き、スコアは変えない。再評価では前回の回答を示して変わったかを尋ねる。対話できない実行では尋ねず、評価の限界に「未確認（問いかけ未実施）」と書く。
- レポートの雛形の結論に、`申告あり` の項目の行を加えた（見出しと列は変えていない）。
- 引数の英語の別名 `reassess`（`再評価`）と `no-write`（`書き込みなし`）を加えた。
- `tests/consistency_test.sh` に、2 つの README の `##` 見出しの数の一致と、相互リンクの存在の検査を加えた。

## [0.3.0] - 2026-09-25

private の大規模モノレポ（Java / Kotlin、`gh` なし、書き込みなし、Claude（Cowork）のクラウドセッション）での利用者フィードバック（[kemsakurai/scrum-guides#2234](https://github.com/kemsakurai/scrum-guides/issues/2234)）に対応しました。`criteria.md` に外部運用の申告と、B・H のレベル 1〜2 の充足例を加えたので、minor バージョンを上げました。各レベルの行の文言は変えていませんが、B のレベル 1 は充足例によって判定が厳しくなります（下の「判定基準」）。0.2.x の採点と比べるときは、B のスコアと、下の「証拠の値が変わるキー」の影響を確かめてください。

### 判定基準（`criteria.md`）

- 「外部運用の申告」を加えた。GitHub の外で運用していると申告された項目は、スコアを変えずに採点表の「外部運用」列に `申告あり` と出どころを書き、「本当に無い 0」と「外にあるので見えない 0」を区別する。
- B（要件定義）と H（データ管理）に、レベル 1〜2 の充足例と非充足例を加えた（H はリポジトリの種類ごと）。境界的なときは低い方を採り、理由を書く。
- **採点ルールの変更（B のレベル 1）**：Issue テンプレートがあっても、AI に要件を渡すことを想定した形跡が無ければ 1 にしない（テンプレートの存在だけでは 1 にしない）と明記した。0.2.x でテンプレートの存在だけを根拠に B を 1 としていた採点は、0.3.0 では 0 になりうる。再評価で B が下がったときは、この変更によるものか、実態の変化によるものかを分けて書く。

### 修正

- ファイルの有無と中身を、git で追跡されているファイルだけで判定するようにした。0.2.x は作業ツリーを見ていたので、ローカルにしかない未追跡の指示書などを「存在する」と数えていた。
- PR テンプレート・Issue テンプレートを、GitHub が使う 3 か所（ルート・`docs/`・`.github/`）で、ファイル名の大文字小文字を問わずに探すようにした。0.2.x は `.github/` しか見ておらず、ルートのテンプレートを見落としていた。

### 追加

- 出力 JSON のヘッダーに、`evaluated_ref`（評価したブランチ・コミット、既定ブランチとその遅れ、最終 fetch 日時、未コミットの変更の有無）、`framework_checked_at`（上流フレームワークとの差分を確認した日。`--framework-checked-at` で渡す）、`config`（設定ブロックに埋めた値）を加えた。既定ブランチから遅れている、既定ブランチ以外を評価している、未コミットの変更があるときは、標準エラーに警告を出す。
- 証拠キーを 6 つ加えた（44 → 50）。
  - `a.rule_files_count`：識別子付きのルールファイル（Cursor の `.mdc`、Copilot のパス別指示書など）の数
  - `a.rule_change_commits_window`：窓内に指示書・ルール・ルール履歴のパスを変えた既定ブランチのコミットの数。`.claude`・`.agents` 等はディレクトリごと対象なので、スキルや設定ファイルだけを変えたコミットも数える。ラベルや Issue フォームは見ない（ラベルで管理している運用は、`references/evidence-keys.md` の検索クエリで件数を添える）
  - `i.agent_hooks_count`・`i.agent_permission_denies_count`：Claude Code / Gemini CLI の `settings.json` の `hooks` と、`permissions.deny` のルール数
  - `k.coauthored_ratio_window`：窓内の、マージコミットを除いたコミットに限った AI 関与率（全履歴の `k.coauthored_ratio_lower_bound` は、歴史の長いリポジトリで極端に小さく出る）
  - `l.ai_pr_stats_window`：窓内にマージされた PR のうち、AI エージェントが作った件数、AI のレビュアーが付いた件数、AI のレビューの後に人が承認した件数
- 設定ブロックに `RULE_FILES_REGEX`・`AI_REVIEWER_REGEX`・`AI_AGENT_LOGIN_REGEX` を加えた。
- `a.skills_count` の探索対象に `.github/skills` を、テストファイルの既定の命名に `*Test.kt` を、カバレッジ下限の既定の探索に `build.gradle(.kts)` / `pom.xml` と JaCoCo の `jacocoTestCoverageVerification`・`violationRules`、Kover の `koverVerify` を加えた。
- `templates/report.template.md`（レポートの雛形）を加えた。項目別の表に「外部運用」列がある。
- `references/evidence-keys.md`：`gh` を使えない環境で GitHub MCP や検索 API で補完するときの、キーごとのクエリ集を加えた（件数は 1 ページ 1 件で取り `total_count` を読む）。近似した値に付ける `"approximation": "<方法>"` の規約を加えた。
- `SKILL.md`：
  - 実行前に既定ブランチとのずれを確かめ、最新を評価するときは一時的な worktree に取り出す手順
  - 「書き込みなしモード」（スクリプトを対象リポジトリの外に生成し、指示書にも GitHub にも書き込まない）
  - ベースラインをファイル（`assessment-<評価日>.json` / `.md`）に保存する方法と、`再評価 <パス>` での再評価
  - Actions の実行結果を取れないときの、運用の証拠の強さの順位（実行結果 > PR のステータス > ワークフローの定義）
  - スキャフォールドのときに見直すべき既定値（デプロイ系ワークフローの `release` など）
  - フレームワークの差分確認の日を `--framework-checked-at` で記録する手順
- README：インストールせずに使う方法（clone して `SKILL.md` を読ませる）を加えた。
- テスト：未追跡のファイルを数えないこと、ルートの PR テンプレート、新しい 6 キー、`evaluated_ref`（遅れ・別ブランチの警告を含む）、`framework_checked_at`、`config`、壊れた `settings.json` のケースを加えた。

### 変更

- `docs/example-report.md` の項目別の表に「外部運用」列を加えた。
- `tests/template_test.sh` の実行権限を戻した（0.2.0 で外れていた）。

### 証拠の値が変わるキー

- 未追跡のファイルに依存していたキー（`a.*`、`b.*_template_exists`、`c.arch_lint_*`、`e.*`、`f.smoke_steps`・`f.rollback_doc_present`、`g.monitoring_configured`、`h.data_integrity_gate_configured`、`i.*`、`j.*`、`n.retro_docs_count`・`n.changelog_lines`、`o.*`）は、未追跡のファイルがあるリポジトリで値が下がることがある。
- `b.pr_template_exists`・`b.issue_template_exists`：テンプレートをルートや `docs/` に置いているリポジトリで `false` から `true` になる。
- `a.skills_count`・`e.test_files_count`・`e.test_cases_count`・`e.coverage_gate_configured`：`.github/skills`、Kotlin のテスト、JVM のカバレッジ下限があるリポジトリで値が増える。
- 実在する 2 つのリポジトリ（kemsakurai/action-pmd、kemsakurai/scrum-guides）では、既存の 44 キーの値は 0.2.0 と同じだった。新しいキーの値は、たとえば scrum-guides で `k.coauthored_ratio_window` が 0.68（全履歴の `k.coauthored_ratio_lower_bound` は 0.648）、`a.rule_change_commits_window` が 223、`i.agent_hooks_count` が 6。

## [0.2.0] - 2026-09-25

kemsakurai/action-pmd でのドッグフーディング（Claude Code on the web で実行）で見つかった問題を直しました。`criteria.md` に N/A の規定を加えたので、minor バージョンを上げました。各レベルの判定基準の文言は変えていません。0.1.x の採点と比べるときは、N/A にした項目を除いたうえで、下の「証拠の値が変わるキー」の影響を確かめてください。

### 判定基準（`criteria.md`）

- リポジトリの種類ごとの N/A 注記を加えた。本番環境を持たないライブラリ・GitHub Action・CLI では G（監視）を N/A にでき、H（データ管理）と M（合成ユーザーリサーチ）も条件付きで N/A にできる。データ基盤では M を条件付きで N/A にできる。N/A の項目は集計（軸スコア・中央値・平均・最小値）から除く。
- AI 以外の自動化が充実していても、AI の基準を満たさない項目はスコアを上げず、所見に書くことを明記した。

### 修正

- 生成した証拠収集スクリプトが自分自身の本文に一致し、監視の設定が無いリポジトリでも `g.monitoring_configured` が `true` になっていた。`MONITORING_DIRS` の既定値に入っている `scripts` の下に、既定の配置先 `scripts/ai-sdlc/` があったため。設定ファイルの grep（監視・ゲート・ドキュメントの検索）の対象から、スクリプト自身とテンプレートを外した。`scripts` は、本物の監視スクリプトを見落とさないように既定値に残した。
- GraphQL API が使えない環境（Claude Code on the web 等）で、GitHub から取る 11 キーがすべて `null` になっていた。最初の確認に `gh repo view`（GraphQL）を使っていたため。
  - 対象の `owner/name` を git のリモートから決め、疎通確認・Issue のラベル一覧・件数の取得を REST API（`gh api`）に置き換えた。
  - `l.*` の PR 一覧だけは GraphQL（1 回で済む）で取り、失敗したら REST API（検索 API と PR ごとの API）で取り直す。bot のログインは、どちらの経路でも `app/<name>` の表記にそろえる。
- HTTP 403 と「GraphQL is not available」を、再試行しても直らない失敗として扱い、再試行しないようにした（1 か所あたり約 9 秒の待ちが無くなる）。ただし、レート制限による 403 は再試行する。

### 追加

- GitHub Copilot のパス別指示書（`.github/instructions/`）、`.github/prompts`、`.github/chatmodes`、`.windsurfrules`、`.clinerules`、`CONVENTIONS.md` を、`a.agent_instruction_files`・`i.tool_integration_files`・`j.governance_docs_present` の探索対象に加えた（`i.*` には `CONVENTIONS.md` を除く）。
- 出力 JSON のヘッダーに `last_commit_date`（最後のコミットの日付）と `single_author_basis`（単独メンテナと判定した根拠）を加えた。
- 証拠キーに `note` を加えた。集計期間にコミットが無いとき、`d.commits_window`（0）と `d.pr_commit_ratio_window`（`null`）に理由が入る。`gh` の失敗による `null` と見分けられる。
- `SKILL.md`：`gh` を使えない環境で、GitHub MCP のツールや REST API で値を補完する手順と、その記録方法（`"supplemented": true`）を加えた。休眠中のリポジトリで集計期間を確かめる手順、配置先の確認に応答が無いときの扱い、リポジトリの種類の判断と N/A の集計の仕方を加えた。未運用の兆候として、ワークフローの `action_required`（承認待ちで実行されていない）を `skipped` と並べて挙げた。
- テスト：GraphQL だけが使えない場合、レート制限、リモートが無い・休眠中のリポジトリ、スクリプトを既定のパスに置いた場合、`.mailmap` と PR の作成者による単独メンテナの判定のケースを加えた。偽の `gh` は REST API の生の応答を返し、`--jq` の式は本物の `jq` で評価する。

### 変更

- 単独メンテナの判定（`header.single_author`）：コミット著者を `.mailmap` で名寄せし（`git log --use-mailmap`）、bot を除いて数えるようにした。コミット著者が 2 名以上でも、集計期間にマージされた PR の作成者（bot を除く）が 1 名なら `true` にする。`header.authors_top5` も名寄せ後の名前になる。

### 証拠の値が変わるキー

実在する 2 つのリポジトリ（kemsakurai/action-pmd、kemsakurai/scrum-guides）で 0.1.2 と比べた結果です。ほかのキーの値は 0.1.2 と同じでした。

- `a.agent_instruction_files`・`i.tool_integration_files`・`j.governance_docs_present`：上記の探索対象を置いているリポジトリで値が変わる（action-pmd では `[]` → `[".github/instructions"]`、`false` → `true`）。
- `b.issues_open_count`・`b.issues_closed_count`・`m.user_research_issues_count`：検索 API の `total_count` で数えるので、上限（500・1000）に張り付かなくなった（`limit` は `null`）。scrum-guides の `b.issues_closed_count` は 1000 → 1178。
- `n.retro_prs_window_count`：0.1.x では GraphQL の検索で `in:title` が OR の全体に効かず、タイトルにふりかえり系の語を含まない PR まで数えていた。scrum-guides では 40 → 4（40 件のうちタイトルに該当する語を含むのは 4 件だけ）。
- `g.monitoring_configured`：証拠収集スクリプトを `MONITORING_DIRS` の中に置いていたリポジトリでは、`true` から `false` に変わることがある（誤検知が無くなる）。
- `header.authors_top5`・`header.single_author`：`.mailmap` があるリポジトリや、bot のコミットがあるリポジトリで変わる。

## [0.1.2] - 2026-09-24

判定基準（`criteria.md` の文言）は 0.1.1 と同じです。`gh` がすべて成功したときの証拠の値も 0.1.1 と同じです（実在するリポジトリで 44 キーすべての一致を確認）。

### 修正

- `gh` が失敗したとき、エラーにならずに `0` や `{}` を書き込んでいた問題を直した。一時的な失敗でも「実態が 0」と区別できなかった。
  - 一時的な失敗（ネットワーク、API の 5xx、レート制限など）は、間隔を空けて `GH_RETRY_MAX` 回（既定 3）まで試す。間隔は `GH_RETRY_SLEEP`（既定 3 秒）× 試行回数。
  - 未認証・リモートが無い・HTTP 401/404 のように、再試行しても直らない失敗は再試行しない。
  - それでも取得できなかったキーは `value: null` とし、`error` に理由を残す。
  - 実行の最初に `gh` を使えるかを確かめ、使えなければ GitHub 由来のキーを再試行せずにすべて `null` で記録する。

### 追加

- 出力 JSON のヘッダーに `gh_available`（`gh` を使えたか）と `collection_errors`（取得できなかったキーの一覧）を加えた。取得できなかったキーがあると、標準エラーに警告を出す。
- `SKILL.md`：`value` が `null` のキーを 0 として採点せず、再実行しても取れなければ「未取得」と明記するルールを加えた。
- テストに偽の `gh` を使うケースを加えた（リモートが無い・一時的な失敗・継続的な失敗・再試行しても直らない失敗）。本物の `gh` やネットワークには触れない。

### 変更

- `l.pr_review_stats_window` と `l.pr_authors_window` のための PR 一覧の取得を、2 回から 1 回にまとめた。

## [0.1.1] - 2026-09-24

判定基準（`criteria.md` の項目・レベルの文言）は 0.1.0 と同じです。`--anonymize-authors` を付けずに実行したときの証拠の値も 0.1.0 と同じです。ただし `l.pr_authors_window` は、件数の多い順に並ぶようになりました。

### 追加

- 証拠収集スクリプトに `--anonymize-authors` を追加した。コミット著者名と PR 作成者のログイン名を `author-1`・`pr-author-1` のような仮の名前に置き換える（bot は除く）。出力 JSON の `header.authors_anonymized` に、置き換えたかどうかが残る。
- `tests/template_test.sh`（証拠収集テンプレートの回帰テスト）と `tests/consistency_test.sh`（版番号・証拠キーのファイル間の整合性チェック）を追加し、GitHub Actions で shellcheck とあわせて実行するようにした。

### 変更

- `SKILL.md`：GitHub への書き込み（Issue の作成・コメント）の前に、投稿先と内容を示してユーザーの確認を取る手順を加えた。Public リポジトリでは `--anonymize-authors` を付けて収集するようにした。
- README：スキルが GitHub に書き込むこと、証拠 JSON に個人名が含まれることと、その扱いを書いた。
- `l.pr_authors_window` を件数の多い順に並べるようにした（`header.authors_top5` とそろえた）。

## [0.1.0] - 2026-09-24

`criteria.md` の判定基準の文言を変えたので、minor バージョンを上げました。変えたのは、特定のリポジトリの運用に由来する用語の言い換えだけで、各レベルが求める水準は変えていません。それでも 0.0.x の採点と比べるときは、下の「判定基準の文言」に挙げた項目のスコアが、言い換えで変わっていないかを確かめてください。証拠収集スクリプトが出力する値は 0.0.2 と同じです。

### 判定基準の文言（`criteria.md`）

- 尺度のレベル 3、A-3：「ルール ID」「ID 付きルール」→「識別子付きのルール」
- B-2：「ready-for-agent 等」→「エージェントが着手できる状態を示すラベル等」
- D-4：「code-map」→「コードベースの索引」
- E-4：「AI ペルソナ探索テスト等」→「AI ペルソナによる探索的テスト等」
- F-3：「戻し手順」→「ロールバック手順」
- H-3：「整合性ゲート・ライセンス分類・派生物ドリフト検査が機械化されている」→「データの整合性検査・ライセンスの分類・派生データと元データのずれの検査が自動化されている」
- I-1：「承認ツールをプラグイン的に利用する」→「組織が承認したツールを拡張機能として利用する」
- N-3：「ルールの統合 / 剪定 / 昇格」→「ルールの統合・削除・格上げ」
- O-4：「ランナー」→「CI の実行環境」
- 半角のコロンを全角にそろえた。

### 変更

- 版の方針を明記した。スキル本体と判定基準シートで 1 つの版番号を使い、major・minor が同じなら（patch だけが違っても）採点を比較できる。`criteria.md`、`SKILL.md`、README、この CHANGELOG に書いた。
- LICENSE を MIT License の本文だけに戻し、第三者資料の表示を `THIRD_PARTY_NOTICES.md` に移した。GitHub が LICENSE を MIT と判定できていなかったため。
- 受け入れ基準の例 `c.adr_duplicates == 0` を `c.adr_duplicates == []` に直した（このキーの値は配列）。
- `SKILL.md`：記録の手順（ベースライン・推奨アクション・再評価・校正）を分けて書き、長い文を分けた。「固定評価表」を「判定基準シート」に、「既定窓」を「既定の集計期間（窓）」にそろえた。スキャフォールドで調べる対象に「エージェント向けルールの変更履歴」を加えた。
- README：「参考情報」と「たたき台」の説明の重なりを整理した。構成図に README と `THIRD_PARTY_NOTICES.md` を加えた。

### 証拠収集スクリプトのテンプレート

出力する値は変えていません（実在するリポジトリで、0.0.2 と 44 キーすべての値が一致することを確認）。

- 設定ブロック冒頭に、値の引用符の制約を書いた。コメントの例を、一重引用符の中にそのまま入れても壊れない形に直した。
- Issue のラベル一覧の取得を 3 回から 1 回にした。
- ADR の索引・テンプレートを除外する正規表現を 1 つにまとめた。
- `uniq -c` の出力を JSON にする処理を関数にまとめた。
- 変数名を分かりやすくした（`Q_PTN` → `QUANT_PTN`、`c` → `smoke_hits`、`J_CODEQL` → `J_SECURITY_WF`）。キー名は変えていない。
- `emit` に渡すコマンドの要約を英語にそろえた。エラーメッセージとコメントの文体をそろえた。

## [0.0.2] - 2026-09-24

`criteria.md` の判定基準（項目・レベルの文言）は 0.0.1 と同じです。一方で証拠の収集方法を直したので、同じリポジトリでも一部のキーの値が変わります。0.0.1 で取った証拠と比べるときは、下の「修正（証拠の値が変わるもの）」に挙げたキーを分けて読んでください。

### 修正（証拠の値が変わるもの）

- 存在しないファイルが 1 つでも混ざると検索全体が失敗し、`false` になっていた問題を直した。対象は `c.arch_lint_enforced`、`e.coverage_gate_configured`、`g.monitoring_configured`、`h.data_integrity_gate_configured`。
- `f.rollback_doc_present`：デプロイ系ワークフローが 0 件のときに `true` になる問題と、2 件以上あると `false` になり得る問題を直した。
- `g.incident_labeled_issues_count`、`m.user_research_issues_count`、`n.retro_prs_window_count`：`gh` の既定の上限 30 件で打ち切られていたので、上限を 500 にして `limit` に記録するようにした。
- `m.user_research_issues_count`：正規表現の `|` をそのまま GitHub 検索に渡していたので、`OR` に変換するようにした。
- `e.test_cases_count`：テストファイルが 1 件だけのとき 0 になる問題を直した。
- `e.test_files_count` / `e.test_cases_count`：既定の探索で `.claude/worktrees`、`venv`、`site-packages`、`target` などを除外するようにした。
- `a.skills_count`：`ls` の見出し行まで数えていたので、スキルのディレクトリだけを数えるようにした。
- `k.coauthored_*`：`Co-authored-by` を大文字小文字を区別せずに読み、AI エージェント（`AI_COAUTHOR_REGEX`）の共著者だけを、コミット単位で数えるようにした。人間の共著者は数えない。
- `c.adr_duplicates`：先頭 4 文字ではなく、ファイル名の最初の数字列で ADR 番号を判定するようにした（`adr-001-x.md` 形式に対応）。`c.adr_count` と `p.adr_recent_count_window` は README / index / template を数えない。
- `d.pr_commit_ratio_window`：既定ブランチの first-parent 履歴で数え、merge commit 方式（`Merge pull request #N`）も PR 経由とみなすようにした。
- `g.monitoring_configured`：誤検知の多かった `alert` と `docs` を既定の検索対象から外した。
- remote の URL からリポジトリ名を求める予備処理が、macOS の sed でエラーになっていた問題を直した。

### 変更

- 特定のリポジトリの慣習に寄っていた既定値を、一般的なものにした。
  - スクリプトの既定の配置先を `scripts/ai-sdlc/collect-evidence.sh` にした（`.agents/collect-evidence.sh` も探索する）。
  - 配置先を記録する行に、リポジトリ固有のルール ID を使わないようにした。
  - データ管理ラベル・ふりかえり PR・定量効果の既定の正規表現から、特定リポジトリ由来の語を外した。
  - 検査を呼ぶ場所として husky / lefthook / justfile / package.json も見るようにした（設定変数 `ENFORCEMENT_FILES`）。
- 設定変数 `ENFORCEMENT_FILES`、`MONITORING_DIRS`、`DATA_GATE_PATTERN`、`AI_COAUTHOR_REGEX` を追加した。

### ライセンス表記

- 生成されるスクリプトのヘッダーに `SPDX-License-Identifier: MIT` と著作権表示を入れた。
- `SKILL.md` の末尾と `criteria.md` に著作権・ライセンスの表示を入れ、スキルのディレクトリだけをコピーしても表示が残るようにした。
- DEFRA の資料について「翻案」という表現をやめ、「観点を参考にし、文言は独自に書き起こした」と書き直した。`criteria.md` に CC BY 4.0 のライセンス URL を追加した。

## [0.0.1] - 2026-09-24

### 追加

- `assessing-ai-sdlc-maturity` スキルを初めて公開。
  - 判定基準シート `criteria.md`（16 項目 × 7 段階、6 軸）
  - 証拠収集スクリプトのテンプレート `templates/collect-evidence.template.sh`（初回実行時に対象リポジトリ専用のスクリプトを生成する）
  - 証拠キーの辞書 `references/evidence-keys.md`
- Claude Code のプラグイン / マーケットプレイスの定義

[0.1.2]: https://github.com/kemsakurai/ai-sdlc-maturity-model-skills/releases/tag/v0.1.2
[0.1.1]: https://github.com/kemsakurai/ai-sdlc-maturity-model-skills/releases/tag/v0.1.1
[0.1.0]: https://github.com/kemsakurai/ai-sdlc-maturity-model-skills/releases/tag/v0.1.0
[0.0.2]: https://github.com/kemsakurai/ai-sdlc-maturity-model-skills/releases/tag/v0.0.2
[0.0.1]: https://github.com/kemsakurai/ai-sdlc-maturity-model-skills/releases/tag/v0.0.1
