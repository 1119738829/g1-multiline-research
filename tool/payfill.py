#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""账号与支付信息：本地保存 + 在模拟器上按字段自动填充（不代按保存按钮）。"""

import json
import re
import subprocess
import time
from pathlib import Path

import mm

PROFILE = Path(__file__).resolve().parent / "profile.json"

FIELDS = [
    ("card_number", "卡号", "Card number / 卡号"),
    ("expiry", "有效期 MM/YY", "MM/YY"),
    ("cvv", "安全码 CVV", "CVV"),
    ("holder", "持卡人姓名", "Name on card"),
    ("country", "国家/地区（如 US）", "Country"),
    ("zip", "邮编 ZIP", "ZIP"),
    ("address1", "地址第一行", "Address line 1"),
    ("city", "城市", "City"),
    ("state", "州/省（如 CA）", "State"),
    ("phone", "电话", "Phone"),
]


def load():
    if not PROFILE.is_file():
        return {}
    try:
        return json.loads(PROFILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save(data):
    PROFILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print("  已保存到 profile.json（含敏感信息，别提交到任何仓库）")


def edit():
    data = load()
    print("\n  逐项输入，直接回车 = 保留原值，输入 -  = 清空该项\n")
    for key, label, _hint in FIELDS:
        old = data.get(key, "")
        shown = ("*" * (len(old) - 4) + old[-4:]) if key == "card_number" and len(old) > 4 else old
        try:
            val = input("  %s [%s]: " % (label, shown or "空")).strip()
        except EOFError:
            break
        if val == "-":
            data.pop(key, None)
        elif val:
            data[key] = val
    save(data)


def show():
    data = load()
    if not data:
        print("  还没有录入任何信息")
        return
    for key, label, _ in FIELDS:
        v = data.get(key)
        if not v:
            continue
        if key == "card_number" and len(v) > 4:
            v = "*" * (len(v) - 4) + v[-4:]
        if key == "cvv":
            v = "***"
        print("  %-12s %s" % (label, v))


def _ui():
    mm.sh("uiautomator dump /sdcard/_ui.xml", 30)
    rc, out, err = mm.adb("shell", "cat /sdcard/_ui.xml", timeout=30)
    xml = out or ""
    nodes = []
    for m in re.finditer(r"<node[^>]*>", xml):
        tag = m.group(0)
        cls = re.search(r'class="([^"]*)"', tag)
        rid = re.search(r'resource-id="([^"]*)"', tag)
        txt = re.search(r'text="([^"]*)"', tag)
        bounds = re.search(r'bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', tag)
        if not bounds:
            continue
        nodes.append({
            "class": cls.group(1) if cls else "",
            "id": rid.group(1) if rid else "",
            "text": txt.group(1) if txt else "",
            "bounds": tuple(int(x) for x in bounds.groups()),
        })
    return nodes


def _tap(bounds):
    x = (bounds[0] + bounds[2]) // 2
    y = (bounds[1] + bounds[3]) // 2
    mm.sh("input tap %d %d" % (x, y), 20)


def _type(text):
    safe = text.replace(" ", "%s")
    mm.sh('input text "%s"' % safe, 20)


KEYMAP = [
    (("card number", "卡号", "cardnumber"), "card_number"),
    (("expiry", "有效期", "mm/yy", "exp"), "expiry"),
    (("cvv", "安全码", "cvc"), "cvv"),
    (("name on card", "持卡人", "name"), "holder"),
    (("zip", "邮编"), "zip"),
    (("address", "地址"), "address1"),
    (("city", "城市"), "city"),
    (("state", "州"), "state"),
    (("phone", "电话"), "phone"),
]


def autofill():
    """在当前的「添加卡/地址」页面上按字段自动填入。不点保存。"""
    data = load()
    if not data:
        print("  先录入信息（菜单 7 → 1）")
        return
    print("\n  请先在模拟器里打开「添加信用卡/借记卡」页面，然后回车开始填充")
    input("  按回车继续…")
    nodes = _ui()
    edits = [n for n in nodes if "EditText" in n["class"]]
    if not edits:
        print("  没找到输入框，确认页面已停在表单上")
        return
    edits.sort(key=lambda n: (n["bounds"][1], n["bounds"][0]))
    filled = 0
    for node in edits:
        label = (node["id"] + " " + node["text"]).lower()
        key = None
        for keys, k in KEYMAP:
            if any(w in label for w in keys) and data.get(k):
                key = k
                break
        if not key:
            continue
        _tap(node["bounds"])
        time.sleep(0.4)
        mm.sh("input keyevent KEYCODE_MOVE_END", 10)
        _type(data[key])
        filled += 1
        print("  填入 %s -> %s" % (key, node["id"] or node["class"]))
        time.sleep(0.3)
    print("\n  共填入 %d 个字段。**请自己核对后再点保存**。" % filled)
    print("  识别不到的字段请手动补，例如国家下拉、州下拉。")
