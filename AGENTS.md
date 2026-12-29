# AGENTS.md

## Repository Purpose

This repository publishes personal, opinionated proxy rule overlays and client modules for multiple clients (Surge, Loon, Mihomo, sing-box, Anywhere). Keep the repository public-safe: do not commit private media domains, proxy subscriptions, node names, tokens, or personal infrastructure secrets.

Respond in Simplified Chinese by default when discussing this repository.

## Current Rule Model

`config/rules.json` is the source of truth for all generated rule sets and Surge modules. Generated files are never sources.

Pipeline:

```text
first-party upstream checkouts (.upstream/) / explicit local rules in config/rules.json
  -> scripts/build_rules.py parses (v2fly, dnsmasq, Base64 gfwlist, SKK, CIDR),
     normalizes, deduplicates, applies suffix-aware exclude / exclude_listed_by filters,
     collapses IP CIDRs, drops domain rules already covered by a DOMAIN-SUFFIX in the same set
  -> plain/ observable text rule artifacts
  -> client artifacts (anywhere/, surge/, loon/, mihomo/, sing-box/) & Surge modules (surge/module/*.sgmodule)
```

`outputs` controls Anywhere `.arrs` files (and serves as reusable named rule sets for `artifacts`). `artifacts` controls Surge, Loon, Mihomo, and sing-box outputs. `surge_modules` generates self-hosted `.sgmodule` files (`realip.sgmodule` and `local-dns-mapping.sgmodule`).

Profile order (top to bottom):
`direct-extra` > `speedtest` > `ai` > `crypto` > `paypal` > `stream-jp` > `nsfw` > `stream` > `telegram` > `apple-proxy` > `apple` > `microsoft-cdn` > `game-download` > `download` > `cdn` > `google` > `direct` > `cn-domain` > `global` > IP rules (`telegram-ip` `no-resolve`; `lan-ip` / `china-ip` resolve fallback) > `FINAL`.

Core generated groups:

- `direct-extra`: user temporary direct scratchpad overlay (empty by default, emitting RFC 6761 `DOMAIN,direct-extra.invalid` so compilers never receive an empty rule set).
- `speedtest`: SKK Speedtest domainset (excluding mainland China speedtest hosts).
- `ai`: v2fly `category-ai-!cn` plus Claude/Anthropic, `webpubsub.azure.com` (covering ChatGPT & Copilot Azure Web PubSub), `ai.com`, `g.ai`, `z.ai`, and exact Google AI / Antigravity service hosts. Pure `DOMAIN`/`DOMAIN-SUFFIX` (no `DOMAIN-KEYWORD`, no `mihomo/classical/ai.list`); also published as `surge/domainset/ai.conf`.
- `crypto`: v2fly `category-cryptocurrency`, routed to `Crypto` (`TW` / `KR`) to avoid exchange IP blocks in US/HK/JP/SG.
- `paypal`: v2fly `paypal`.
- `stream-jp`: SKK Stream JP fused with v2fly `dmm` (including `dmm-porn` / `fanza.jp`), `dlsite`, `abema`, `niconico`, `tver`, and `radiko` (`@ads` excluded), routed to `JP`.
- `nsfw`: v2fly `category-porn` (`@ads` and `stream-jp` excluded so legitimate Japan-locked DMM/FANZA/DLsite stay on `JP`) plus dedicated video/manga CDNs (`hanime-cdn.com`, `1hanime.com`, `missav123.to`, `99avcdn.*`), routed to `HK`.
- `stream` & `stream-{hk,tw,us,kr,eu}`: SKK Stream Services (`stream` merges v2fly `tiktok`, Apple TV+ `tv.apple.com` / `hls-svod.itunes.apple.com`, and `ytimg.com` / `youtu.be`, and excludes `nsfw`).
- `telegram` / `telegram-ip`: SKK Telegram domains and first-party official Telegram IP CIDRs (`core.telegram.org/resources/cidr.txt` + AS62041 additions, collapsed). Anywhere `telegram.arrs` combines both.
- `apple-proxy` & `apple`: unified SKK Apple CDN + CN + Services (`is1-ssl.mzstatic.com`, `time.apple.com`, excluding `gfwlist`) on `DIRECT`, preceded by `apple-proxy` for non-mainland Apple services. Do not put `statici.icloud.com` in `apple-proxy`.
- `microsoft-cdn`: SKK Microsoft CDN.
- `game-download` & `download`: `non-ip/download` merges `download-domainset` + `download-non-ip` (excluding `ai`) so Mihomo and sing-box load a single domain binary (`surge/domainset/download.conf` remains published for compatibility).
- `cdn`: SKK `cdn-domainset` + `cdn-non-ip` for high-bandwidth IDC routing (`CDN`), excluding `.cn`, `domestic`, `domestic-cdn`, certificate/NTP infrastructure, and all higher-priority proxy/direct sets (`direct-extra`, `ai`, `crypto`, `paypal`, `stream-jp`, `nsfw`, `stream`, `telegram`, `apple-proxy`, `apple`, `game-download`, `download`) so Anywhere's deepest-suffix matcher matches sequential profiles.
- `google`: v2fly `google` (keep `stream` and `ai` above `google`).
- `direct`: SKK Direct pure domain rules plus VoWiFi `3gppnetwork.org` and OS connectivity checks (`msftconnecttest.com`, `msftncsi.com`); desktop `PROCESS-NAME` rules are decoupled into `direct-process`.
- `cn-domain` & `cn-domain-full`:
  - `cn-domain`: lean, curated mainland China domain set (~6.7k non-`.cn` corporate/app root domains + `.cn`, ~92 KB `surge/domainset/cn-domain.conf` for tvOS-safe background validation) built from v2fly `cn`, global v2fly `@cn` tags, SKK `domestic` + `domestic_cdn`, DigiCert OCSP/CRL, and verified mainland enterprise roots, with `qhimgs?.com` expanded to `qhimgs0..9.com` and overseas leaks excluded.
  - `cn-domain-full`: optional full semantic mainland China domain set (~107k pure `DOMAIN`/`DOMAIN-SUFFIX` rules; also published as `surge/domainset/cn-domain-full.conf`) adding `felixonmars/dnsmasq-china-list` filtered by `drop_bare_tlds` (preventing bare `.top`/`.wang` leaks), multi-label public suffix `keep_own_site`, `v2fly-not-cn`, `v2fly-tld-not-cn` + `hk`/`tw`/`mo`, `skk-global`, `gfwlist`, and offshore gambling/piracy exclusions.
- `global`: comprehensive overseas & blocked domain set (~21.6k pure `DOMAIN`/`DOMAIN-SUFFIX` rules; also published as `surge/domainset/global.conf`) built from SKK `global` (keywords stripped), all v2fly `*-!cn` service categories + global `@!cn` tags + `category-cryptocurrency`, and first-party `gfwlist/gfwlist`, guaranteed 100% mutually exclusive with both `cn-domain` and `cn-domain-full`, `direct-extra`, `lan`, and `apple`.
- `lan` / `lan-ip` / `china-ip`: self-maintained RFC private CIDRs (`lan-ip`, omitted for sing-box which uses `ip_is_private`) and first-party `gaoyifan/china-operator-ip` IPv4 CIDRs (`china-ip`, validated disjoint from private/Cloudflare/Telegram CIDRs; Surge/Loon `lan-ip` and `china-ip` omit per-line `no-resolve` so `[Rule]` controls fallback resolution).
- Support artifacts:
  - `direct-process`: unified desktop direct process rule set (downloaders, BT clients, remote desktop, mesh VPN, proxy cores) compiled to `surge/non-ip/direct-process.conf`, `mihomo/classical/direct-process.list`, and `sing-box/non-ip/direct-process.srs` (placed at the very top of desktop profiles only; omitted from mobile profiles).
  - `realip`: unified Fake-IP exemption list compiled to `mihomo/non-ip/realip.mrs`, `sing-box/non-ip/realip.srs`, and `surge/module/realip.sgmodule`.
  - `private`: compiled directly from `v2fly/data/private` (`allow_regexp: true`) to `sing-box/non-ip/private.srs` (and `sing-box/geosite/geosite-private.srs` for backward compatibility), eliminating the `SagerNet/sing-geosite` mirror dependency.
  - `dns-{ali,doh-pub,bytedance,baidu,qihoo360,system}` + `surge/module/local-dns-mapping.sgmodule`: pure mainland vendor DNS `DOMAIN-SET`s built from `v2fly` (`@!cn` and `gfwlist` excluded).

## First-Party Upstream Checkouts & Build Commands

Prepare `.upstream` locally to match CI:

```sh
mkdir -p .upstream .upstream/telegram
git clone --depth 1 --filter=blob:none --sparse https://github.com/SukkaLab/ruleset.skk.moe.git .upstream/skk
git -C .upstream/skk sparse-checkout set List
git clone --depth 1 --filter=blob:none --sparse https://github.com/v2fly/domain-list-community.git .upstream/v2fly
git -C .upstream/v2fly sparse-checkout set data
git clone --depth 1 --filter=blob:none --sparse https://github.com/felixonmars/dnsmasq-china-list.git .upstream/dnsmasq-china-list
git -C .upstream/dnsmasq-china-list sparse-checkout set --no-cone /accelerated-domains.china.conf
git clone --depth 1 --filter=blob:none --sparse https://github.com/gfwlist/gfwlist.git .upstream/gfwlist
git -C .upstream/gfwlist sparse-checkout set --no-cone /gfwlist.txt
git clone --depth 1 --filter=blob:none --sparse --branch ip-lists https://github.com/gaoyifan/china-operator-ip.git .upstream/china-operator-ip
git -C .upstream/china-operator-ip sparse-checkout set --no-cone /china.txt
curl -fL -o .upstream/telegram/cidr.txt https://core.telegram.org/resources/cidr.txt
```

Build and verify:

```sh
python3 -m json.tool config/rules.json >/tmp/rules_config.json
RULES_REQUIRE_LOCAL_SOURCES=1 python3 scripts/build_rules.py
python3 scripts/build_mitm.py
python3 -m unittest discover -s tests -v
python3 scripts/check_rules_guard.py --check-shrink --audit
python3 scripts/build_site.py
git diff --check
```

Requires `mihomo` and `sing-box` CLIs on `PATH`. Use Conventional Commits without AI attribution.
