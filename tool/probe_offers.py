#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""只读：把某个 SKU 的所有 offer 连 phase 一起打出来。"""
import sys, json
import multiline_ultra as mu

SKUS = sys.argv[1:] or ["g1.30gb", "g1.workspace_addon", "g1.ai.pro"]


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    with mu.FridaBridge(timeout=120) as bridge:
        offers = bridge.query(SKUS)
        print("\n=== 原始 offer（%d 条） ===" % len(offers), flush=True)
        for o in offers:
            print("\nproduct=%s" % o.get("product"), flush=True)
            print("  offerId   = %s" % o.get("id"), flush=True)
            print("  title     = %s" % o.get("title"), flush=True)
            print("  token     = %s…" % (o.get("token") or "")[:20], flush=True)
            for i, ph in enumerate(o.get("phases") or []):
                print("    phase[%d] micros=%s period=%s cycles=%s price=%s" % (
                    i, ph.get("micros"), ph.get("period"), ph.get("cycles"), ph.get("formatted")), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
