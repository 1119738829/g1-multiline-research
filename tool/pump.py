#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""反复拉起收银台：15 秒没结果就压掉重开。

用法：pump.py <initial|add-ultra|strip-base> <别名> [轮数]
"""
import sys, os, time, json, sqlite3, subprocess
sys.stdout.reconfigure(encoding="utf-8")
BASE = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE)
sys.path.insert(0, BASE)

import multiline_ultra as mu
import stage_runner as sr

STAGE = sys.argv[1]
ALIAS = sys.argv[2]
ROUNDS = int(sys.argv[3]) if len(sys.argv) > 3 else 6
WAIT = 15

EXPECT = {
    "initial": {"g1.30gb", "g1.workspace_addon"},
    "add-ultra": {"g1.30gb", "g1.ai.pro"},
    "strip-base": {"g1.ai.pro"},
}[STAGE]

import plan_a_device as dev

dev.ADB = dev.find_adb()
dev.pick_device()
dev.ensure_vending()


def sh(c, t=30):
    return subprocess.run([dev.ADB, "-s", dev.SERIAL, "shell", c],
                          capture_output=True, timeout=t).stdout.decode("utf-8", "ignore")

def current_products():
    sh("cp /data/data/com.android.vending/databases/library.db /data/local/tmp/_p.db; chmod 666 /data/local/tmp/_p.db")
    local = os.path.join(BASE, "logs", "_p.db")
    if os.path.exists(local):
        os.remove(local)
    subprocess.run([dev.ADB, "-s", dev.SERIAL, "pull", "/data/local/tmp/_p.db", local], capture_output=True)
    con = sqlite3.connect(local)
    rows = con.execute("select inapp_purchase_data from ownership where doc_id like '%g1.%'").fetchall()
    con.close()
    best = set()
    for (data,) in rows:
        k = json.loads(data) if data else {}
        p = k.get("productIds")
        if p:
            best = set(p)
    return best

store = mu.StateStore("multiline-ultra-report/%s.json" % ALIAS)
try:
    mu.validate_stage_state(STAGE, store.load())
except mu.StateError as exc:
    print("  [X] %s" % exc, flush=True)
    sys.exit(1)

with mu.FridaBridge(timeout=120) as bridge:
    for rnd in range(1, ROUNDS + 1):
        if rnd > 1:
            print("    压掉旧收银台 …", flush=True)
            sh("input keyevent KEYCODE_BACK")
            time.sleep(2)

        offers = bridge.query(mu.products_for_query(STAGE))
        fresh = {}
        for product in sr._expected(STAGE):
            token, kind, desc = sr.pick_offer(offers, product)
            if token:
                fresh[product] = token
        if len(fresh) < len(sr._expected(STAGE)):
            print("  [X] 目录不全，停止", flush=True)
            sys.exit(1)

        state = dict(store.load())
        merged = dict(state.get("offer_tokens") or {})
        merged.update(fresh)
        state["offer_tokens"] = merged
        msg = mu.build_launch_message(STAGE, offers, state)

        print("\n  [第 %d 轮] 拉起收银台 …" % rnd, flush=True)
        launched = bridge.launch(msg)
        print("    code=%s，等你操作（%d 秒）" % (launched.get("code"), WAIT), flush=True)
        if launched.get("code") != 0:
            continue

        deadline = time.time() + WAIT
        while time.time() < deadline:
            time.sleep(4)
        got = current_products()
        print("    当前订阅：%s" % (sorted(got) or "空"), flush=True)
        if got == EXPECT:
            print("  [OK] 已达成：%s" % sorted(EXPECT), flush=True)
            sys.exit(0)
        print("    未达成，重开一个", flush=True)

print("  [X] %d 轮都没成功" % ROUNDS, flush=True)
sys.exit(1)