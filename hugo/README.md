# Hugo 版サイト（試作）

Docusaurus からの移行を検討するための試作です。テーマは使わず、レイアウトと CSS をすべてこのフォルダに持っています。npm の依存はありません。

## 使い方

```sh
# 1. Docusaurus 用のコンテンツ（docs/, blog/, src/pages/*.md）を Hugo 用に変換
python scripts/to_hugo.py

# 2. プレビュー（http://localhost:1313）
cd hugo && hugo server

# 3. ビルド（リンク切れがあれば失敗させる）
cd hugo && hugo --gc --minify --panicOnWarning
```

元のファイルは変更しません。変換結果は `hugo/content/` に出力されます（git 管理外）。

## 構成

| パス | 内容 |
|---|---|
| `hugo.toml` | サイト設定。`../static` と `../blog/authors.yml` をマウント |
| `data/sidebars.yaml` | サイドバー（`sidebars.ts` を移したもの） |
| `data/home.yaml` | トップページの特徴・イベント（`src/data/*.tsx` を移したもの） |
| `layouts/` | テンプレート一式 |
| `layouts/_markup/render-blockquote.html` | `> [!WARNING] タイトル` を囲みとして表示 |
| `layouts/_markup/render-link.html` | サイト内リンクのリンク切れ検出 |
| `layouts/_shortcodes/children.html` | `<DocCardList />` の代わり |
| `assets/css/main.css` | スタイル（ダークモード対応） |

## Docusaurus との対応

| Docusaurus | Hugo 版 |
|---|---|
| `:::warning[タイトル]` | `> [!WARNING] タイトル`（変換スクリプトで変換。GitHub 上でも同じ見た目になる） |
| `sidebars.ts` | `data/sidebars.yaml` |
| `client-redirects` | 各ページの `aliases`（変換スクリプトで付与） |
| `onBrokenLinks: 'throw'` | `render-link.html` + `--panicOnWarning` |
| `showLastUpdateTime` / `showLastUpdateAuthor` | 変換時に git 履歴から `lastmod` と作者を設定。作者は GitHub プロフィールへリンク（`gh api` でコミットの `author.login` を取得。取れなければ名前だけ） |
| `editUrl`（このページを編集） | 「このページについてIssueを作成」に変更。タイトル・本文・`documentation` ラベルを入力済みの Issue 作成画面を開く |
| `plugin-ideal-image` | 未対応（Hugo 標準の画像処理で置き換え可能） |

## 試作で未対応のもの

- 検索（Docusaurus 版も未設定。付けるなら Pagefind）
- ドキュメントの「前へ / 次へ」リンク
- デプロイ用のワークフロー
