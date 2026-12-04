# 控制台工具（Windows）

三阶段注入的 Windows 版控制台：连 MuMu → 起 frida-server → 推 Billing 模块 → 拉起收银台 → 你手动点 → 回查 `library.db`。

判成败只用本地证据：`library.db` 的 `ownership` 表 + Google One 首页的「当前方案」。Play 订阅页显示有 Ultra 不算数。

> 注入层（`multiline_ultra.py` 的 Frida 脚本、`plan_a_device.py` 的设备层）沿用原始包；菜单、单步注入、状态同步、稳定验证、卡信息填充这几层是后加的。

## 前提

| 项 | 要求 |
|---|---|
| 系统 | Windows 10/11 |
| Python | 3.9+ |
| 设备 | MuMu Player 12（Android 12 / x86_64），已开 ROOT，ADB 已开 |
| 主机 | `frida>=16,<17`（**必须 16.x**），与设备端 `frida-server` 版本完全一致 |
| 设备 | 已装 Google Play（`com.android.vending`）与 Google One（`com.google.android.apps.subscriptions.red`） |
| 模块 | `modules/module_910.apk`（PBL 9.1.0 的 classes.dex 打包），不随仓库分发，见下 |

## 安装

```cmd
cd tool
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

`modules/module_910.apk` 是第三方二进制，仓库里不带。准备方式二选一：

1. 从带 PBL 9.1.0 的应用里抽出 `com/android/billingclient/**` 的 dex，只留这些类，压成 zip 后改名 `.apk`
2. 从自己的设备上 `adb pull` 对应模块再重打包

路径固定为 `tool/modules/module_910.apk`（`mm.push_billing_module()` 用的是相对路径）。

## 用法

```cmd
start.cmd            :: 最简入口，双击即用
一键开号.bat          :: 带 [1/5]…[5/5] 步骤标记，卡住时能看出停在哪
诊断.bat              :: 出问题双击，生成 logs\diag.txt（发给别人前先自己看一眼）
```

菜单：

```
1. 连接 MuMu 并自检
2. 第一步：30GB + Add-On
3. 第二步：换成 AI Ultra
4. 第三步：移除 30GB（只留 Ultra）
5. 全自动：一步→二步，然后等你输入「开始」再跑第三步
6. 只读查询（商品目录 + 选择结果 + 资格闸门）
7. 账号与支付信息（本地保存 + 表单自动填充）
8. 打开 Play
9. 查当前订阅（不注入，1 秒读完）
0. 退出
```

单步命令（不进菜单）：

```cmd
.venv\Scripts\python.exe inject.py strip-base <别名>
.venv\Scripts\python.exe sync_state.py <别名>
.venv\Scripts\python.exe verify.py
.venv\Scripts\python.exe retry.py strip-base <别名> 6
```

| 脚本 | 作用 |
|---|---|
| `inject.py <stage> <别名>` | 只注入并拉起收银台，不轮询，弹完就退出 |
| `retry.py <stage> <别名> [轮数]` | 每轮开新进程拉起收银台，15 秒没结果就压掉重来 |
| `pump.py` | 同一个进程内反复拉，供 `retry` 调用 |
| `sync_state.py <别名>` | 读 `library.db`，把状态文件改成真实阶段 |
| `verify.py` | force-stop Play → 等 10 秒 → 连读 3 次，一致才判定 |
| `probe_offers.py` | 只读商品目录 |

## 环境变量

| 变量 | 作用 | 默认 |
|---|---|---|
| `ADB_PATH` | adb 可执行文件路径 | 依次尝试 MuMu 自带 adb → PATH |
| `SERIAL` | 设备序列号 | 优先 `127.0.0.1:<端口>` |

## 三个必须记住的顺序

1. 第二步确认成功后，**先去 Play 关掉「自动续费」（= 取消订阅）**，等 60 秒，再拉起收银台跑第三步；顺序反了会 `responseCode 6`、收银台秒退。变更落地后想长期用，再回订阅页把续费打开
2. 第三步在收银台**底部**点「更换方案 / 确认」，点右上角 X 或返回键只是关窗
3. 判定用 `verify.py`：force-stop → 等 10 秒 → 连读 3 次一致，别拿单次读到的空表下结论

全部坑和现象对照见 [../docs/PITFALLS.md](../docs/PITFALLS.md)。

## 本地文件（都不提交）

| 文件 | 内容 |
|---|---|
| `multiline-ultra-report/<别名>.json` | 阶段状态 + `purchaseToken`，结构见 `state.example.json` |
| `profile.json` | 菜单 7 录入的卡号 / 地址，只在本地 |
| `logs/run-*.log` | 每次运行的完整输出 |
| `.venv/`、`.runtime/` | 解释器与 frida-server 缓存 |

`.gitignore` 已经把上面这些排除。**`profile.json` 和状态文件里都是凭据，别外发。**

## 已知副作用

`plan_a_device.ensure_network()` 会 `am force-stop` 两个 Clash 包名 —— 这是原工具的写法，为了让 Play 的口径一致。环境不需要就注释掉那两行；NAT 模式下它会**保留**设备全局代理（`10.0.2.2` 之类的网关），改成清空会立刻断网。

## 免责

与仓库根 README 相同：仅用于自己的账号与合规支付方式，全部行为都是某一时刻的实测，平台策略随时可能变。
