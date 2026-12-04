#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""每轮开新进程拉起收银台；15 秒没结果就压掉重来。

用法：retry.py <stage> <alias> [轮数]
"""
import sys, os, time, subprocess, json, sqlite3
sys.stdout.reconfigure(encoding="utf-8")
TOOL = os.path.dirname(os.path.abspath(__file__))
os.chdir(TOOL)
sys.path.insert(0, TOOL)
import plan_a_device as dev

STAGE = sys.argv[1]
ALIAS = sys.argv[2]
ROUNDS = int(sys.argv[3]) if len(sys.argv) > 3 else 6

dev.ADB = dev.find_adb()
dev.pick_device()

def sh(c, t=30):
    return subprocess.run([dev.ADB, "-s", dev.SERIAL, "shell", c],
                          capture_output=True, timeout=t).stdout.decode("utf-8", "ignore")

EXPECT = {
    "initial": {"g1.30gb", "g1.workspace_addon"},
    "add-ultra": {"g1.30gb", "g1.ai.pro"},
    "strip-base": {"g1.ai.pro"},
}[STAGE]

def current():
    sh("cp /data/data/com.android.vending/databases/library.db /data/local/tmp/_x.db; chmod 666 /data/local/tmp/_x.db")
    local = os.path.join(TOOL, "logs", "_x.db")
    if os.path.exists(local):
        os.remove(local)
    subprocess.run([dev.ADB, "-s", dev.SERIAL, "pull", "/data/local/tmp/_x.db", local],
                   capture_output=True)
    con = sqlite3.connect(local)
    rows = con.execute("select inapp_purchase_data from ownership where doc_id like '%g1.%'").fetchall()
    con.close()
    best = set()
    for (d,) in rows:
        k = json.loads(d) if d else {}
        if k.get("productIds"):
            best = set(k["productIds"])
    return best

for rnd in range(1, ROUNDS + 1):
    if rnd > 1:
        sh("input keyevent KEYCODE_BACK")
        time.sleep(2)
    dev.ensure_vending()
    print("\n  === 第 %d 轮 ===" % rnd, flush=True)
    p = subprocess.run([sys.executable, "-u", os.path.join(TOOL, "pump.py"), STAGE, ALIAS, "1"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    tail = [l for l in (p.stdout or "").splitlines() if l.strip()][-4:]
    for l in tail:
        print("   " + l.strip(), flush=True)
    got = current()
    print("   库中订阅：%s" % (sorted(got) or "空"), flush=True)
    if got == EXPECT:
        print("  [OK] 达成：%s" % sorted(EXPECT), flush=True)
        sys.exit(0)

print("  [X] %d 轮都没成功" % ROUNDS, flush=True)
sys.exit(1)
