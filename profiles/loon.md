# Loon Profile

在 `[Remote Rule]` 中按以下顺序引用生成的 `.list` 文件（所有 IP 规则每行已附带 `no-resolve`）：

```ini
[Remote Rule]
https://alexkris-rules.pages.dev/loon/non-ip/direct-extra.list,policy=DIRECT,enabled=true
https://alexkris-rules.pages.dev/loon/domainset/speedtest.list,policy=Speedtest,enabled=true
https://alexkris-rules.pages.dev/loon/non-ip/ai.list,policy=AIGC,enabled=true
https://alexkris-rules.pages.dev/loon/non-ip/crypto.list,policy=Crypto,enabled=true
https://alexkris-rules.pages.dev/loon/non-ip/paypal.list,policy=PayPal,enabled=true
https://alexkris-rules.pages.dev/loon/non-ip/stream-jp.list,policy=JP,enabled=true
https://alexkris-rules.pages.dev/loon/non-ip/nsfw.list,policy=HK,enabled=true
https://alexkris-rules.pages.dev/loon/non-ip/stream.list,policy=GlobalMedia,enabled=true
https://alexkris-rules.pages.dev/loon/non-ip/telegram.list,policy=Telegram,enabled=true
https://alexkris-rules.pages.dev/loon/non-ip/apple-proxy.list,policy=Proxy,enabled=true
https://alexkris-rules.pages.dev/loon/non-ip/apple.list,policy=DIRECT,enabled=true
https://alexkris-rules.pages.dev/loon/non-ip/microsoft-cdn.list,policy=MSCDN,enabled=true
https://alexkris-rules.pages.dev/loon/domainset/game-download.list,policy=GameDownload,enabled=true
https://alexkris-rules.pages.dev/loon/non-ip/download.list,policy=Download,enabled=true
https://alexkris-rules.pages.dev/loon/non-ip/cdn.list,policy=CDN,enabled=true
https://alexkris-rules.pages.dev/loon/non-ip/google.list,policy=Google,enabled=true
https://alexkris-rules.pages.dev/loon/non-ip/direct.list,policy=DIRECT,enabled=true
https://alexkris-rules.pages.dev/loon/non-ip/cn-domain.list,policy=DIRECT,enabled=true
https://alexkris-rules.pages.dev/loon/non-ip/global.list,policy=Proxy,enabled=true
https://alexkris-rules.pages.dev/loon/ip/telegram-ip.list,policy=Telegram,enabled=true
https://alexkris-rules.pages.dev/loon/ip/lan-ip.list,policy=DIRECT,enabled=true
https://alexkris-rules.pages.dev/loon/ip/china-ip.list,policy=DIRECT,enabled=true
```

本地 `[Rule]` 仅需保留 `IP-CIDR,17.0.0.0/8,DIRECT,no-resolve`（及 macOS 下的进程规则）与 `FINAL`。Loon 产物已自动省略官方语法未列出的 `DOMAIN-WILDCARD` 与 `PROCESS-NAME`。
