# Anywhere Profile (Anywhere 2.5+)

> **规则集说明**：默认 `cn-domain.arrs` 为高纯度日常精简国内集（约 6,700 条非 `.cn` 企业/应用根域名 + `.cn` 全覆盖，体积轻快）；另提供全量严洗版 `cn-domain-full.arrs`（约 10.7 万条，要求 Anywhere 2.5+），可按需二选一。

## 1. 推荐导入顺序（Routing 列表从上到下）

Anywhere 在同一优先级（`User` 层）内按 **「最深域名后缀 > 最长关键字 > 最长 CIDR 前缀 > 列表先后顺序」** 匹配。两个规则集出现完全相同的条目时，排在列表上方的规则集胜出，因此请严格保持以下从上到下的导入与排列顺序：

### 标准精简方案（与 Surge / Mihomo / sing-box 三端完全对齐，推荐日常使用）

```text
https://alexkris-rules.pages.dev/anywhere/direct-extra.arrs
https://alexkris-rules.pages.dev/anywhere/lan.arrs
https://alexkris-rules.pages.dev/anywhere/china-ip.arrs
https://alexkris-rules.pages.dev/anywhere/ai.arrs
https://alexkris-rules.pages.dev/anywhere/crypto.arrs
https://alexkris-rules.pages.dev/anywhere/paypal.arrs
https://alexkris-rules.pages.dev/anywhere/stream-jp.arrs
https://alexkris-rules.pages.dev/anywhere/nsfw.arrs
https://alexkris-rules.pages.dev/anywhere/stream.arrs
https://alexkris-rules.pages.dev/anywhere/telegram.arrs
https://alexkris-rules.pages.dev/anywhere/apple-proxy.arrs
https://alexkris-rules.pages.dev/anywhere/apple.arrs
https://alexkris-rules.pages.dev/anywhere/game-download.arrs
https://alexkris-rules.pages.dev/anywhere/download.arrs
https://alexkris-rules.pages.dev/anywhere/cdn.arrs
https://alexkris-rules.pages.dev/anywhere/google.arrs
https://alexkris-rules.pages.dev/anywhere/cn-domain.arrs
https://alexkris-rules.pages.dev/anywhere/global.arrs
```

*(可选细分地区流媒体：若需要在 Anywhere 内单独拆分港/台/美/韩/欧流媒体，将 `stream-{hk,tw,us,kr,eu}.arrs` 放在 `stream.arrs` 上方即可。)*

---

## 2. 各规则集策略与节点选用指南

| 顺序 | 规则集 | 推荐动作 / 策略链 | 节点地区与线路选用建议 |
| :--- | :--- | :--- | :--- |
| 1 | `Direct Extra` | `DIRECT`（首次导入自动预设） | 直连（个人抓包临时补充直连槽位，默认留空仅含 `.invalid` 占位符） |
| 2 | `LAN` | `DIRECT`（首次导入自动预设） | 直连（合并局域网域名、VoWiFi `3gppnetwork.org`、系统连通性探测与 RFC 私网 IP 段） |
| 3 | `China IP` | `DIRECT`（首次导入自动预设） | 直连（中国大陆运营商纯 IPv4 网段，配合关闭 `Prevent DNS Leak` 自动兜底未收录长尾国内 `.com` 域名） |
| 4 | `AI` | `AIGC` 节点 / 链 | **家宽 / 原生干净 IP**，优选 **美 (`US`) / 日 (`JP`) / 台 (`TW`) / 新 (`SG`) / 英 (`UK`)**，避开香港 (`HK`) |
| 5 | `Crypto` | `Crypto` 节点 / 链 | **台湾 (`TW`) 或 韩国 (`KR`)** 稳定节点；**严禁选香港 (`HK`)、美国 (`US`)、日本 (`JP`)、新加坡 (`SG`)**（币安/OKX/Bybit 对上述四地封锁 IP 或限制合约衍生品） |
| 6 | `PayPal` | `DIRECT`（首次导入自动预设；可改绑美/港节点） | 国区/日常账单直连即可；美区风控敏感账号可改绑固定代理节点 |
| 7 | `Stream JP` | `JP` 节点 / 链 | **日本 (`JP`)** 原生/解锁节点（覆盖 Abema、Niconico、TVer、Radiko 及日本正版 DMM / FANZA / DLsite） |
| 8 | `NSFW` | `HK` 节点 / 链 | **香港 (`HK`)** 大带宽节点（覆盖 Hanime1、MissAV、Jable、18comic、E-Hentai、Pornhub 主站及视频/漫画 CDN；避开封锁此类站点的日本/新加坡/韩国与强年龄验证的英美节点） |
| 9 | `Stream` | `GlobalMedia` 节点 / 链 | **港 (`HK`) / 台 (`TW`) / 新 (`SG`)** 解锁节点（覆盖 YouTube、Netflix、Disney+、Spotify、TikTok、Apple TV+ 等通用流媒体） |
| 10 | `Telegram` | `Telegram` 节点 / 链 | **香港 (`HK`) 或 日本 (`JP`)** 低延迟节点（已合并 Telegram 域名与官方 IP CIDR） |
| 11 | `Apple Proxy` | `PROXY`（默认主代理） | 默认代理节点（覆盖 Apple News、iCloud Private Relay `mask*.icloud.com`、Apple Developer 等非直连服务） |
| 12 | `Apple` | `DIRECT`（首次导入自动预设） | 直连（统一合并 Apple CDN / CN / Services，保留 `statici.icloud.com` 与软件更新直连） |
| 13 | `Game Download` | `DIRECT`（首次导入自动预设；可改绑大带宽节点） | 默认直连跑满本地宽带；冷门资源慢时临时切大带宽低倍率节点 |
| 14 | `Download` | `Download` / 大带宽 IDC 节点 | **港 (`HK`) / 台 (`TW`) / 日 (`JP`) / 新 (`SG`)** 大带宽、低倍率 IDC 节点（软件更新、GitHub Releases、HuggingFace 大文件等） |
| 15 | `CDN` | `CDN` / 大带宽 IDC 节点 | **港 (`HK`) / 台 (`TW`) / 日 (`JP`) / 新 (`SG`)** 大带宽、低倍率 IDC 节点（Cloudflare / CloudFront / Fastly / jsDelivr 等海外静态资源与对象存储；构建时已自动剔除上方专用集与国内 CDN 冲突项） |
| 16 | `Google` | `Google` / `PROXY` | 默认代理或固定低延迟节点 |
| 17 | `CN Domain` | `DIRECT`（首次导入自动预设） | 直连（~6,700 条高纯度日常国内根域 + `.cn`，与 `Global` 100% 双向互斥；也可替换为全量严洗版 `cn-domain-full.arrs`） |
| 18 | `Global` | `PROXY`（默认主代理） | **香港 (`HK`) 或 台湾 (`TW`)** 低延迟主力节点（~2.16 万条常见海外站点、中资出海与 GFW 被墙域名；即使关闭 `Prevent DNS Leak` 做 `China IP` 兜底，已知海外与被墙服务也提前命中本集，绝不在本机发起 DNS 解析） |

---

## 3. 关键顺序约束说明

- **`Stream JP` 与 `NSFW` 在 `Stream`、`CDN` 之上**：正版日本站（DMM/FANZA/DLsite）先归 `Stream JP`（`JP`），其余成人站及对应视频 CDN 归 `NSFW`（`HK`），不会落入日本节点或通用 `CDN` 导致封区。
- **`Apple Proxy` 必须在 `Apple` 之上**：两者均包含 `apple.news`，上方优先。
- **`Stream`、`AI` 必须在 `Google` 之上**：上游 `v2fly google` 包含 YouTube 与部分 Google AI 域名，排在上方才能由流媒体和 AI 策略接管。
- **`CN Domain` 与 `Global` 排在末尾**：构建脚本已保证两者 100% 互斥，且 `CDN` 已自动剔除所有高优先级专用集与国内直连域名，在 Anywhere「最深后缀优先」机制下不会抢夺专用策略流量。

---

## 4. MITM 规则集（独立导入）

在 Anywhere 的 MITM 页面单独导入：

```text
https://alexkris-rules.pages.dev/anywhere/mitm/google-cn-redirect.amrs
https://alexkris-rules.pages.dev/anywhere/mitm/youtube-enhance-anywhere.amrs
```

- `google-cn-redirect.amrs`：原生 302 重定向（`google.cn` / `g.cn` → `google.com`），无需 JS。
- `youtube-enhance-anywhere.amrs`：本地去 YouTube 贴片/信息流赞助商卡片广告，启用时请将 Anywhere 的 QUIC 策略设为 `automatic` 或 `blocked`。

---

## 5. Anywhere App 全局设置建议

- **内置服务（Built-in Services）全部保持 `Default`**：一旦给内置服务（如 YouTube、ChatGPT、Google、Netflix）指定了非 `Default` 策略，它会进入高于自定义规则集的 `Built-in` 层，强行覆盖你的自定义规则集。保持 `Default` 即可让自定义规则集完全掌管分流。
- **关闭 `Prevent DNS Leak`（启用 `China IP` 长尾直连兜底）**：上方 ~2.16 万条 `Global` 与各专用代理集已提前接管所有常见海外与 GFW 被墙域名（不会在本地解析）；关闭 `Prevent DNS Leak` 后，仅对未命中任何域名规则的生僻长尾域名（如线下餐饮小程序、小众票务 `.com`）触发解析并匹配 `China IP -> DIRECT`，解析为非大陆 IP 则继续走默认代理出口。若使用 `cn-domain-full.arrs` 且追求极致零本地解析，也可开启 `Prevent DNS Leak`。
- **关闭 `Country Bypass`**：`CN Domain` + `China IP` 已完整覆盖国内直连，无需叠加不可审计的内置国家绕行表。
- **`Synthetic Addressing`（Fake-IP）排除列表保持留空**：仅当遇到极个别校验真实 IP 的联机游戏/VoWiFi 应用异常时按需添加后缀。
