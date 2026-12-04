#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按 library.db 的真实订阅补写状态文件，再交给 inject 用。

用法：sync_state.py <别名>
自动判断当前处在哪一步：
  [30gb, addon] -> initial
  [30gb, ai.pro] -> add-ultra
  [ai.pro]       -> strip-base
"""
import sys, os, json, sqlite3, subprocess
sys.stdout.reconfigure(encoding="utf-8")

ALIAS = sys.argv[1]
TOOL = os.path.dirname(os.path.abspath(__file__))
adb = os.environ.get("ADB_PATH", "adb")
S = "127.0.0.1:16384"

def sh(c):
    return subprocess.run([adb, "-s", S, "shell", c], capture_output=True).stdout.decode("utf-8", "ignore")

sh("cp /data/data/com.android.vending/databases/library.db /data/local/tmp/_s.db; chmod 666 /data/local/tmp/_s.db")
local = os.path.join(TOOL, "logs", "_s.db")
if os.path.exists(local):
    os.remove(local)
subprocess.run([adb, "-s", S, "pull", "/data/local/tmp/_s.db", local], capture_output=True)

con = sqlite3.connect(local)
rows = con.execute("select doc_id, inapp_purchase_data from ownership where doc_id like '%g1.%'").fetchall()
con.close()

best = None
for doc, data in rows:
    k = json.loads(data) if data else {}
    prods = k.get("productIds")
    if prods and (best is None or len(prods) > len(best.get("productIds") or [])):
        best = k

if not best:
    print("库里没有 g1.* 订阅")
    sys.exit(1)

prods = sorted(best["productIds"])
stage_map = {
    ("g1.30gb", "g1.workspace_addon"): "initial",
    ("g1.30gb", "g1.ai.pro"): "add-ultra",
    ("g1.ai.pro",): "strip-base",
}
stage = stage_map.get(tuple(prods), "initial")

p = os.path.join(TOOL, "multiline-ultra-report", "%s.json" % ALIAS)
state = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {
    "version": 1, "offer_tokens": {}, "history": []}
state["latest_token"] = best.get("purchaseToken", "")
state["products"] = best["productIds"]
state["last_stage"] = stage
hist = [h for h in state.get("history") or [] if h.get("stage") != stage]
hist.append({"stage": stage,
             "purchaseToken": best.get("purchaseToken", ""),
             "products": best["productIds"],
             "purchaseTime": best.get("purchaseTime", 0)})
state["history"] = hist
json.dump(state, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
print("状态已同步：last_stage=%s products=%s" % (stage, prods))
print("下一步可用：", "add-ultra" if stage == "initial" else ("strip-base" if stage == "add-ultra" else "已完成"))
