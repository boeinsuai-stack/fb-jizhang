#!/usr/bin/env bash
# 一键跑全套测试。用法：tests/run_all.sh [旧 fixture.json] [v2 种子.json]
# 不给 fixture 只跑五套不需要真实数据的（跟 GitHub 上自动跑的一样）；真实数据放仓库外面，不要提交
# Chrome 不在 /usr/bin/google-chrome 时：CHROME=/path/to/chrome tests/run_all.sh ...
set -u
cd "$(dirname "$0")/.."
F="${1:-}"; S="${2:-}"; fail=0
run() { echo "== $*"; if "$@" > /tmp/fbjz-test.log 2>&1; then tail -1 /tmp/fbjz-test.log; else grep "❌" /tmp/fbjz-test.log; tail -3 /tmp/fbjz-test.log; fail=1; fi; }
run python3 tests/test_offline_resv.py
run python3 tests/test_sync.py
run python3 tests/test_realsdk.py
run python3 tests/test_v2_failsafe.py
run python3 tests/test_xfer_price.py
run python3 tests/test_offset.py
run python3 tests/test_offset_fifo.py
run python3 tests/test_restore.py
run python3 tests/test_resv_release.py
run python3 tests/test_update.py
run python3 tests/test_update_sw.py
run python3 tests/test_fast_start.py
run python3 tests/test_rank.py
run python3 tests/test_weeks.py
run python3 tests/test_cust_bal.py
run python3 tests/test_pay_mix.py
run python3 tests/test_resv_note.py
run python3 tests/test_snapshot.py
run python3 tests/test_followup.py
run python3 tests/test_handoff.py
run python3 tests/test_settle_date.py
run python3 tests/test_meet.py
run python3 tests/test_meet_default.py
run python3 tests/test_pstock.py
run python3 tests/test_split_settle.py
run python3 tests/test_gift.py
run python3 tests/test_pnames.py
run python3 tests/test_po_swap.py
run python3 tests/test_place_fu.py
run python3 tests/test_cost_book.py
run python3 tests/test_restock.py
run python3 tests/test_resv_form.py
run python3 tests/test_po_tidy.py
run python3 tests/test_consign.py
run python3 tests/test_today.py
run python3 tests/test_xswap.py
run python3 tests/test_pprice.py
run python3 tests/test_fifo_gap.py
run python3 tests/test_copy_flavours.py
run node tests/orderparse_test.js
run node tests/parsenew_test.js
run node tests/parsesale_test.js
if [ -n "$F" ]; then run node tests/parsesale_test.js "$F"; fi
run python3 tests/test_paste_flavors.py
run python3 tests/test_item_del.py
run python3 tests/test_fruit_group.py
run python3 tests/test_settle_pick.py
run python3 tests/test_disc_bal_copy.py
run python3 tests/test_po_refund.py
run python3 tests/test_stock_zero.py
run python3 tests/test_rcv_stepper.py
run python3 tests/test_picker.py
run python3 tests/test_by_tag.py
run python3 tests/test_ser_lines.py
run python3 tests/test_open_fast.py
run python3 tests/test_paste_order.py
run python3 tests/test_cust_rename.py
run python3 tests/test_promo.py
run python3 tests/test_copyfmt_cache.py
run python3 tests/test_series_puffs.py
run python3 tests/test_guide.py
run python3 tests/test_settle_partial.py
run python3 tests/test_inv_mode.py
run python3 tests/test_resv_copy.py
run python3 tests/test_po_quick.py
run python3 tests/test_sheet.py
run node tests/v2_cases.js
run python3 tests/test_mirror.py
run python3 tests/test_relay_lite.py
if [ -n "$F" ]; then
  [ -n "$S" ] || { S=$(mktemp --suffix=.json); node tests/v2_seed.js "$F" "$S" > /dev/null; }
  run node tests/v2_roundtrip.js "$F"
  run python3 tests/test_v2_diff.py "$F" "$S"
  run python3 tests/test_v2_migrate.py "$F"
  run python3 tests/test_v2_relay.py "$F" "$S"
  run python3 tests/test_restore.py "$F"
  for sd in 1 2 3; do run node tests/v2_fuzz.js "$F" 2000 $sd; done
fi
[ $fail = 0 ] && echo "全部通过" || { echo "有没通过的"; exit 1; }
