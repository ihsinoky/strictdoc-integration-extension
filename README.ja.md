# strictdoc-integration-extension — AI-DLC StrictDocトレーサビリティ・プラグイン

[English](README.md) | [日本語](README.ja.md)

> **AI-DLCプラグイン**: AI-DLCのフェーズ成果物を要素粒度の
> StrictDoc SDocとして実現し、要求→設計→検証のトレースを
> 機械可視化します。ALM側でのトレーサビリティ管理と一意ID採番に
> そのまま使える、ReqIF対応の形で出力します。

> **免責**: 本プロジェクトは個人プロジェクトです。AI-DLCや
> StrictDocの公式プロジェクトではなく、どちらの上流からも
> 承認・推奨されたものではありません。「AI-DLC」「StrictDoc」は、
> 本プラグインが連携するツールを指すためだけに使用しています。

## 1. 何をするか

- **Inceptionステージを2つ追加**します。専用のオプトイン・スコープ
  （`strictdoc-integration-extension-traceability`）の下で動作します。
  - `strictdoc-integration-extension-refinement` — 専門エージェント
    （`strictdoc-integration-extension-refinement-agent`）が、インテントの
    要素データに対する粒度細分化をJSON提案ファイルとして提案し、
    人間がステージゲートで承認します。**このステージでは何も
    適用されません**。承認された分割では、再採番も削除もされない
    子識別子が発行され、境界的な分割判断は提案エージェントではなく
    ゲートで裁定されます。
  - `strictdoc-integration-extension-sdoc-generation` — 承認された提案を適用し、
    SDocツリーを決定的に生成します（MIDと確立済み分割は状態ファイルで
    保持）。HTMLとReqIF（`--reqif-enable-mid`）を書き出し、
    すべてを決定的ツールで検証し、未達項目を名指しした
    ステージ横断のトレース状態をゲートで報告します。
- **IDを発行する4つのInceptionステージ**（要求分析、ユーザーストーリー、
  ドメイン設計、ユニット生成）を拡張します。各ステージをプラグインの
  スコープ下に置き、要素インベントリを機械可読な副入力として
  出力させるコントリビューションを提供します。
- **アドバイザリ・センサーを3つ同梱**します（提案の妥当性、生成時の
  トレース状態、細分化の相互整合性）。フレームワークにはブロッキング
  するセンサー重大度がないため、これらは所見を報告するだけです。
  ただし「沈黙しない（no-silence）」規則の下で、GAP / DANGLING /
  ORPHANの状態と細分化のフォローアップは、合格に畳み込まれることなく
  常に名指しされます。
- **決定的ツールを同梱**します（検証済みのspike / WP1機構を移植したもの）。
  分割整合性ガード付きのSDoc生成、提案の検証・適用、SDoc・ReqIF・
  細分化整合性に対する独立検証器を含みます。エージェントは提案と報告を
  行い、数値は常にツールから得られます。

## 2. 前提条件

- Python 3と、**0.32.2に固定したStrictDoc**:
  `python3 -m pip install strictdoc==0.32.2`。StrictDocは本拡張の
  ランタイムであり、そのCLIが書き出しと検証を行います。そのため
  プラグインのツール入口（Bunの`.ts`）は、隣接するPythonツールに対して
  `python3`を起動します。プラグインのdoctorチェック
  （`tools/strictdoc-integration-extension-doctor.ts`）は、インストールと
  バージョン固定を検証します。そのアドバイザリ・バイナリチェックは、
  すべての候補（`STRICTDOC_BIN`、PATH、プロジェクトの`.venv` / `venv`）を
  同じ方法で探査します。候補は実行可能であり、その`--version`が
  固定バージョン0.32.2を報告しなければなりません。探査に失敗した場合は
  探索を続け、合格する候補が1つもない場合にのみアドバイザリが
  発火します（fix package 22）。

## 3. 互換性とインストール

- **AI-DLC**: 2.11.xのプラグイン表面に対して開発し、**AI-DLC 2.12**で
  ドッグフーディング済みです（正式なフルランで、本プラグインv0.3.5に
  よるSDocの生成と書き出しが行われました）。その他のAI-DLCバージョンは
  未検証です。本プラグインが依拠するバリデータ／合成（compose）規則は、
  パッケージ内テスト（`tests/plugin.test.ts`）で固定されています。
- **StrictDoc**: **0.32.2**に固定しています（§2参照）。この固定は
  上流リリースに対して月次で再評価します。0.32.3は評価のうえ
  スキップしました（HTML書き出しの高速化のみで、表面への影響なし）。
- **ランタイム**: Python 3（標準ライブラリのみ、加えてStrictDoc）と、
  `.ts`ツール入口のためのBun。

GitHubからこのリポジトリをクローンしてインストールします。
リポジトリのルートがそのまま**プラグインのルート**です
（マニフェスト名はプラグインのルートディレクトリ名と一致しなければ
なりません）。

```bash
git clone https://github.com/ihsinoky/strictdoc-integration-extension.git
cd strictdoc-integration-extension
python3 -m pip install strictdoc==0.32.2
```

その後、クローンしたディレクトリを、利用するハーネスの通常の
プラグイン機構でAI-DLCプロジェクトにプラグインとして登録し、
インテントに対して
`strictdoc-integration-extension-traceability`スコープを選択してください。

### クイックスタート（パッケージ自体の検証）

```bash
# 決定的なPython機構（標準ライブラリのみ）
python3 -m unittest discover -s tests

# パッケージ内容のテスト
bun test tests/plugin.test.ts
```

どちらのテストスイートも、同梱フィクスチャに対してオフラインで動作し、
AI-DLCのチェックアウトを必要としません。コピーしたAI-DLCツール
バンドルがあれば、公式バリデータも実行できます（§4参照）。

## 4. 使い方

このディレクトリ（プラグインのルート）から、コピーしたAIDLCツール
バンドルを使って、作成・ビルド・合成テストを行います。

```bash
bun <tools-dir>/aidlc-plugin-validate.ts .
bun <tools-dir>/aidlc-plugin-build.ts . claude
bun <tools-dir>/aidlc-plugin-test.ts . --install <claude-project> --harness claude
```

プロジェクトでは、プラグインを選択し、
`strictdoc-integration-extension-traceability`スコープの下でインテントを
実行します。すると、2つのプラグイン・ステージがInceptionの
ユニット生成の後に実行されます。プラグイン・コマンド
（ステージ本文からも呼び出されます）は次のとおりです。
`strictdoc-validate-proposals`、`strictdoc-record-approval`、
`strictdoc-apply-proposals`、`strictdoc-generate`、
`strictdoc-verify`、`strictdoc-expectation`（§8）。
加えて、WP3の`strictdoc-return-import`と
`strictdoc-reqif-postprocess`、WP4の`strictdoc-doors-export`
（DOORS 9への出力経路、SDoc → JSON → CSV）があります。
細分化提案の適用は、細分化ゲートでrecord-approvalコマンドが書き込む
承認記録（提案ハッシュ＋インテント＋スコープ、単回使用）に
紐付けられます。

## 5. 構成

```text
strictdoc-integration-extension/   (repository root = plugin root)
  .aidlc-plugin/plugin.json            # the manifest (name: strictdoc-integration-extension)
  stages/inception/                    # strictdoc-integration-extension-refinement, strictdoc-integration-extension-sdoc-generation
  contributions/inception/             # element-inventory + scope wiring for 4 core stages
  agents/strictdoc-integration-extension-refinement-agent.md # the proposing specialist
  knowledge/strictdoc-integration-extension-refinement-agent/ # granularity criteria (rules only) + methodology
  scopes/strictdoc-integration-extension-traceability.md     # the opt-in scope
  sensors/                             # 3 advisory sensor manifests
  tools/                               # .ts entrypoints + deterministic Python machinery + grammar
  tests/                               # content tests, split-integrity tests, fixtures
  LICENSE / CHANGELOG.md               # Apache-2.0; release history
```

## 6. 拡張仕様（標準ツールとの境界）

本プラグインは拡張であり、フォークではありません。**AI-DLCコアと
StrictDoc 0.32.2は無変更で使用します。** 標準のStrictDocが、SDoc形式と
パーサ、文法機構、検証、MID機構、すべてのエクスポータを提供します。
本プラグインが、ステージ、決定的なSDoc生成器、承認ゲート付きの
細分化、状態／対応付けの機構、ReqIF / DOORS交換ツールを提供します。
知っておくべき境界上の事実が2つあります。

- **生成されたSDocツリーは自己完結しています。** 生成された各文書は
  プラグインの文法（`aidlc_grammar.sgra`）を参照し、生成器がそれを
  ツリーのルートにコピーします。そのため、生成されたツリーは標準の
  StrictDocだけで完全に利用できます。本プラグインが必要なのは
  それを*生成する*ためであり、読み取り・検証・書き出しのためでは
  ありません。
- **MID値は拡張が発行します。** 標準の割り当てではなく、決定的な導出
  （`"M"`＋スコープとキーに対するmd5）によって発行されるため、
  再生成しても同一の識別子が再現されます。逸脱の一覧全体
  （MID生成、文法の内容、ReqIF後処理、DOORS交換形式、本プラグインが
  所有する形式）は本節に要約されています。形式ごとの詳細は`tools/`内の
  ツールのdocstringに記載されています。

> **未検証**: ライブのALMやDOORSシステムに対して、本プラグインが
> 実行されたことは一度もありません。DOORS 9交換形式とReqIFの
> 戻し経路は、合成フィクスチャとベンダ文書に対してのみ検証されています。
> 実システムに対して実行されるまでは、ALM側の挙動は未証明として
> 扱ってください。

## 7. 命名についての注記

本プラグインの名前は`strictdoc-integration-extension`であり、
リポジトリのルートがプラグインのルートです。（当初は`strictdoc`と
名付けられていましたが、その名前だけでは上流のStrictDocプロジェクト
自体と読めてしまうため、2026-11-22に改名しました。）
AI-DLCバリデータは、マニフェスト名がプラグインのルートディレクトリ名と
一致することを要求し、`aidlc-`名前空間を予約しているため、
クローンしたディレクトリは`strictdoc-integration-extension`という名前を
維持しなければなりません。

フレームワーク由来の名前には、プラグイン名全体の接頭辞が付きます。
3つのステージ・スラッグとdoctorスクリプト
（`strictdoc-integration-extension-refinement`、`…-sdoc-generation`、
`…-construction-generation`、
`strictdoc-integration-extension-doctor.ts`）です。
初期バージョンでは改名前の短いスラッグが残っていましたが、
バリデータはそれを受け入れるものの合成フックが落としてしまい、
実際のインストールではプラグインが何も合成しませんでした。
パッケージ内テストが命名規則を固定しているため、これは
気付かれないまま後退することはありません。

## 8. 検証期待値（ベースライン）

`strictdoc-verify`は、生成されたツリーを**期待値ファイル**
（`strictdoc-expectation.json`）と比較します。これは検証経路の
独立した半分です。所有権の分担こそが設計です。

- **拡張が導出して文書化します。** `strictdoc-expectation`コマンドは、
  ランの入力**のみ**から決定的にファイルを導出します。すなわち、
  要素データ（適用後の作業セット）、承認された提案、ステージごとの
  トレーサビリティ・セグメント、Constructionデータが存在する場合は
  ステージ・ユニット宣言です。生成されたSDoc、ReqIF書き出し、
  状態ファイルは決して読みません。生成器自身の出力から導出された
  ベースラインでは、何も検証できないからです。
- **インテントが所有して凍結します。** インテントの初回生成時には、
  導出されたファイルがゲートで提示され、インテントにベースラインとして
  組み込まれます。その後は凍結されます。定常ランニングでは
  そのままの状態で検証し、それを変更することは意図的な改訂となります。
  ベースライン化されたファイルが存在するまでは、生成ステージは
  独立検証経路を、理由を添えて名指しで
  **DEFER — no baselined expectation**と報告します。これは設計された
  状態であり、決して黙った合格にはなりません（ステージ本文に手順が
  記載されています。起源: 試行所見T-F7）。
- **Constructionの初回ラン。** インテントの期待値は、`construction`
  セクションなしでInceptionにおいてベースライン化されます。
  Constructionステージの初回ランでは、`strictdoc-verify`はSDoc / ReqIF
  インベントリ・チェックを**ベースライン化された（Inception）文書に
  範囲を限定して**実行します。そのランでも、ベースライン化された文書の
  改変は検出されます。そして、改訂された期待値
  （ベースライン化された文書ごとのインベントリは無変更＋
  constructionセクション）が提示・承認・凍結されるまでは、
  ツリー全体のインベントリ経路とUnitごとの経路を、生成チェックに
  名指しの**DEFER**項目として記録します。Unitごとの検証器も同様に、
  セクションが欠けていることで失敗するのではなく、名指しのDEFERを
  出力します（終了コード0）。改訂が凍結された後は、どちらの検証器も
  定常状態と同様に完全な形で実行されます（fix package 22）。

スキーマ — 同梱検証器が読み取るすべてのフィールド:

| フィールド | 意味 |
|---|---|
| `nodes_by_type` | 展開されたセット（要素＋細分化部分＋IDなしTEXT注記）における、タイプ別ノード数（REQUIREMENT / DESIGN_ELEMENT / VERIFICATION / TEXT） |
| `relations_total` | 展開されたセットが持つParent関係（各細分化子のRefines関係と分散されたParentを含み、分散によってParentから移動した粗い関係を除く） |
| `traceable_nodes` | UIDを持つノード（TEXT以外すべて） |
| `complete_chains_requirement_design_verification` | Parent関係を通して完結する`[requirement, design, verification]`の三つ組 |
| `gaps` | `[{id, segment, meaning}]` — 状態がGAPのセグメント・カバレッジ項目 |
| `dangling_references` | セグメントが参照するが存在しない要素ID（情報提供用） |
| `refined_parent` / `refined_children` | 旧来の単一細分化フィールド（提案が再述しない、最初に確立された分割） |
| `refinements` | 承認された提案におけるすべての分割決定に対する`[{parent, children}]` |
| `construction` | Unitごとのセクション（documents / mid_total / mid_split / cross_unit_relations / cross_unit_pairs / absent_stage_units / unit_chains / unit_chain_entries / spec_objects / spec_relations）。要素データにConstructionデータが含まれる場合に存在 |

実例 — パッケージのクリーンなフィクスチャ
（`tests/fixtures/clean/`: 要求→設計→検証のチェーン1つ、分割なし、
ギャップなし）から導出したもの:

```json
{
  "complete_chains_requirement_design_verification": [["FR-001", "DE-001", "VT-001"]],
  "dangling_references": [],
  "gaps": [],
  "nodes_by_type": {"DESIGN_ELEMENT": 1, "REQUIREMENT": 1, "TEXT": 0, "VERIFICATION": 1},
  "refined_children": [],
  "refined_parent": "FR-001",
  "refinements": [],
  "relations_total": 2,
  "traceable_nodes": 3
}
```

（導出されたファイルには、追加で来歴を示す`comment`フィールドが
含まれますが、検証器はそれを無視します。）

## 9. サポート

Issueは**ベストエフォートで受け付けます。応答時間や修正の保証は
ありません**。プルリクエストも歓迎しますが、マージは保証されません。
StrictDocのバージョン固定は、上流リリースに対して月次で再評価します。
既知の未検証境界: ライブのALM / DOORSシステムは実行されていません（§6）。

## 10. ライセンス

Apache License 2.0 — [LICENSE](LICENSE)を参照してください。
StrictDoc自体もApache-2.0です。AI-DLCコアは無変更で使用しています。
