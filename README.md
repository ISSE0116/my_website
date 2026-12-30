# issei0116.com

Notion の内容から静的なページを作り、Azure Static Web Apps で公開する。

- 写真：Notion の `Mysite_PhotoDB`（説明、写真、場所、日付を入れて `Published` にチェック）
- トップの1枚：`Mysite_PhotoDB` の `Top` にチェックした横長の写真。2枚以上なら毎日入れ替わり、1枚もなければ一番新しい横長の写真
- 題名：「鳥取砂丘(Tottori Sand Dunes)」のように書くと、( ) の中は写真を開いたときの補足になる
- 記事：Notion の `Mysite_BlogDB`
- 反映：毎日 5:17 ごろの自動実行か、GitHub の Actions で「サイトの公開」→「Run workflow」

`python build.py` で `dist/` にページができる。必要な設定は `.github/workflows/deploy.yml` を参照。
