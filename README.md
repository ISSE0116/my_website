# issei0116.com

Notion の内容から静的なページを作り、Azure Static Web Apps で公開する。
写真のサイト（issei0116.com）と技術ブログ（blog.issei0116.com）の2つを、同じリポジトリから作る。

- 写真：Notion の `Mysite_PhotoDB`（説明、写真、場所、日付を入れて `Published` にチェック）
- トップの1枚：`Mysite_PhotoDB` の `Top` にチェックした横長の写真。2枚以上なら毎日入れ替わり、1枚もなければ一番新しい横長の写真
- 題名：「鳥取砂丘(Tottori Sand Dunes)」のように書くと、( ) の中は写真を開いたときの補足になる
- 英語表示：`/en/` に英語のページを作る。写真の題名は `Mysite_PhotoDB` の `Title_JA` と `Title_EN`（空欄なら `Title`）。画面の文字は `build.py` の `TEXT`
- 記事：Notion の `Mysite_BlogDB`
- 反映：毎日 5:17 と 7:43 ごろの自動実行か、GitHub の Actions で「サイトの公開」→「Run workflow」

`python build.py` で `dist/` に写真のサイト、`dist-blog/` に技術ブログができる。必要な設定は `.github/workflows/deploy.yml` を参照。
