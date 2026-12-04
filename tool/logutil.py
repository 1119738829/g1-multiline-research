#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""统一输出：控制台即时刷新 + 落盘日志。"""

import datetime
from pathlib import Path

LOGDIR = Path(__file__).resolve().parent / "logs"
_handle = None
_t0 = datetime.datetime.now()


def _elapsed():
    return (datetime.datetime.now() - _t0).total_seconds()


def start():
    global _handle
    if _handle:
        return
    try:
        LOGDIR.mkdir(parents=True, exist_ok=True)
        name = "run-%s.log" % datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        _handle = open(LOGDIR / name, "w", encoding="utf-8")
        log("日志：%s" % (LOGDIR / name))
    except Exception:
        _handle = None


def log(msg=""):
    try:
        print(msg, flush=True)
    except Exception:
        pass
    if _handle:
        try:
            _handle.write(msg + "\n")
            _handle.flush()
        except Exception:
            pass


def step(msg):
    log("")
    log("  >> %s   (+%.1fs)" % (msg, _elapsed()))


def ok(msg):
    log("     [OK] " + msg)


def warn(msg):
    log("     [!]  " + msg)


def fail(msg):
    log("     [X]  " + msg)
