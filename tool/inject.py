#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""只注入：拉起收银台后立刻退出，不做回查轮询。

用法：inject.py <initial|add-ultra|strip-base> <别名>
"""
import sys, os, time
sys.stdout.reconfigure(encoding="utf-8")
BASE = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE)
sys.path.insert(0, BASE)

import multiline_ultra as mu
import stage_runner as sr

STAGE = sys.argv[1]
ALIAS = sys.argv[2] if len(sys.argv) > 2 else "acc"
store = mu.StateStore("multiline-ultra-report/%s.json" % ALIAS)

try:
    mu.validate_stage_state(STAGE, store.load())
except mu.StateError as exc:
    print("  [X] %s" % exc, flush=True)
    sys.exit(1)

with mu.FridaBridge(timeout=120) as bridge:
    offers = bridge.query(mu.products_for_query(STAGE))
    print("\n  目录（%d 条）：" % len(offers), flush=True)
    mu.print_offers(offers)

    fresh = {}
    for product in sr._expected(STAGE):
        token, kind, desc = sr.pick_offer(offers, product)
        if token:
            fresh[product] = token
            print("    选中 %-20s [%-7s] %s" % (product, kind, desc), flush=True)
        else:
            print("    缺失 %-20s %s" % (product, desc), flush=True)
    if len(fresh) < len(sr._expected(STAGE)):
        print("  [X] 目录不全，停止", flush=True)
        sys.exit(1)

    state = dict(store.load())
    merged = dict(state.get("offer_tokens") or {})
    merged.update(fresh)
    state["offer_tokens"] = merged

    msg = mu.build_launch_message(STAGE, offers, state)
    print("\n  收银台内容：", flush=True)
    for row in msg["items"]:
        print("    %s%s%s" % ("[保留] " if row["keep"] else "[新增/替换] ", row["product"],
                              "  <- 替换自 " + row["replaceFrom"] if row.get("replaceFrom") else ""), flush=True)

    launched = bridge.launch(msg)
    code = launched.get("code")
    print("\n  → 收银台 code=%s %s" % (code, launched.get("message") or ""), flush=True)
    if code != 0:
        sys.exit(1)
    print("  注入完成，接下来由你在模拟器里点。", flush=True)
