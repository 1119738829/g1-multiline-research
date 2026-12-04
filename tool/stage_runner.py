#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""阶段执行器：单阶段 / 连续自动两种模式。

关键点：
- 回查统一走 Play 的 library.db（注入环境里 queryPurchasesAsync 不可靠）
- 连续模式复用同一个 Frida 会话，不再反复重启 frida-server / 重启应用
- 第三步前由调用方决定是否等待人工确认
"""

import time

import multiline_ultra as mu

POLL = 240
DELAY = 5


def describe_offer(o):
    parts = []
    for ph in o.get("phases") or []:
        parts.append("%s/%s%s" % (
            ph.get("formatted"), ph.get("period"),
            "x%s" % ph.get("cycles") if ph.get("cycles") else ""))
    return " → ".join(parts) or "?"


def pick_offer(offers, product):
    """优先常规付费；没有则退回促销/试用型 offer。"""
    cands = [o for o in offers if o.get("product") == product and o.get("token")]
    if not cands:
        return None, None, "目录中没有该商品"

    regular, promo = [], []
    for o in cands:
        phases = o.get("phases") or []
        if not phases:
            continue
        last = phases[-1]
        raw = str(last.get("micros") or "0")
        micros = int(raw) if raw.lstrip("-").isdigit() else 0
        if len(phases) == 1 and last.get("period") == "P1M" and micros > 0:
            regular.append((micros, o))
        elif last.get("period") == "P1M":
            free_first = any(int(str(p.get("micros") or "0")) == 0 for p in phases[:-1])
            promo.append((0 if free_first else 1, micros, o))

    if regular:
        micros, o = sorted(regular, key=lambda x: x[0])[0]
        return o["token"], "regular", describe_offer(o)
    if promo:
        promo.sort(key=lambda x: (x[0], x[1]))
        o = promo[0][2]
        return o["token"], "promo", describe_offer(o)
    return None, None, "只有非 P1M 或零价格 offer：%s" % ", ".join(describe_offer(o) for o in cands)


def _expected(stage):
    return {
        "initial": ["g1.30gb", "g1.workspace_addon"],
        "add-ultra": ["g1.30gb", "g1.ai.pro"],
        "strip-base": ["g1.ai.pro"],
    }.get(stage, [])


def _rows(bridge):
    return mu.query_library_purchases(bridge.device)


def run_stage(bridge, store, stage, strict=True, mode=None, timeout_min=20):
    """在已有会话里跑一个阶段。返回 (ok, message)。"""
    state = store.load()
    try:
        mu.validate_stage_state(stage, state)
    except mu.StateError as exc:
        return False, str(exc)

    offers = bridge.query(mu.products_for_query(stage))
    print("\n  商品目录（%d 条）：" % len(offers), flush=True)
    mu.print_offers(offers)

    fresh, missing = {}, []
    for product in _expected(stage):
        token, kind, desc = pick_offer(offers, product)
        if token:
            fresh[product] = token
            print("    选中 %-20s [%-7s] %s" % (product, kind, desc), flush=True)
        else:
            missing.append((product, desc))
            print("    缺失 %-20s %s" % (product, desc), flush=True)

    if missing:
        names = "、".join(p for p, _ in missing)
        return False, ("目录里没有 %s。\n"
                       "        该商品只在美区目录出现；请确认这个号的计费国家是美国\n"
                       "        （Play → 付款和订阅 → 支付方式，加一张美国发行的卡），\n"
                       "        然后用菜单 6 复验：出现 g1.30gb US$0.89 才可下单。" % names)

    if fresh:
        state = dict(state)
        merged = dict(state.get("offer_tokens") or {})
        merged.update(fresh)
        state["offer_tokens"] = merged

    try:
        message = mu.build_launch_message(stage, offers, state)
    except mu.OfferSelectionError as exc:
        return False, "选 offer 失败：%s" % exc

    if mode and stage == "strip-base":
        message["replacementMode"] = int(mode)

    print("\n  收银台内容：", flush=True)
    for row in message["items"]:
        print("    %s%s%s" % (
            "[保留] " if row["keep"] else "[新增/替换] ",
            row["product"],
            "  <- 替换自 " + row["replaceFrom"] if row.get("replaceFrom") else ""), flush=True)

    try:
        previous = {r.get("purchaseToken") for r in _rows(bridge)}
    except Exception:
        previous = set()
    if message.get("oldToken"):
        previous.add(message["oldToken"])

    # 关键：只认本次启动之后产生的订单。
    # library.db 可能残留其他账号的旧记录（商品集合与本阶段期望完全相同时），
    # 不按时间过滤会把旧记录误判成本次的新订单。
    started_ms = int(time.time() * 1000) - 120000

    launched = bridge.launch(message)
    print("\n  → 收银台已弹出（code=%s），请到模拟器里操作" % launched.get("code"), flush=True)
    if launched.get("code") != 0:
        return False, "拉起失败：%s" % (launched.get("message") or launched)

    deadline = time.time() + timeout_min * 60
    purchase = None
    last = None
    while time.time() < deadline:
        try:
            rows = [r for r in _rows(bridge)
                    if int(r.get("purchaseTime") or 0) >= started_ms]
        except Exception:
            rows = []
        if stage == "strip-base" and not strict:
            purchase = mu.select_deferred_strip_purchase(rows, message["oldToken"])
        else:
            purchase = mu.select_stage_purchase(rows, message["expectedProducts"], previous)
        if purchase:
            break
        snap = [(r.get("products"), (r.get("purchaseToken") or "")[:8]) for r in rows]
        if snap != last:
            print("    等待中… 当前订阅：%s" % snap, flush=True)
            last = snap
        time.sleep(DELAY)

    if not mu.can_advance(launched, purchase):
        return False, "没有回查到本阶段的新订单"

    tokens = {r["product"]: r["offerToken"] for r in message["items"] if r.get("offerToken")}
    store.record(purchase, tokens, stage)
    return True, "完成：products=%s" % ",".join(purchase.get("products") or [])


def run_one(stage, alias, strict=True, mode=None, timeout_min=20):
    """单阶段入口（自己开一个会话）。"""
    store = mu.StateStore("multiline-ultra-report/%s.json" % alias)
    with mu.FridaBridge(timeout=120) as bridge:
        return run_stage(bridge, store, stage, strict=strict, mode=mode, timeout_min=timeout_min)


def run_auto(alias, wait_before_strip, timeout_min=20):
    """连续模式：一个会话跑 1→2，等人工确认后再跑 3。"""
    store = mu.StateStore("multiline-ultra-report/%s.json" % alias)
    with mu.FridaBridge(timeout=120) as bridge:
        for stage in ("initial", "add-ultra"):
            print("\n  ── %s ──" % stage, flush=True)
            ok, msg = run_stage(bridge, store, stage, strict=True, timeout_min=timeout_min)
            print("  %s %s" % ("[OK]" if ok else "[X]", msg), flush=True)
            if not ok:
                return False, "在 %s 阶段停止" % stage
            if stage == "add-ultra":
                print("\n  等 10 秒让 Play 订阅状态稳定 …", flush=True)
                time.sleep(10)

        if not wait_before_strip():
            return False, "人工取消，未执行第三步"

        print("\n  ── strip-base ──", flush=True)
        ok, msg = run_stage(bridge, store, "strip-base", strict=True, timeout_min=timeout_min)
        print("  %s %s" % ("[OK]" if ok else "[X]", msg), flush=True)
        return ok, msg


def market(alias):
    store = mu.StateStore("multiline-ultra-report/%s.json" % alias)
    with mu.FridaBridge(timeout=120) as bridge:
        offers = bridge.query(["g1.30gb", "g1.workspace_addon", "g1.ai.pro"])
        print("\n  === 商品目录 ===", flush=True)
        mu.print_offers(offers)
        print("\n  === 选择结果 ===", flush=True)
        for product in ("g1.30gb", "g1.workspace_addon", "g1.ai.pro"):
            token, kind, desc = pick_offer(offers, product)
            if token:
                print("   %-20s [%-7s] %s" % (product, kind, desc), flush=True)
            else:
                print("   %-20s [  缺失  ] %s" % (product, desc), flush=True)
        has_base = any(o.get("product") == "g1.30gb" for o in offers)
        print("\n  资格闸门：%s" % ("通过" if has_base else "不通过 —— 目录里没有 g1.30gb"), flush=True)
        if not has_base:
            print("  说明：g1.30gb 只在美区目录出现；价格非 US$ 开头即计费国家不对。", flush=True)
            print("        解决：给账号加美国发行的卡。", flush=True)
        print("\n  === 当前订阅 ===", flush=True)
        mu.print_purchases(_rows(bridge))
        return has_base