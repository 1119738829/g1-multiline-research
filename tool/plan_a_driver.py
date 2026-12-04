#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Plan A 原流程驱动 v2：完全复用 multiline_ultra 的业务逻辑，
   订单回查改走 Play library.db（服务端 queryPurchasesAsync 在本机注入环境下会超时）。

用法： python plan_a_driver.py <stage> <alias>
"""
import os
import sys
import time

import multiline_ultra as mu

STAGE = sys.argv[1] if len(sys.argv) > 1 else "initial"
ALIAS = sys.argv[2] if len(sys.argv) > 2 else "acc"
STATE = "multiline-ultra-report/%s.json" % ALIAS
POLL = 240
DELAY = 5


def message_products(stage):
    if stage == "initial":
        return ["g1.30gb", "g1.workspace_addon"]
    if stage == "add-ultra":
        return ["g1.30gb", "g1.ai.pro"]
    if stage == "strip-base":
        return ["g1.ai.pro"]
    return []


def lib_rows(bridge):
    return mu.query_library_purchases(bridge.device)


def run_stage(bridge, store, stage):
    state = store.load()
    mu.validate_stage_state(stage, state)
    offers = bridge.query(mu.products_for_query(stage))
    print("=== offers (%s) ===" % stage, flush=True)
    mu.print_offers(offers)

    fresh = {}
    for product in message_products(stage):
        try:
            fresh[product] = mu.select_regular_offer(offers, product)["token"]
        except mu.OfferSelectionError:
            pass
    if fresh:
        state = dict(state)
        merged = dict(state.get("offer_tokens") or {})
        merged.update(fresh)
        state["offer_tokens"] = merged

    message = mu.build_launch_message(stage, offers, state)
    override = os.environ.get("STRIP_MODE")
    if stage == "strip-base" and override:
        message["replacementMode"] = int(override)
        print("   [override] strip replacementMode=%s" % override, flush=True)
    print("=== 收银台内容 ===", flush=True)
    for row in message["items"]:
        print("   %s%s%s" % (
            "[保留] " if row["keep"] else "[新增/替换] ", row["product"],
            "  <- 替换自 " + row["replaceFrom"] if row.get("replaceFrom") else ""), flush=True)

    try:
        previous = {r.get("purchaseToken") for r in lib_rows(bridge)}
    except Exception as exc:
        print("   [warn] 基线回查失败：%s" % exc, flush=True)
        previous = set()
    if message["oldToken"]:
        previous.add(message["oldToken"])
    print("基准 token 数：%d" % len(previous), flush=True)

    launched = bridge.launch(message)
    print("=== 收银台 code=%s msg=%s ===" % (
        launched.get("code"), (launched.get("message") or "")[:150]), flush=True)
    if launched.get("code") != 0:
        return None

    print("=== 等待你在收银台确认（最长 %d 秒）===" % (POLL * DELAY), flush=True)
    purchase = None
    for i in range(POLL):
        try:
            rows = lib_rows(bridge)
        except Exception as exc:
            print("   [warn] 回查失败：%s" % exc, flush=True)
            rows = []
        if stage == "strip-base" and not os.environ.get("STRICT"):
            purchase = mu.select_deferred_strip_purchase(rows, message["oldToken"])
        elif stage == "strip-base":
            # STRICT：必须看到商品集合真的只剩 Ultra 才算成功
            purchase = mu.select_stage_purchase(rows, ["g1.ai.pro"], previous)
        else:
            purchase = mu.select_stage_purchase(rows, message["expectedProducts"], previous)
        if purchase:
            break
        if i % 6 == 0:
            print("   [轮询 %d] %s" % (
                i, [(r.get("products"), (r.get("purchaseToken") or "")[:8]) for r in rows]), flush=True)
        time.sleep(DELAY)

    if not mu.can_advance(launched, purchase):
        print("STAGE_TIMEOUT 未回查到本阶段商品完全匹配的新订单", flush=True)
        return None

    tokens = {row["product"]: row["offerToken"] for row in message["items"] if row.get("offerToken")}
    store.record(purchase, tokens, stage)
    print("STAGE_OK %s products=%s token=%s..." % (
        stage, ",".join(purchase.get("products") or []),
        (purchase.get("purchaseToken") or "")[:18]), flush=True)
    return purchase


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    store = mu.StateStore(STATE)
    with mu.FridaBridge(timeout=120) as bridge:
        stages = mu.auto_stages() if STAGE == "auto" else [STAGE]
        for stage in stages:
            if not run_stage(bridge, store, stage):
                return 1
        print("=== 最终状态 ===", flush=True)
        print(open(STATE, encoding="utf-8").read(), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
