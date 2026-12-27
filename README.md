# issei0116.com

Notion の内容から静的なページを作り、Azure Static Web Apps で公開する。

- 写真：Notion の `Mysite_PhotoDB`（説明、写真、場所、日付を入れて `Published` にチェック）
- 記事：Notion の `Mysite_BlogDB`
- 反映：毎日 5:17 ごろの自動実行か、GitHub の Actions で「サイトの公開」→「Run workflow」

`python build.py` で `dist/` にページができる。必要な設定は `.github/workflows/deploy.yml` を参照。
