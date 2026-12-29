# Rules

Personal routing rule overlays, Fake-IP exemption lists, and Surge DNS modules for multiple proxy clients (Anywhere, Surge, Loon, Mihomo, sing-box).

All generated artifacts come from the single normalized configuration in `config/rules.json`, built directly from first-party upstream sources (`v2fly/domain-list-community`, `felixonmars/dnsmasq-china-list`, `gfwlist/gfwlist`, `gaoyifan/china-operator-ip`, `core.telegram.org`, and `SukkaLab/ruleset.skk.moe`) without middleman bundle repositories.

## Distribution

Cloudflare Pages endpoint (atomic deployments):

```text
https://alexkris-rules.pages.dev/
```

Detailed per-client profile guides:

- Anywhere (2.5+): [profiles/anywhere.md](profiles/anywhere.md)
- Surge: [profiles/surge.md](profiles/surge.md)
- Loon: [profiles/loon.md](profiles/loon.md)

## Unified Routing Order & Policy Architecture

| Order | Rule Set | Target Policy | Purpose |
| :--- | :--- | :--- | :--- |
| 0 *(Desktop)* | `direct-process` | `DIRECT` | Desktop-only BT/HTTP downloaders, remote desktop, mesh VPN, and proxy core processes |
| 1 | `direct-extra` | `DIRECT` | User temporary direct scratchpad overlay (empty by default, `.invalid` sentinel) |
| 2 | `speedtest` | `Speedtest` | Speedtest websites and global test servers |
| 3 | `ai` | `AIGC` | OpenAI / Claude / Gemini / Antigravity (clean residential US/JP/TW/SG/UK nodes) |
| 4 | `crypto` | `Crypto` | Cryptocurrency exchanges & Web3 (`TW` / `KR` nodes; avoids US/HK/JP/SG IP restrictions) |
| 5 | `paypal` | `PayPal` | PayPal services (default `DIRECT`, switchable to proxy) |
| 6 | `stream-jp` | `JP` | Japan-locked media & digital stores (DMM / FANZA / DLsite / Abema / Niconico / TVer / Radiko) |
| 7 | `nsfw` | `HK` | Adult streaming & manga sites + their video/image CDNs (avoids JP/SG/KR blocks) |
| 8 | `stream` | `GlobalMedia` | Global streaming (YouTube, Netflix, Disney+, Spotify, TikTok, Apple TV+) |
| 9 | `telegram` | `Telegram` | Telegram domains (Anywhere `telegram.arrs` also embeds official Telegram CIDRs) |
| 10 | `apple-proxy` | `Proxy` | Apple News, iCloud Private Relay (`mask*.icloud.com`), Apple Developer |
| 11 | `apple` | `DIRECT` | Unified Apple CDN + CN + Services (`statici.icloud.com`, software updates, `time.apple.com`) |
| 12 | `microsoft-cdn` | `MSCDN` | Microsoft domestic-reachable CDNs (default `DIRECT`, switchable to proxy) |
| 13 | `game-download` | `GameDownload` | Steam / Epic / Blizzard bulk game CDNs |
| 14 | `download` | `Download` | Software updates, registries, HuggingFace bulk hosts (merged domain + wildcard set) |
| 15 | `cdn` | `CDN` | Static assets & object storage CDNs for high-bandwidth, low-multiplier IDC nodes |
| 16 | `google` | `Google` | Google services |
| 17 | `direct` | `DIRECT` | LAN hostnames, VoWiFi `3gppnetwork.org`, OS connectivity checks, PT trackers, academic portals |
| 18 | `cn-domain` | `DIRECT` | ~6.7k curated mainland China root domains + `.cn` (~92 KB Surge `DOMAIN-SET`, tvOS-safe; ~107k strictly cleaned `cn-domain-full` also published) |
| 19 | `global` | `Proxy` | ~21.6k overseas services, Chinese overseas businesses (`*-!cn` / `@!cn`), and GFW-blocked domains (100% disjoint from `cn-domain` & `cn-domain-full`) |
| 20 | `telegram-ip` / `lan-ip` / `china-ip` | `Telegram` / `DIRECT` | `telegram-ip` (`no-resolve`), plus `lan-ip` / `china-ip` fallback resolution for unlisted long-tail mainland domains |

## Support Artifacts (Process, Fake-IP & DNS)

- **Unified Desktop Process Direct Set (`direct-process`)**:
  - Surge Mac: `https://alexkris-rules.pages.dev/surge/non-ip/direct-process.conf`
  - Mihomo Desktop: `https://alexkris-rules.pages.dev/mihomo/classical/direct-process.list`
  - sing-box Desktop: `https://alexkris-rules.pages.dev/sing-box/non-ip/direct-process.srs`
- **Unified Real-IP / Fake-IP Filter (`realip`)**:
  - Mihomo: `https://alexkris-rules.pages.dev/mihomo/non-ip/realip.mrs` (`dns.fake-ip-filter` `rule-set:realip`)
  - sing-box: `https://alexkris-rules.pages.dev/sing-box/non-ip/realip.srs`
  - Surge Module: `https://alexkris-rules.pages.dev/surge/module/realip.sgmodule`
- **Surge Local DNS Mapping Module**:
  - `https://alexkris-rules.pages.dev/surge/module/local-dns-mapping.sgmodule` (backed by 6 clean `surge/domainset/dns-*.conf` `DOMAIN-SET`s)
- **sing-box Private DNS Set (`private`)**:
  - `https://alexkris-rules.pages.dev/sing-box/non-ip/private.srs` (compiled directly from `v2fly/data/private` with dotless-hostname regex preserved)

## Local Build & Verification

```sh
RULES_REQUIRE_LOCAL_SOURCES=1 python3 scripts/build_rules.py
python3 scripts/build_mitm.py
python3 -m unittest discover -s tests -v
python3 scripts/check_rules_guard.py --check-shrink --audit
python3 scripts/build_site.py
```

## License

Original code, scripts, custom rules, and profiles in this repository are licensed under AGPL-3.0 unless otherwise stated. Upstream rule data remains under its respective upstream licenses (see [NOTICE.md](NOTICE.md)).
