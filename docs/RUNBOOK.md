# Google One 多商品订阅链路 · 操作手册

> 从头到尾照着走：环境搭建 → 账号资格判定 → 三阶段下单 → 权益验证 → 故障处理。每步都有判据，不通过就停。
>
> **占位符**：`<SERIAL>` 设备序列号　`<ALIAS>` 账号别名（自定，字母数字）　`<PATH>` 工作目录　`<PROXY>` 可用代理　`<HOST>` 代理主机

---

## 0. 目标与判定标准

**目标**：让目标 Google 账号的 Google One 会员等级变成 **Google AI Ultra**。

**唯一成功判据**（三处全对，缺一不可）：

| # | 位置 | 期望值 |
|---|---|---|
| 1 | Google One 应用首页「当前方案」 | `Google AI Ultra`，按钮为「管理」 |
| 2 | Google One「福利」页 | 列出 Ultra 权益（存储额度、Gemini 倍数等） |
| 3 | Play 订阅页 | 套装只剩 1 项，下次付款 = 该项单价 |

> Play 订阅页显示有 Ultra **不等于**权益已开通。**必须以判据 1 为准。**

---

## 1. 术语表

| 术语 | 含义 |
|---|---|
| SKU | 商品 ID。本文用 `SKU_BASE`（基础项）、`SKU_ADDON`（附加项）、`SKU_AI`（AI 计划项） |
| 基础项 / base item | 订阅第一项，决定 Google One 会员等级 |
| item 级替换 | `SubscriptionProductReplacementParams`，只对**多商品订阅**有效 |
| WITHOUT_PRORATION | 换购立即生效但不当场结算，账单挂到下一周期 |
| purchaseToken | 订阅级凭据，方案变更多次后可能更新 |
| store country | Play 商店国家，决定**商品目录与计价** |
| alias | 本地状态文件名，一账号一别名，禁止混用 |

---

## 2. 环境矩阵

| 层 | 要求 | 自检方式 | 失败表现 |
|---|---|---|---|
| 设备 | Android 10+，x86_64 或 arm64，已 ROOT | `adb shell id` 返回 `uid=0` | `ensure_root` 失败 |
| 设备 | Play 商店可正常打开 | 商店首页能加载 | 一直「请重试」 |
| 设备 | 已安装 Google One 应用 | `adb shell pm path <GOOGLE_ONE_PKG>` 有输出 | 进程拉起失败 |
| 设备 | 能访问 Google | 设备内浏览器打开任意 Google 页面 | 收银台拉不起 |
| PC | adb 在 PATH | `adb version` | — |
| PC | Python 3.9+ | `python -V` | — |
| PC | frida **16.x**（隔离 venv） | `python -c "import frida;print(frida.__version__)"` | 等待 `ready` 超时 |
| 设备 | frida-server 与主机**完全同版本** | `adb shell ls /data/local/tmp/frida-server-*` | 同上 |

### 2.1 一键自检脚本（直接复制执行）

```bash
adb devices
adb shell id
adb shell getprop ro.product.cpu.abi
adb shell pm path <GOOGLE_ONE_PKG>
adb shell pidof <PLAY_PKG>
python -V && python -c "import frida;print(frida.__version__)"
```

---

## 3. 环境搭建（按序执行）

```bash
# 1) 隔离 venv + 锁定 frida 16.x（不要动系统那份）
python -m venv .venv
.venv/bin/python -m pip install "frida>=16,<17"

# 2) 下载对应 ABI 的 frida-server，解压后推到固定路径
#    URL: https://github.com/frida/frida/releases/download/<VER>/frida-server-<VER>-android-<ARCH>.xz
adb push frida-server-<VER> /data/local/tmp/frida-server-<VER>
adb shell chmod 755 /data/local/tmp/frida-server-<VER>

# 3) 关键：先手动 root 并确认，避免脚本运行中 adbd 重启
adb root && sleep 5 && adb connect <SERIAL>
adb shell id     # 必须是 uid=0(root)

# 4) 起 frida-server 并验证
adb shell "/data/local/tmp/frida-server-<VER> -l 0.0.0.0:27042 &"
adb forward tcp:27042 tcp:27042
.venv/bin/python -c "import frida;d=frida.get_device_manager().add_remote_device('127.0.0.1:27042');print(len(d.enumerate_processes()))"
```

**通过标准**：能枚举到几十个进程。少于 20 个通常是没 root。

### 3.1 出网配置（二选一）

**A. 模拟器 NAT 模式**（推荐，借用宿主机网络栈）
```bash
adb shell settings put global http_proxy <GATEWAY>:<PROXY_PORT>
# NAT 下 <GATEWAY> 一般是宿主机回环（如 10.0.2.2）
```

**B. 桥接模式**：设备直连局域网，需要局域网内有可用代理；改 Wi-Fi 的静态代理时注意 Android 12 的 `cmd wifi` 无 proxy 子命令。

> ⚠️ **脚本里若存在「清空设备代理」的逻辑（`settings put global http_proxy :0`），在 NAT 模式下会立刻断网。必须保留代理。**

**验证**：设备内浏览器打开任意 Google 域名能出页面。

---

## 4. 账号资格闸门（不过就别下单）

依次执行三条，**任何一条不过，立即停止，不要试**。

### G1：目录里必须有 `SKU_BASE`

在 Google One 进程内调用 `queryProductDetailsAsync([SKU_BASE, SKU_ADDON, SKU_AI])`，或跑工具的只读查询：

```bash
.venv/bin/python tool.py --stage inspect --state <PATH>/_inspect.json
```

| 结果 | 判定 |
|---|---|
| 出现 `SKU_BASE`（美区价目） | ✅ 通过 |
| 只有 `SKU_ADDON`/`SKU_AI`，无 `SKU_BASE` | ❌ 计费国家不对，停止 |

### G2：账号必须**无活跃订阅**

```bash
adb shell "cp /data/data/<PLAY_PKG>/databases/library.db /data/local/tmp/l.db; chmod 666 /data/local/tmp/l.db"
adb pull /data/local/tmp/l.db
sqlite3 l.db "select account,doc_id,inapp_purchase_data from ownership where doc_id like '%g1.%'"
```
- 无输出 = ✅ 干净
- 有输出 = ❌ 先退订并等到期

### G3：付款方式国家 = 目标国家

- 判据：Play 里有该国发行的卡；没有卡时目录会回落到设备侧商店国家
- 反查 Play 记录的国家缓存：`grep -rho 'country<EMAIL>">[A-Z][A-Z]' /data/data/<PLAY_PKG>/shared_prefs/`
- ⚠️ 该缓存是**加号时刻**写下的，换号后要等它收敛再判定

---

## 5. 注入层实现要点（自建时按此复刻）

| 步骤 | 做法 |
|---|---|
| 选宿主进程 | 用目标应用的进程（它的 context 决定计费身份） |
| 加载新版 Billing 库 | `DexClassLoader(apk/dex, ctx.getCodeCacheDir(), null, ctx.getClassLoader())`，parent 用目标应用 classloader 以解析其依赖 |
| 建客户端 | `BillingClient.newBuilder(ctx).setListener(...)`，ctx 必须是**目标应用的 Application** |
| 发起交易 | 在**主线程**用 `Handler(Looper.getMainLooper()).post()` 调 `launchBillingFlow`，Activity 从 `ActivityThread.mActivities` 反射取 |
| 查询商品 | `queryProductDetailsAsync`，遍历 `getSubscriptionOfferDetails()` → `getOfferToken()` |
| 择 offer | 只要**单 phase、周期 P1M、价格 > 0** 的那个 |

### 5.1 三阶段的消息结构（与语言无关，照着填）

```jsonc
// 阶段一 initial：新建多商品订阅
{ "items": [
    {"product":"SKU_BASE",  "offerToken":"<T1>", "keep":false},
    {"product":"SKU_ADDON", "offerToken":"<T2>", "keep":false}
  ],
  "expectedProducts":["SKU_BASE","SKU_ADDON"], "oldToken":"" }

// 阶段二 add-ultra：保留基础项，替换附加项
{ "items": [
    {"product":"SKU_BASE", "keep":true},
    {"product":"SKU_AI",   "offerToken":"<T3>", "keep":false,
     "replaceFrom":"SKU_ADDON", "replacementMode":3 }
  ],
  "expectedProducts":["SKU_BASE","SKU_AI"], "oldToken":"<TOKEN_1>" }

// 阶段三 strip-base：只保留 AI 项
{ "items": [ {"product":"SKU_AI", "offerToken":"<T3>", "keep":false} ],
  "expectedProducts":["SKU_AI"], "oldToken":"<TOKEN_2>",
  "replacementMode":3 }
```

- `replacementMode`: `1`=按比例扣费 `2`=按时间折算 `3`=不折算 `4`=全价 `5`=延后 `6`=保留现有
- `keep:true` 的项**不使用** `offerToken`，但状态文件里最好仍保留一份
- `SubscriptionUpdateParams` 的 replaceMode 与 `ProductDetailsParams` 的 per-item 替换参数**互斥**，不能同时设

---

## 6. 执行流程（确定性序列）

```
G1/G2/G3 全过
   ↓
① initial    → 拉起收银台 → 人工确认付款 → 回查 token_1
   ↓ 校验：products == [SKU_BASE, SKU_ADDON]
② add-ultra  → 拉起换购 → 人工确认 → 回查 token_2
   ↓ 校验：products == [SKU_BASE, SKU_AI]
③ strip-base → 拉起方案变更 → 可能被延后 → **重试直到 products == [SKU_AI]**
   ↓
三处验证（首页方案 / 福利页 / 订阅页）
```

### 6.1 人工确认不可省
`launchBillingFlow` 只负责弹出收银台，**最后一步必须由人点**。自动化只能做「拉起 + 回查」。

### 6.2 回查是唯一真相
```bash
sqlite3 l.db "select account,doc_id,inapp_purchase_data from ownership where doc_id like '%g1.%'"
# inapp_purchase_data 是 JSON：productIds / purchaseState / autoRenewing / orderId / purchaseToken
```
- 多商品订阅：`productIds` 是数组
- 单商品订阅：`productIds` 为 `null`，从 `doc_id`（`subs:<PKG>:<SKU>`）反推
- **不要用 `queryPurchasesAsync` 做判据**：注入环境下会超时或返回空

---

## 7. 故障对照表（现象 → 根因 → 动作）

| 现象 | 根因 | 动作 |
|---|---|---|
| `等待 Frida 事件超时：ready` | frida 版本不一致 / Play 进程未启动 | 对齐版本；手动打开一次商店再跑 |
| `device offline` | 脚本运行中触发了 `adb root` | 跑前手动 root 并确认 `uid=0` |
| Play 一直「请重试」 | 代理失效 / 被脚本清空 | 恢复代理，或切 NAT |
| 目录无 `SKU_BASE` | 计费国家不对 / 无付款方式 | 换号或绑对应国家的卡 |
| 换号后第一次查询是美区价目，几分钟后变了 | `country` 缓存未收敛 | 等缓存稳定重新查询 |
| 收银台 `code=0` 但商品没变 | Play 静默丢弃请求 | 看 `logcat` 的 `responseCode`，不要以 `code=0` 判成功 |
| `responseCode 5` | 参数组合非法（单商品订阅用 item 级替换） | 回到多商品订阅形态 |
| `responseCode 6` | 订阅状态不允许（常见：`autoRenewing=false`） | 先恢复续订，否则只能等其到期 |
| 第三步成功但方案仍是 Lite | 基础项还在 | **继续重试移除**，基础项不走权益不生效 |
| 下一步提示状态不匹配 | 别名混用 / 上一步没落地 | 用同一别名，或按实测 token 重建状态文件 |
| 状态文件里的 token 与设备不一致 | 方案变更后会换新 token | 每次都以 `library.db` 实测为准 |

### 7.1 responseCode 速查

| code | 含义 | 典型场景 |
|---|---|---|
| 0 | OK | 正常 |
| 4 | ITEM_UNAVAILABLE | 商品/地区不支持 |
| 5 | DEVELOPER_ERROR | 参数非法 |
| 6 | ERROR | 订阅状态拒绝该操作 |

---

## 8. 状态文件格式（一账号一文件）

```json
{
  "version": 1,
  "latest_token": "<TOKEN>",
  "products": ["SKU_AI"],
  "offer_tokens": { "SKU_BASE": "<T1>", "SKU_AI": "<T3>" },
  "last_stage": "strip-base",
  "history": [
    {"stage":"initial","purchaseToken":"<TOKEN_1>","products":["SKU_BASE","SKU_ADDON"]},
    {"stage":"add-ultra","purchaseToken":"<TOKEN_2>","products":["SKU_BASE","SKU_AI"]},
    {"stage":"strip-base","purchaseToken":"<TOKEN_2>","products":["SKU_AI"]}
  ]
}
```
- `last_stage` 与 `products` 必须同时与实测一致，否则下一阶段会被校验拦住
- 恢复中断流程时，**从 `library.db` 实测值重建**，不要手工拼接其他账号的 token

---

## 9. 自动化驱动模式（替代交互式确认）

原工具用 `input("y")` 等人确认。自动化时改两处即可：

1. **把确认函数换成恒真**，然后在后台轮询回查
2. **轮询判定要严格**：`products == expected` 才算完成

⚠️ 常见的假成功：某些实现会把「商品集合没变」也当成功（deferred 分支），导致第三步永远没真正执行。**做权益开通时要用严格判定。**

---

## 10. 资金与止损

| 事项 | 说明 |
|---|---|
| 扣款 | 每一步都可能真扣款，没有模拟 |
| `WITHOUT_PRORATION` | 换购当场不扣，账单挂下周期 → 相当于白用一个周期，**不是永久免费** |
| 移除账号 | **≠ 退订**，订阅跟账号走，服务器照扣 |
| 退订 | Play → 付款和订阅 → 订阅 → 取消；或网页版订阅管理 |
| 退款标记 | Play「预算与开支」页会标「已退款」 |

---

## 11. 执行清单（打勾用）

```
[ ] 1. adb devices / adb root / id == uid=0
[ ] 2. venv 内 frida 16.x；设备 frida-server 同版本
[ ] 3. /data/local/tmp/frida-server-<VER> 存在且 755
[ ] 4. forward 27042，能枚举进程
[ ] 5. 设备出网正常（浏览器能开 Google）
[ ] 6. 目标账号已登录 Play + Google One
[ ] 7. G1：目录含 SKU_BASE
[ ] 8. G2：library.db 无 g1.* 记录
[ ] 9. G3：付款方式国家正确
[ ] 10. 阶段一：付款 → 回查 [SKU_BASE, SKU_ADDON]
[ ] 11. 阶段二：换购 → 回查 [SKU_BASE, SKU_AI]
[ ] 12. 阶段三：移除基础项 → 重试至回查 [SKU_AI]
[ ] 13. 首页方案 == Google AI Ultra
[ ] 14. 福利页权益已列出
[ ] 15. 订阅页套装只剩 1 项，记录下次付款金额与日期
```

---

## 12. 免责与边界

- 本文只记录**某一时刻的实测行为**，平台策略随时可能变化，结论可能失效
- 仅适用于**自己的账号**与**合规支付方式**
- 高频换购可能触发风控复核，极端情况下权益被撤销并退款
