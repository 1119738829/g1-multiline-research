#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一键菜单：连 MuMu → 选阶段 → 注入 → 回查。"""

import os
import sys
import time

import logutil as L
import mm
import payfill
import stage_runner

ALIAS_DEFAULT = "acc1"
_LAST_ALIAS = ""


def head(title):
    L.log("")
    L.log("=" * 58)
    L.log("  " + title)
    L.log("=" * 58)


def ask_alias():
    global _LAST_ALIAS
    default = _LAST_ALIAS or ALIAS_DEFAULT
    try:
        a = input("  账号别名（字母数字，用于区分状态文件）[%s]: " % default).strip()
    except EOFError:
        a = ""
    _LAST_ALIAS = a or default
    return _LAST_ALIAS


def do_connect():
    head("连接 MuMu 并自检")
    serial = mm.connect()
    if not serial:
        L.log("     没连上，尝试自动拉起 MuMu 实例 0 …")
        if mm.launch_emulator():
            mm.countdown(35, "等待模拟器启动")
            serial = mm.connect()
    if not serial:
        L.fail("没找到设备：先启动 MuMu，并在设置里开 ADB 调试")
        return False
    mm.ensure_root()
    ok, msg = mm.ensure_frida_server()
    ok2, msg2 = mm.push_billing_module()
    mm.status()
    L.log("")
    L.log("  自检结束：%s" % ("全部通过" if (ok and ok2) else "有项目未通过，见上面 [X]"))
    return ok and ok2


def do_stage(stage, strict=True, mode=None):
    alias = ask_alias()
    L.log("")
    L.log("  开始执行：%s（状态文件 multiline-ultra-report/%s.json）" % (stage, alias))
    try:
        ok, msg = stage_runner.run_one(stage, alias, strict=strict, mode=mode)
    except Exception as exc:
        ok, msg = False, "%s: %s" % (type(exc).__name__, exc)
    L.log("")
    L.log("  %s %s" % ("[OK]" if ok else "[X]", msg))
    return ok


def do_market():
    alias = ask_alias()
    try:
        stage_runner.market(alias)
    except Exception as exc:
        L.fail("%s: %s" % (type(exc).__name__, exc))


def do_auto():
    alias = ask_alias()
    L.log("")
    L.log("  连续模式：一个会话跑完第一步和第二步，")
    L.log("  收银台每次弹出后请你手动点确认；第三步等你输入「开始」。")

    def wait_before_strip():
        L.log("")
        L.log("  ============================================")
        L.log("   第一步、第二步已完成。")
        L.log("   到 Play 订阅页确认上面显示 Ultra 之后，")
        L.log("   输入 开始 执行第三步（移除 30GB）。")
        L.log("   直接回车 = 放弃")
        L.log("  ============================================")
        try:
            ans = input("  > ").strip()
        except EOFError:
            return False
        return ans in ("开始", "开始吧", "y", "Y", "yes", "1")

    try:
        ok, msg = stage_runner.run_auto(alias, wait_before_strip)
    except Exception as exc:
        ok, msg = False, "%s: %s" % (type(exc).__name__, exc)
    L.log("")
    L.log("  %s %s" % ("[OK]" if ok else "[X]", msg))


def do_subs_only():
    """不注入 frida，仅读 Play 本地库，看当前订阅。"""
    head("当前订阅（只读，不注入）")
    if not mm.SERIAL:
        mm.connect()
    if not mm.SERIAL:
        L.fail("未连接设备")
        return
    mm.ensure_root()
    mm.adb("shell", "cp /data/data/com.android.vending/databases/library.db /data/local/tmp/_q.db", timeout=30)
    mm.adb("shell", "chmod 666 /data/local/tmp/_q.db", timeout=20)
    local = mm.BASE / "logs" / "_subs.db"
    if local.is_file():
        local.unlink()
    rc, _o, _e = mm.adb("pull", "/data/local/tmp/_q.db", str(local), timeout=60)
    if rc != 0 or not local.is_file():
        L.fail("拉取 library.db 失败（确认 adb root 已生效）")
        return
    import json
    import sqlite3
    con = sqlite3.connect(str(local))
    rows = con.execute(
        "select account, doc_id, inapp_purchase_data from ownership where doc_id like '%g1.%'"
    ).fetchall()
    con.close()
    if not rows:
        L.log("  没有任何 g1.* 订阅记录")
        return
    for acc, doc, data in rows:
        j = json.loads(data) if data else {}
        prod = j.get("productIds")
        sku = doc.split(":")[-1]
        L.log("  %-32s %-16s %s" % (acc, sku, prod if prod else "（单项，见左侧 SKU）"))
        if j:
            L.log("       renew=%s state=%s order=%s" % (
                j.get("autoRenewing"), j.get("purchaseState"), j.get("orderId")))


def do_profile():
    while True:
        head("账号与支付信息")
        print("  1. 录入 / 修改（卡号、有效期、CVV、姓名、地址…）")
        print("  2. 查看（卡号中间位打码）")
        print("  3. 在模拟器表单上自动填充（不代按保存）")
        print("  0. 返回")
        c = input("  选择: ").strip()
        if c == "1":
            payfill.edit()
        elif c == "2":
            payfill.show()
        elif c == "3":
            payfill.autofill()
        elif c == "0":
            return


def do_open_play():
    head("打开页面")
    print("  1. Play 商店首页（用于添加账号）")
    print("  2. Play 支付方式页面（用于添加卡）")
    print("  0. 返回")
    c = input("  选择: ").strip()
    if c == "1":
        mm.sh("monkey -p com.android.vending -c android.intent.category.LAUNCHER 1", 30)
        print("  已打开 Play，登录账号请手动操作")
    elif c == "2":
        mm.sh("am start -a android.intent.action.VIEW -d 'https://play.google.com/store/account/paymentmethods'", 30)
        print("  已尝试打开支付方式页，若跳到浏览器请手动切到 Play")


def check_only():
    """非交互自检：给 bat 的快速验证入口。"""
    head("环境自检")
    serial = mm.connect()
    if not serial:
        print("  [X] 未连接设备，尝试拉起 MuMu …")
        mm.launch_emulator()
        time.sleep(35)
        serial = mm.connect()
    if not serial:
        L.fail("仍然没有设备")
        return 1
    mm.ensure_root()
    ok, _ = mm.ensure_frida_server()
    mm.status()
    return 0 if ok else 1


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    L.start()
    if "--check" in sys.argv:
        return check_only()
    while True:
        head("Google One 多商品订阅 · 一键工具")
        print("  1. 连接 MuMu 并自检")
        print("  2. 第一步：30GB + Add-On")
        print("  3. 第二步：换成 AI Ultra")
        print("  4. 第三步：移除 30GB（只留 Ultra）")
        print("  5. 全自动三步")
        print("  6. 只读查询（目录 + 当前订阅）")
        print("  7. 账号与支付信息")
        print("  8. 打开 Play（加账号 / 加卡）")
        print("  9. 查当前订阅（只读，不注入）")
        print("  0. 退出")
        try:
            c = input("\n  选择: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if c == "1":
            do_connect()
        elif c == "2":
            do_stage("initial")
        elif c == "3":
            do_stage("add-ultra")
        elif c == "4":
            do_stage("strip-base", strict=True)
        elif c == "5":
            do_auto()
        elif c == "6":
            do_market()
        elif c == "7":
            do_profile()
        elif c == "8":
            do_open_play()
        elif c == "9":
            do_subs_only()
        elif c == "0":
            return 0
        else:
            print("  无效选择")


if __name__ == "__main__":
    sys.exit(main())