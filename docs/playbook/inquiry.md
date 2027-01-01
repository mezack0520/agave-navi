# 問い合わせと掲載申請

## 3.9 問い合わせフォーム

担当は `event-listing-review`。

- フォームが送信されると、GAS(`scripts/google-apps-script.js`。Apps Script「agave-navi フォーム→GitHub連携」)が通知メールを送り、`new-inquiries.json` の `items` に追記する。
- タスクは `items` を処理して `inquiries-processed.json` に移し、`items` を空にする。
  `processed` に加えて `outcomes` に `{timestamp, type, eventName, action, detail, verifiedOn}` を書く。action は `listed`、`rejected`、`queued`、`removed`、`no-action`(`inquiry_outcome_event_mismatch`)。
- 主催からの取り下げ依頼(「記事の削除」で、誤りの訂正ではないもの)は `listing-policy.organizerOptOut` のとおり、その主催の回をすべて消して名簿に足す。依頼の頁だけを消さない。
- 起動記録(§1 の 5)が `reviewedOn` と `reviewedHistory` を書く。これがタスクの生存確認になるので、新着ゼロの日も push する(`inquiry_check_stale`、`inquiry_review_gap`)。
  `lastChecked` は GAS が書くので触らない。
- 回答シートを毎回数える。Google Sheets コネクタの `get_values` で spreadsheetId `1iTWAAbd5FV4NkNyt186H8wR6KqTPOLcFWSvHghZMDvI`、range `フォームの回答 1!A1:A500` を読み、
  A列が `^\d{4}/\d{1,2}/\d{1,2} \d{1,2}:\d{2}:\d{2}$` に一致する行を `values` から数える。戻り値の `range` の終端では数えない。
  - 行数 = `processed` なら新着ゼロ。行数 > `processed` は GAS の取りこぼしで、会話のセッションが Apps Script の `backfillFromSheet` を実行する。
    行数 < `processed` は読み取りの失敗で、新着ゼロと結論しない。
  - 数えたら `sheetRows` と `sheetCheckedOn` を書く。読めなかった回は日付を進めず、レポートに「コネクタ不可」と書く。
  - 新着の中身は B〜F 列(メールアドレス、お名前、お問い合わせ種別、イベント概要、イベント名)。設問が変わったかは1行目の見出しで見る。
- フォームやシートが読めなかった回も黙って終えない。レポートに書き、`pending-judgments.json` に積む。
- 新着ゼロが何週も続くときは、フォームの `viewform` に「回答を受け付けていません」が出ないことと、`contact.html` がそのフォームを指していることを確かめる。テスト送信はしない。
- Apps Script のトリガー画面は定期実行では開かない。開くのは行数 > `processed` が出たときだけで、会話のセッションから目崎のブラウザで開く。
  `/u/N` の番号は入れ替わるので、開いた画面のアカウントボタンで個人アカウントかを確かめてから読む。
- repo の GAS を直しても、Apps Script に貼るまで実機は変わらない。`gas_script_undeployed` は貼った後も次のフォーム送信まで鳴る。
