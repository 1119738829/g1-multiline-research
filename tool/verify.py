#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""稳定读取订阅：重启 Play -> 等 10 秒 -> 连读 3 次，要求结果一致。"""
import sys, json, sqlite3, subprocess, os, time
sys.stdout.reconfigure(encoding="utf-8")
adb = os.environ.get("ADB_PATH", "adb")
S = "127.0.0.1:16384"
TOOL = os.path.dirname(os.path.abspath(__file__))

def sh(c, t=60):
    return subprocess.run([adb, "-s", S, "shell", c], capture_output=True, timeout=t).stdout.decode("utf-8", "ignore")

sh("am force-stop com.android.vending")
time.sleep(2)
sh("am start -n com.android.vending/com.google.android.finsky.activities.MainActivity")
time.sleep(10)

def snapshot():
    sh("cp /data/data/com.android.vending/databases/library.db /data/local/tmp/_v.db; chmod 666 /data/local/tmp/_v.db")
    local = os.path.join(TOOL, "logs", "_v.db")
    if os.path.exists(local):
        os.remove(local)
    subprocess.run([adb, "-s", S, "pull", "/data/local/tmp/_v.db", local], capture_output=True)
    con = sqlite3.connect(local)
    rows = con.execute("select account, doc_id, inapp_purchase_data from ownership where doc_id like '%g1.%'").fetchall()
    con.close()
    out = []
    for acc, doc, data in rows:
        k = json.loads(data) if data else {}
        out.append((acc, doc.split(":")[-1], tuple(k.get("productIds") or ()), k.get("autoRenewing")))
    return sorted(out)

prev = None
stable = None
for i in range(3):
    snap = snapshot()
    print("第 %d 次读取：%d 条" % (i + 1, len(snap)))
    for acc, sku, prods, renew in snap:
        print("   %-30s %-16s products=%s renew=%s" % (acc, sku, list(prods) or "（单项）", renew))
    if prev is not None and snap == prev:
        stable = snap
        break
    prev = snap
    time.sleep(8)

print()
if stable is None:
    print("三次读取未收敛，结果可能仍在变动")
else:
    print("已稳定。判定：")
    for acc, sku, prods, renew in stable:
        verdict = "Ultra 单独生效" if sku == "g1.ai.pro" else "仍有其他项目"
        print("   %s -> %s (renew=%s)" % (acc, verdict, renew))
