# Happiness Spiral アプリ 開発ガイド

サービス概要と起動手順は [README](../README.md) を参照する。

## アプリ構成

- フロントエンド: React、TypeScript、Vite(`frontend/`)。UI は Material Design 3 に準拠する([デザインシステム](DESIGN_SYSTEM.md))。
- バックエンド: Python、FastAPI、SQLAlchemy(`backend/`)
- DB: SQLite。機能が不足したら本格的な DBMS への移行を検討する。
- API 型: FastAPI の OpenAPI から swagger-typescript-api で `frontend/src/api/schema.ts` を生成する。
- ルーティング: react-router を使い、React Aria の `RouterProvider` でつないで、React Aria の部品のリンクも同じルーターで画面を切り替える。本番では FastAPI が `/api` 以外の見つからないパスに `index.html` を返す(SPA フォールバック)。ただし最後の部分に拡張子があるパス(`/assets/missing.js` など)は 404 のままにする。
- 戻る操作: 一覧より下の階層の画面は、`src/pages/useBackLink.ts` の `useBackLink(行き先)` で上部のバーに「戻る」を出す。URL を直接開いても同じ場所へ戻れるように、行き先はブラウザの履歴ではなく画面ごとに決める。
- 日付: 記録できる「今日」は、設定 `APP_TIMEZONE`(既定 `Asia/Tokyo`)のタイムゾーンで判定する。サーバーのローカル時刻には依存しない。
- ファイル構成: バックエンドは `app/models.py`(テーブル)、`app/schemas.py`(API の入出力)、`app/routers/`(エンドポイント)。フロントエンドは `src/pages/`(画面)、`src/api/client.ts`(API の呼び出し)。部品は[デザインシステム](DESIGN_SYSTEM.md)を参照する。

テーブルは起動時に `create_all` で作成するため、既存テーブルの変更は反映されない。開発中は `mise run db:reset` で DB を作り直す。本番データを持った後のスキーマ変更は、バックアップを取得して手動 SQL で行う。

## 開発環境

- 言語ランタイムと開発ツールは mise で管理する。バージョンは `mise.toml` と `mise.lock` を正とする。
- コマンドは `mise tasks` で確認し、人、Claude、CI で同じタスクを使う。
- Python は `uv run` で実行し、`backend/.venv` は有効化しない。VS Code でもターミナルでの自動有効化を切っている(`.vscode/settings.json`)。
- pnpm は mise の環境で実行する。ストア操作ロックの場所(`XDG_RUNTIME_DIR`)を揃えるため。
- シークレットは `.env` に環境変数として記述し、Git の管理対象外とする。雛形は `env.example` を使う。
- `.env` は mise で読み込まず、FastAPI が実行時にのみ読む。
- Docker は CI でのみ使う。

## Lint とフォーマット

TypeScript、JSON、CSS は Biome、Python は Ruff で検査と整形を行う。

- 対象と除外: Ruff はルートの `ruff.toml`、Biome は `frontend/biome.json` を正とし、呼び出し側にはパスを書かない。
- ファイル単位の適用: Claude の編集後とコミット前は、どちらも `scripts/fix-files.sh` を使う。

- 自動整形: エディタ保存時、Claude の編集後、コミット前(Claude の編集後に自動修正できない問題が残れば Claude に伝える)
- 手動修正: `mise run fix`
- 検査のみ: `mise run check`(プッシュ前と CI でも実行)

## Git 運用

- 作業は `feat/*`、`fix/*`、`chore/*`、`docs/*` のブランチで行い、PR で `main` にマージする。
- コミットメッセージには `feat:`、`fix:`、`docs:`、`chore:` などの接頭辞を付ける。
- 管理対象外のファイルは `.gitignore` を正とする。
- `main` はブランチ保護し、PR と CI 成功を必須にする。
- PR は `.github/pull_request_template.md` のチェックリストを埋める。
- PR の作成と CI の確認には GitHub CLI(`gh`、mise で導入)を使う。認証(`gh auth login`)は人が自分のターミナルで行う。
- Claude の sandbox からはキーチェーンの認証情報を読めない。そのため push、PR の作成、PR と CI の参照だけを sandbox の外で実行する設定にしている(対象は `.claude/settings.json` の `sandbox.excludedCommands`)。
- Claude が `git push` と `gh pr create` を実行するときは毎回人が承認する。
- Claude が使える `git push` と `gh` の形は、フック `guard_remote.py` が許可したものに限る。push は `git push -u origin <branch>`、PR の作成は `--head <branch>` を指定した `gh pr create` を使う。改行を含むコマンドは sandbox の外で実行されないため、PR の本文は `.cache/pr-body.md` に書き、`--body-file .cache/pr-body.md` で渡す。フックが読ませるファイルはこれだけである。フックは実行前に、リンクではない通常のファイルかを確かめる。ただし、確かめてから `gh` が読むまでの間に差し替えられることは防げない。sandbox の中で切り離されたプロセスは Claude のタスク一覧に出ないこともあるため、この危険は残る。気になる場合は、人が自分のターミナルで PR を作る。どれもプロジェクトか [worktree](#claude-の-worktree) の直下で単独で実行し、パイプやリダイレクトを付けない。フックは語で広めに判定するため、`gh`、または `git` と `push` の語を含むほかのコマンドも、連結すると止まる。そのため、`push` や `gh` の語を含むコミットメッセージは、ヒアドキュメントや `$(...)` ではなく `-m '...'` で書く。許可を増やすときはテスト(`backend/tests/test_guard_remote.py`)も更新する。
- `git push` の deny ルール(`.claude/settings.json`)はフックと重複するが、多層防御として残している。
- `.claude/settings.json`、`.claude/hooks/`、`.claude/skills/` は sandbox から書き換えられない。これらの内容が違うブランチへの切り替えや pull は、Claude の sandbox の中では途中で失敗する。失敗したら `git status` で状態を確かめ、人が自分のターミナルで切り替える。このため Claude はブランチを切り替えず、作業ごとに [worktree](#claude-の-worktree) を作る。
- フックは文字列の検査であり、あらゆる書き方を防げる保証はない。承認するときは、コマンドが上の形そのものかを確かめる。
- `main` を守る最後の防壁は GitHub のブランチ保護で、管理者も回避できない設定にしておく。

### Claude の worktree

Claude は作業ごとに Claude Code の `EnterWorktree` で worktree を作り、ブランチを切り替えずに新しい作業を始める。

- worktree は `.claude/worktrees/<名前>` に作られ(`.gitignore` の対象)、既定では `origin/main` から作られる。始める前に `git fetch origin main` で `origin/main` を最新にする。このため sandbox の許可ドメインに `github.com` を入れている。sandbox からはキーチェーンを読めないため、sandbox の中から push はできない。
- ブランチ名は `worktree-<名前>` になるので、worktree の中で `git branch -m chore/<名前>` などに付け直す。`.git/config` を更新できないというエラーが出るが、名前は変わっている。
- worktree の中では、ハーネスが連結した git コマンドと `git -C` を拒否するため、git は 1 つずつ実行する。
- フックは元のリポジトリ(`$CLAUDE_PROJECT_DIR`)の `.claude/hooks/` から読まれる。フックの変更は、`main` にマージし、人が元のリポジトリで `git pull` してから効く。
- フックは、cwd や編集したファイルが worktree の中にあれば、その worktree を基準に動く(`worktree.py`)。worktree の中は sandbox から書き換えられるため、sandbox の外で使う前に次を確かめる。確かめられなければ、整形と検査はせずにその理由を Claude に伝え、push と `gh` は止める。
  - git に登録された worktree であること
  - `.git` ファイルと `commondir` が、元のリポジトリの `.git` を指すこと
  - worktree ごとの git の設定ファイルがないこと
  - 途中にシンボリックリンクがないこと
- mise は `mise run` と `mise exec` のときに、worktree ごとに信頼を記録する。sandbox の中ではこの書き込みが失敗し、mise の設定では回避できない。そのため、`EnterWorktree` の直後にフック `trust_worktree.sh` が、作った worktree の `mise.toml` を sandbox の外で信頼する。mise の信頼はパス単位で、信頼した後の書き換えは検査されない。そのため、フックは元のリポジトリの `mise.toml` と同じ内容のときだけ信頼する。内容が違う場合やフックが動かなかった場合は、人が中身を確認して、自分のターミナルで `mise trust <worktree>/mise.toml` を実行する。
- worktree の `.git` ファイル、`.git/worktrees/<名前>/` の `commondir`、worktree ごとの git の設定ファイル(`config.worktree`)は、sandbox から書き換えられない。フックの確認は、確かめた後にこれらが差し替えられないことを前提にしている。
- `.claude/settings.json` の権限ルールのパスは元のリポジトリが基準で、worktree の中のファイルには効かない。そのため、確認を求める編集と読めないファイルには、`./.claude/worktrees/*/` を付けたルールも並べている。worktree の `.claude/` のうち `settings.json`、`settings.local.json`、`hooks/`、`skills/`、`agents/` は Bash からは書き換えられない。しかし編集ツールからは書き換えられるため、worktree の `.claude/` 全体と、`.git` の編集を確認の対象にしている。
- 作業を終えたら(PR を作った後)、`ExitWorktree` の `remove` で worktree とブランチを消す。マージ前のコミットがあると断られるので、push 済みかを確かめて人の了承を得てから、変更を捨てる指定で消す。sandbox の中の `git worktree remove` は、保護された `.claude/` のファイルを消せずに途中で失敗するため使わない。人が片付けるときは、自分のターミナルで `git worktree remove --force <パス>` と `git branch -D <ブランチ>` を実行する。

## Claude を安全に使うために

権限と sandbox の設定は `.claude/settings.json` を正とする。

- 必ずサンドボックス環境内で使用し、許可ドメインは最小限(依存関係の取得先と、fetch のための `github.com`)に設定する。sandbox の外で実行する例外は [Git 運用](#git-運用)の push と `gh` だけにする。`github.com` を許可すると、トークンを埋め込んだ URL などで、sandbox の中から GitHub へデータを送る経路にもなり得る。
- Claude Code のフックは、承認なしに sandbox の外で動く。`format.sh` と `verify.sh` は、作業ツリー(worktree を含む)のスクリプト、mise のタスク、テスト、依存関係を実行する。そのため、Claude がテストや依存関係を書き換えると、それが承認なしに sandbox の外で動く。テストコードと依存関係の変更には確認を求めていないため、差分を確認する。
- 編集時は Auto mode に設定し、分類器による安全性の判定を実施させる。
- 承認を求められた場合は、必ず内容を確認してから承認判断を下す。
- `mise.toml`、`lefthook.yml`、`.claude/hooks/`、`scripts/`、テストコード、CI 定義は sandbox の外で実行されることがあるため、特に差分を確認する。worktree の中の同じファイルも同じである。
- `mise install`、`lefthook install`、`gh auth login` は人が自分のターミナルで実行する。
- `git push` は sandbox の外で実行されるため、lefthook の pre-push フック(`mise run check` と `mise run test`)も sandbox の外で動く。push の承認は、作業ツリーのコード(テストを含む)を sandbox の外で実行することと同じである。worktree から push するときは、その worktree の作業ツリーが対象になる。未コミットや未追跡のファイルがある push はフックが止めるので、承認する前に `git diff origin/main...HEAD` で差分を確認する。`.gitignore` の対象の中身はこの差分に出ず、フックも調べない。対象には依存関係(`backend/.venv`、`frontend/node_modules`)のほか、キャッシュ(`.cache`、`__pycache__`)やテストが読み込み得る場所(`data/` に一致するディレクトリなど)も含まれ、push の承認はそれらを信頼することと同じである。承認する前に、Claude のバックグラウンドのタスクが動いていないことも確かめる。`.git/config` と `.git/hooks/` は sandbox から書き換えられない。
- 日記は機微な個人情報のため、開発 DB にはダミーデータのみを使い、本番データをローカルへ持ち込まない。Claude は `backend/data/` を読めない設定にしている。

Claude Code のフック(`.claude/hooks/`):

- `guard.sh`: 編集前に、生成物(API 型、カラートークン)とロックファイルの手編集を止め、正しい生成コマンドを伝える。
- `guard_remote.py`: シェルコマンドの実行前に、`git push` と `gh` の許可していない形を止める。
- `format.sh`: 編集後に自動修正、整形する。
- `verify.sh`: 応答を終える前に、未コミットの変更があれば `mise run check` と `mise run test` を実行し、失敗を Claude に戻す。
- `trust_worktree.sh`: `EnterWorktree` の直後に、作った worktree の `mise.toml` が元のリポジトリと同じ内容なら、mise に信頼させる。
- `worktree.py`: ほかのフックが使う。パスが worktree の中にあれば、確かめたうえでその worktree を基準のディレクトリとして返す。

どのフックも、worktree の中ではその worktree を基準に動く([Claude の worktree](#claude-の-worktree))。テストは `backend/tests/test_guard_remote.py` と `backend/tests/test_hooks_worktree.py` にある。

Claude 向けの手順とレビュー:

- 機能追加の手順は `add-feature` スキル(`.claude/skills/add-feature/SKILL.md`)にまとめる。
- PR 前のレビューは `reviewer` エージェント(`.claude/agents/reviewer.md`)で行う。

## テスト

- 単体テスト: バックエンドは pytest、フロントエンドは Vitest。`mise run test` で実行する。
- worktree の pre-push フックでは、git が `GIT_DIR` に本物のリポジトリを入れる。テスト内の git がそれを使わないよう、`backend/tests/conftest.py` が `GIT_` で始まる環境変数を消す。
- E2E テスト: Playwright(`frontend/e2e/`)。ビルドした画面を FastAPI から配信し、一時 DB で chromium から操作する。`mise run e2e` で実行する。重いため `mise run test` と push 前のフックには含めず、CI で実行する。
- ブラウザは `mise run e2e:install` で `.cache/ms-playwright` に入れる。ダウンロード先が sandbox の許可ドメインにないため、人が自分のターミナルで実行する。

## ドキュメント管理

- 同じ説明を複数の文書に書かず、リンクで参照する。
- 設定値は文書に転記せず、参照先の設定ファイルを示す。
- 変更と同じ PR で文書を更新し、不要になった文書は削除する。
- README の一覧と実ファイルのズレは `mise run docs:check` で検出する。
