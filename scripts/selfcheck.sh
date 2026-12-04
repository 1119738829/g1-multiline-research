#!/usr/bin/env bash
# 通用环境自检（替换 <SERIAL> <GOOGLE_ONE_PKG> <PLAY_PKG> 后执行）
set -u

SERIAL="${SERIAL:-}"
AIF="${AIF:-${SERIAL:+-s $SERIAL}}"

echo "== 设备 =="
adb $AIF devices
adb $AIF shell id
adb $AIF shell getprop ro.product.cpu.abi
adb $AIF shell getprop ro.build.version.release

echo "== 应用 =="
adb $AIF shell pm path <GOOGLE_ONE_PKG>
adb $AIF shell pidof <PLAY_PKG>

echo "== 注入 =="
adb $AIF shell ls -l /data/local/tmp/frida-server-* 2>/dev/null || echo "frida-server 未推送"
adb $AIF forward --list

echo "== 出网 =="
adb $AIF shell settings get global http_proxy
echo "（用设备浏览器打开任意 Google 页面确认可达）"

echo "== 订阅现状 =="
adb $AIF shell "cp /data/data/<PLAY_PKG>/databases/library.db /data/local/tmp/l.db; chmod 666 /data/local/tmp/l.db"
adb $AIF pull /data/local/tmp/l.db ./l.db >/dev/null 2>&1 && \
  sqlite3 ./l.db "select account,doc_id,inapp_purchase_data from ownership where doc_id like '%g1.%'" || \
  echo "拉取失败：确认 adb root"
