# Surge Profile

规则集按 `[Rule]` 从上到下顺序匹配，精细专用规则在前、通用直连与海外全集在后。`17.0.0.0/8` 与 `telegram-ip.conf` 保持 `no-resolve`；`lan-ip.conf` 与 `china-ip.conf` 允许在所有域名规则（含 ~2.16 万条 `global.conf`）均未命中时解析长尾域名，自动将大陆服务器 IP 的小众 `.com` 域名兜底直连。

## 推荐模块（自托管，零第三方运行时依赖）

```ini
https://alexkris-rules.pages.dev/surge/module/local-dns-mapping.sgmodule
https://alexkris-rules.pages.dev/surge/module/realip.sgmodule
```

- `local-dns-mapping.sgmodule`：基于 `DOMAIN-SET` 将阿里、腾讯/B站/小米、字节、百度、360 纯国内域名定向到各自权威 DoH/DNS，局域网与路由器后台定向到 `server:system`。
- `realip.sgmodule`：为 STUN、主机联机、PC/手游（米哈游/库洛/暴雪/Steam/EA）、VoWiFi（`3gppnetwork.org`）及 QQ/微信本地快捷登录豁免 Fake-IP。

## `[Rule]` 推荐顺序

```ini
# Mac 桌面端置顶进程直连（iOS / tvOS 移动端无需此行）
RULE-SET,https://alexkris-rules.pages.dev/surge/non-ip/direct-process.conf,DIRECT
RULE-SET,https://alexkris-rules.pages.dev/surge/non-ip/direct-extra.conf,DIRECT,extended-matching
DOMAIN-SET,https://alexkris-rules.pages.dev/surge/domainset/speedtest.conf,Speedtest,extended-matching
DOMAIN-SET,https://alexkris-rules.pages.dev/surge/domainset/ai.conf,AIGC,extended-matching
RULE-SET,https://alexkris-rules.pages.dev/surge/non-ip/crypto.conf,Crypto,extended-matching
RULE-SET,https://alexkris-rules.pages.dev/surge/non-ip/paypal.conf,PayPal,extended-matching
RULE-SET,https://alexkris-rules.pages.dev/surge/non-ip/stream-jp.conf,JP,extended-matching
RULE-SET,https://alexkris-rules.pages.dev/surge/non-ip/nsfw.conf,HK,extended-matching
RULE-SET,https://alexkris-rules.pages.dev/surge/non-ip/stream.conf,GlobalMedia,extended-matching
RULE-SET,https://alexkris-rules.pages.dev/surge/non-ip/telegram.conf,Telegram,extended-matching
RULE-SET,https://alexkris-rules.pages.dev/surge/non-ip/apple-proxy.conf,Proxy,extended-matching
RULE-SET,https://alexkris-rules.pages.dev/surge/non-ip/apple.conf,DIRECT,extended-matching
RULE-SET,https://alexkris-rules.pages.dev/surge/non-ip/microsoft-cdn.conf,MSCDN,extended-matching
DOMAIN-SET,https://alexkris-rules.pages.dev/surge/domainset/game-download.conf,GameDownload,extended-matching
RULE-SET,https://alexkris-rules.pages.dev/surge/non-ip/download.conf,Download,extended-matching
RULE-SET,https://alexkris-rules.pages.dev/surge/non-ip/cdn.conf,CDN,extended-matching
RULE-SET,https://alexkris-rules.pages.dev/surge/non-ip/google.conf,Google,extended-matching
RULE-SET,https://alexkris-rules.pages.dev/surge/non-ip/direct.conf,DIRECT,extended-matching
DOMAIN-SET,https://alexkris-rules.pages.dev/surge/domainset/cn-domain.conf,DIRECT,extended-matching
DOMAIN-SET,https://alexkris-rules.pages.dev/surge/domainset/global.conf,Proxy,extended-matching
IP-CIDR,17.0.0.0/8,DIRECT,no-resolve
RULE-SET,https://alexkris-rules.pages.dev/surge/ip/telegram-ip.conf,Telegram,no-resolve
RULE-SET,https://alexkris-rules.pages.dev/surge/ip/lan-ip.conf,DIRECT
RULE-SET,https://alexkris-rules.pages.dev/surge/ip/china-ip.conf,DIRECT
FINAL,Final
```

## 顺序与兼容说明

- `stream-jp` 排在 `nsfw` 之前：正版日本服务（DMM / FANZA / DLsite / Abema / Niconico / TVer / Radiko）优先走 `JP`，其余成人流媒体与对应视频 CDN 走 `nsfw -> HK`。
- `apple-proxy` 排在 `apple` 之前，`stream` 排在 `apple-proxy` 与 `google` 之前。
- `surge/non-ip/download.conf` 与 `surge/non-ip/cdn.conf` 已分别合并各自的 domainset 与 non-ip 规则（同时继续发布 `surge/domainset/{download,cdn}.conf` 兼容旧订阅）。
- `IP-CIDR,17.0.0.0/8,DIRECT,no-resolve` 置于 IP 规则首位，避免 iOS iCloud 无 SNI 的 QUIC 连接迁移路径落入代理策略触发 `QUIC-BLOCK` 导致设置页头像或家人共享加载失败。
