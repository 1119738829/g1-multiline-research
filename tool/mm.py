#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MuMu 连接与设备环境：adb 定位 / 连接 / root / frida-server / 自检。
   每一步都有即时输出，不会出现长时间静默。"""

import os
import socket
import subprocess
import time
from pathlib import Path

import logutil as L

BASE = Path(__file__).resolve().parent
RUNTIME = BASE / ".runtime"
FRIDA_MODULE = "/data/local/tmp/module_910.apk"
ADB = None
SERIAL = None

ADB_CANDIDATES = [
    os.environ.get("ADB_PATH", ""),
    r"E:\Program Files\Netease\MuMu Player 12\shell\adb.exe",
    r"E:\Program Files\Netease\MuMu Player 12\nx_main\adb.exe",
    os.path.expandvars(r"%ProgramFiles%\Netease\MuMu Player 12\shell\adb.exe"),
    r"C:\Program Files\Netease\MuMuPlayer-12.0\shell\adb.exe",
    r"C:\Program Files\Netease\MuMu\nx_main\adb.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Android\Sdk\platform-tools\adb.exe"),
    "adb.exe", "adb",
]

PORTS = ("16384", "7555", "16416", "62001", "21503", "5555")

MUMU_MANAGER = [
    r"E:\Program Files\Netease\MuMu Player 12\nx_main\MuMuManager.exe",
    os.path.expandvars(r"%ProgramFiles%\Netease\MuMu Player 12\nx_main\MuMuManager.exe"),
    r"C:\Program Files\Netease\MuMu Player 12\nx_main\MuMuManager.exe",
]


def _run(cmd, timeout=60):
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=timeout)
        return p.returncode, p.stdout.decode("utf-8", "ignore"), p.stderr.decode("utf-8", "ignore")
    except Exception as exc:
        return 1, "", str(exc)


def find_adb():
    global ADB
    if ADB:
        return ADB
    for cand in ADB_CANDIDATES:
        if not cand:
            continue
        if cand in ("adb", "adb.exe"):
            rc, _, _ = _run([cand, "version"], 10)
        elif Path(cand).exists():
            rc, _, _ = _run([cand, "version"], 10)
        else:
            continue
        if rc == 0:
            ADB = cand
            return ADB
    return None


def adb(*args, timeout=60):
    if not find_adb():
        raise RuntimeError("找不到 adb")
    cmd = [ADB] + (["-s", SERIAL] if SERIAL else []) + [str(a) for a in args]
    return _run(cmd, timeout)


def sh(cmd, timeout=60):
    rc, out, err = adb("shell", cmd, timeout=timeout)
    return (out or err).strip()


def countdown(seconds, label="等待"):
    """单行刷新倒计时，不刷屏。"""
    import sys as _sys
    for i in range(seconds, 0, -1):
        _sys.stdout.write("\r     %s %2d 秒 " % (label, i))
        _sys.stdout.flush()
        time.sleep(1)
    _sys.stdout.write("\r" + " " * 40 + "\r")
    _sys.stdout.flush()


def _port_open(port, host="127.0.0.1", wait=0.25):
    try:
        with socket.create_connection((host, int(port)), timeout=wait):
            return True
    except Exception:
        return False


def connect():
    """连 MuMu：只探测真正在监听的端口，连上立刻返回。"""
    global SERIAL
    L.step("定位 adb")
    if not find_adb():
        L.fail("没找到 adb.exe")
        return None
    L.ok(ADB)

    L.step("探测模拟器端口")
    opened = [p for p in PORTS if _port_open(p)]
    if not opened:
        L.warn("常见端口都没在监听（%s）" % ", ".join(PORTS))
    else:
        L.ok("在监听：%s" % ", ".join(opened))

    def devices():
        _, out, _ = _run([ADB, "devices"], 20)
        rows = []
        for line in out.splitlines()[1:]:
            parts = line.split()
            if len(parts) >= 2 and parts[1] == "device":
                rows.append(parts[0])
        return rows

    L.step("读取设备列表")
    found = devices()
    if found:
        L.ok("已有在线设备：%s" % ", ".join(found))
    else:
        for port in opened:
            L.log("     尝试连接 127.0.0.1:%s …" % port)
            _run([ADB, "connect", "127.0.0.1:%s" % port], 10)
            found = devices()
            if found:
                break

    if not found:
        L.fail("没有可用设备")
        return None

    pref = [c for c in found if c.startswith("127.0.0.1")]
    SERIAL = (pref or found)[0]
    L.ok("使用设备：%s" % SERIAL)
    return SERIAL


def launch_emulator():
    for cand in MUMU_MANAGER:
        if Path(cand).is_file():
            L.log("     调用 MuMuManager 启动实例 0 …")
            _run([cand, "control", "-v", "0", "launch"], 60)
            return True
    return False


def ensure_root():
    if not SERIAL:
        connect()
    if not SERIAL:
        L.fail("未连接设备，无法检查 root")
        return False
    L.step("检查 root")
    uid = sh("id", 15)
    if "uid=0" in uid:
        L.ok("已是 root")
        return True
    L.log("     非 root，执行 adb root（会重启 adbd，稍等）…")
    adb("root", timeout=20)
    for i in range(15):
        time.sleep(1)
        if SERIAL:
            _run([ADB, "connect", SERIAL], 10)
        if "uid=0" in sh("id", 10):
            L.ok("root 已就绪（%d 秒）" % (i + 1))
            return True
    L.fail("root 失败")
    return False


def ensure_frida_server():
    L.step("准备 frida-server")
    try:
        import frida
    except Exception:
        L.fail("本机没装 frida")
        return False, "缺少 frida"
    ver = frida.__version__
    remote = "/data/local/tmp/frida-server-%s" % ver
    L.log("     本机 frida %s" % ver)
    if not sh("ls %s 2>/dev/null" % remote, 20):
        local = RUNTIME / ("frida-server-%s" % ver)
        if local.is_file():
            L.log("     推送本地缓存 frida-server（约 110MB，请稍等）…")
            adb("push", str(local), remote, timeout=180)
            sh("chmod 755 %s" % remote, 20)
            L.ok("已推送")
        else:
            L.fail("设备与本机都没有 frida-server %s" % ver)
            return False, "缺少 frida-server"
    L.log("     清理旧进程并启动 …")
    sh("ps -A | grep frida | awk '{print $2}' | xargs -r kill -9", 20)
    subprocess.Popen([ADB, "-s", SERIAL, "shell", "%s -l 0.0.0.0:27042" % remote],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for i in range(20):
        time.sleep(1)
        if "27042" in sh("ss -ltnp | grep 27042", 15):
            _run([ADB, "forward", "tcp:27042", "tcp:27042"], 15)
            L.ok("已监听 27042（%d 秒）" % (i + 1))
            return True, "frida-server %s 已就绪" % ver
    L.fail("frida-server 启动失败")
    return False, "frida-server 启动失败"


def push_billing_module():
    L.step("推送 Billing 模块")
    src = BASE / "modules" / "module_910.apk"
    if not src.is_file():
        L.fail("缺少 modules/module_910.apk")
        return False, "缺少 Billing 模块"
    adb("push", str(src), FRIDA_MODULE, timeout=180)
    L.ok("已推送")
    return True, "Billing 模块就绪"


def status():
    L.step("设备状态")
    info = {}
    info["adb"] = ADB or "未找到"
    info["serial"] = SERIAL or "未连接"
    info["root"] = "是" if "uid=0" in sh("id", 15) else "否"
    info["abi"] = sh("getprop ro.product.cpu.abi", 15)
    info["android"] = sh("getprop ro.build.version.release", 15)
    info["proxy"] = sh("settings get global http_proxy", 15)
    info["google_one"] = "已装" if sh("pm path com.google.android.apps.subscriptions.red", 20) else "未装"
    info["play"] = "运行中" if sh("pidof com.android.vending", 15) else "未运行"
    for k, v in info.items():
        L.log("     %-10s %s" % (k, v))
    return info