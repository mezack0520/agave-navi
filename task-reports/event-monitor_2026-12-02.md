# event-monitor 2026-12-02

## 監査
- audit.py: 悪化 venue_key_split 0→1。解消なし。data-integrity-check: errors 0 / warnings 0。
- 原因: 同日 agave-event-update が載せた plant-freaks-olinas-2026-12 の location に区画「2F/3F連絡通路」が入り、既存4回(オリナス錦糸町)と会場ページが割れた。

## 直したこと
- events.json: plant-freaks-olinas-2026-12 の location を「オリナス錦糸町（東京都墨田区太平4-1-2）」に。log-fix fixed 記録。
- 恒久化: merge-new-events.py に align_new_venues を追加。新規の location が同じ県の既存施設名(4字以上)＋区画なら既存の施設名に揃え、住所の括弧は残す。VENUE_SPLIT_OK は除外。self-test 追加・通過。全855件を新規扱いで当てて該当は今回の1件のみ(誤検知なし)。
- 監査の検査追加なし(venue_key_split が既に拾っている。今回は書く側を直した)。

## キュー・メール
- pending-judgments.json: 0件(積み・消し込みなし)。
- log-fix --open: coverage_gaps の skipped 2件(11/02、11/10)。現在の coverage_gaps は0件でメールに出ない。
- build-health-mail の予定: 反映1件(THE TANIKU EXPO の time)。残り項目は今回の修正で0件の見込み。
- request-run.py mail で mail-request.json を書いて同じ push に含めた。

## 後片付け
- clone 削除済み(push 確認後)。
