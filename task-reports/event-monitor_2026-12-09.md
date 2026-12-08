# event-monitor 2026-12-09

- data-integrity-check: events 897、errors 0、warnings 0
- audit(daily 取り込み後): urgent 0。audit-history の前回比は upcoming 163→169、events 891→897(今日の掲載6件)のみで悪化なし
- 手元の build-health-mail: 反映2件(BOTANICAL STYLE 福岡港の確定、iimono の画像外し)。残っている項目なし
- organizer_unlisted_dates(info)2件を処理
  - @tokiwapark.official 12/12: アロマのリース作り講座(WS単独)→ rejected-events に記録
  - @botalife_pachy 12/19: 予定表の「12/19 花友(大阪)」は掲載済みの花友フェスタへの出店。誤検知の類型(予定表が略称で書く)を ig-organizer-watch.known_elsewhere で aliases の先頭語も当てるように直し self-test を足した。花友フェスタ2回に alias「花友」。信号は次の daily の巡回から消える
- pending-judgments: 0件のまま
- 合図: request-run.py mail を push
