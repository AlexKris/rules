from __future__ import annotations

import ipaddress
import json
import re
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import build_rules  # noqa: E402


PROFILE_DOMAIN_ORDER = [
    ("direct-extra", ["plain/non-ip/direct-extra.txt"]),
    ("speedtest", ["plain/domainset/speedtest.txt"]),
    ("ai", ["plain/non-ip/ai.txt"]),
    ("crypto", ["plain/non-ip/crypto.txt"]),
    ("paypal", ["plain/non-ip/paypal.txt"]),
    ("stream-jp", ["plain/non-ip/stream-jp.txt"]),
    ("nsfw", ["plain/non-ip/nsfw.txt"]),
    ("stream", ["plain/non-ip/stream.txt"]),
    ("telegram", ["plain/non-ip/telegram.txt"]),
    ("apple-proxy", ["plain/non-ip/apple-proxy.txt"]),
    ("apple", ["plain/non-ip/apple.txt"]),
    ("microsoft-cdn", ["plain/non-ip/microsoft-cdn.txt"]),
    ("game-download", ["plain/domainset/game-download.txt"]),
    ("download", ["plain/non-ip/download.txt"]),
    ("cdn", ["plain/non-ip/cdn.txt"]),
    ("google", ["plain/non-ip/google.txt"]),
    ("direct", ["plain/non-ip/direct.txt"]),
    ("cn-domain", ["plain/non-ip/cn-domain.txt"]),
    ("global", ["plain/non-ip/global.txt"]),
]

PROFILE_IP_ORDER = [
    ("telegram-ip", "plain/ip/telegram-ip.txt"),
    ("lan-ip", "plain/ip/lan-ip.txt"),
    ("china-ip", "plain/ip/china-ip.txt"),
]

ANYWHERE_ORDER = [
    "direct-extra",
    "lan",
    "china-ip",
    "ai",
    "crypto",
    "paypal",
    "stream-jp",
    "nsfw",
    "stream-hk",
    "stream-tw",
    "stream-us",
    "stream-kr",
    "stream-eu",
    "stream",
    "telegram",
    "apple-proxy",
    "apple",
    "game-download",
    "download",
    "cdn",
    "google",
    "cn-domain",
    "global",
]


class PlainMatcher:
    def __init__(self, paths: list[str]) -> None:
        self.exact: set[str] = set()
        self.suffix: set[str] = set()
        self.keywords: list[str] = []
        self.wildcards: list[re.Pattern[str]] = []
        for rel in paths:
            for line in (ROOT / rel).read_text(encoding="utf-8").splitlines():
                if "," not in line:
                    continue
                rule_type, value = line.split(",", 1)
                if rule_type == "DOMAIN":
                    self.exact.add(value)
                elif rule_type == "DOMAIN-SUFFIX":
                    self.suffix.add(value)
                elif rule_type == "DOMAIN-KEYWORD":
                    self.keywords.append(value)
                elif rule_type == "DOMAIN-WILDCARD":
                    self.wildcards.append(re.compile(build_rules.wildcard_to_domain_regex(value)))
                elif rule_type == "DOMAIN-REGEX":
                    self.wildcards.append(re.compile(value))

    def matches(self, domain: str) -> bool:
        if domain in self.exact or domain in self.suffix:
            return True
        labels = domain.split(".")
        if any(".".join(labels[i:]) in self.suffix for i in range(1, len(labels))):
            return True
        if any(keyword in domain for keyword in self.keywords):
            return True
        return any(pattern.search(domain) for pattern in self.wildcards)


def load_ip_networks(rel: str) -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
    return [
        ipaddress.ip_network(line.strip(), strict=False)
        for line in (ROOT / rel).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


class AnywhereRouter:
    """Models Anywhere's User-tier matcher: deepest suffix > longest keyword > list order."""

    def __init__(self, names: list[str]) -> None:
        self.order = {name: idx for idx, name in enumerate(names)}
        self.suffix_owner: dict[str, str] = {}
        self.keywords: list[tuple[int, int, str, str]] = []
        self.cidrs: list[tuple[int, int, ipaddress.IPv4Network | ipaddress.IPv6Network, str]] = []
        for name in names:
            for line in (ROOT / "anywhere" / f"{name}.arrs").read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" in line or "," not in line:
                    continue
                code, value = (part.strip() for part in line.split(",", 1))
                if code == "2":
                    self.suffix_owner.setdefault(value, name)
                elif code == "3":
                    self.keywords.append((-len(value), self.order[name], value, name))
                elif code in {"0", "1"}:
                    net = ipaddress.ip_network(value, strict=False)
                    self.cidrs.append((-net.prefixlen, self.order[name], net, name))
        self.keywords.sort(key=lambda item: (item[0], item[1]))
        self.cidrs.sort(key=lambda item: (item[0], item[1]))

    def route_domain(self, domain: str) -> str:
        labels = domain.split(".")
        for i in range(len(labels)):
            candidate = ".".join(labels[i:])
            if candidate in self.suffix_owner:
                return self.suffix_owner[candidate]
        for _, _, keyword, name in self.keywords:
            if keyword in domain:
                return name
        return "final"

    def route_ip(self, addr: str) -> str:
        ip = ipaddress.ip_address(addr)
        for _, _, net, name in self.cidrs:
            if ip.version == net.version and ip in net:
                return name
        return "final"


class RoutingAnchorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.anchors = json.loads((ROOT / "tests" / "anchors.json").read_text(encoding="utf-8"))
        cls.domain_sets = [(name, PlainMatcher(paths)) for name, paths in PROFILE_DOMAIN_ORDER]
        cls.ip_sets = [(name, load_ip_networks(path)) for name, path in PROFILE_IP_ORDER]
        cls.anywhere = AnywhereRouter(ANYWHERE_ORDER)

    def route_domain(self, domain: str) -> str:
        for name, matcher in self.domain_sets:
            if matcher.matches(domain):
                return name
        return "final"

    def route_ip(self, addr: str) -> str:
        ip = ipaddress.ip_address(addr)
        for name, networks in self.ip_sets:
            if any(ip.version == net.version and ip in net for net in networks):
                return name
        return "final"

    def test_profile_domain_anchors(self) -> None:
        for item in self.anchors["domain_anchors"]:
            domain, expect = item["domain"], item["expect"]
            with self.subTest(domain=domain, expect=expect):
                self.assertEqual(self.route_domain(domain), expect)

    def test_profile_ip_anchors(self) -> None:
        for item in self.anchors["ip_anchors"]:
            ip, expect = item["ip"], item["expect"]
            with self.subTest(ip=ip, expect=expect):
                self.assertEqual(self.route_ip(ip), expect)

    def test_anywhere_domain_anchors(self) -> None:
        for item in self.anchors["domain_anchors"]:
            domain = item["domain"]
            expect = item.get("anywhere", item["expect"])
            with self.subTest(domain=domain, expect=expect):
                self.assertEqual(self.anywhere.route_domain(domain), expect)

    def test_anywhere_ip_anchors(self) -> None:
        for item in self.anchors["ip_anchors"]:
            ip = item["ip"]
            expect = item.get("anywhere", item["expect"])
            with self.subTest(ip=ip, expect=expect):
                self.assertEqual(self.anywhere.route_ip(ip), expect)

    def test_cn_domain_and_global_are_mutually_exclusive(self) -> None:
        global_lines = (ROOT / "plain/non-ip/global.txt").read_text(encoding="utf-8").splitlines()
        for cn_rel in ("plain/non-ip/cn-domain.txt", "plain/non-ip/cn-domain-full.txt"):
            cn_matcher = PlainMatcher([cn_rel])
            leaked = [
                line.split(",", 1)[1]
                for line in global_lines
                if "," in line and cn_matcher.matches(line.split(",", 1)[1])
            ]
            self.assertEqual([], leaked[:20], f"global leaked into {cn_rel}: {leaked[:20]}")
            self.assertFalse(cn_matcher.matches("random-overseas.top"), f"{cn_rel} matched bare .top")

    def test_cn_domain_and_ai_are_pure_domainset_rules(self) -> None:
        for rel in (
            "plain/non-ip/cn-domain.txt",
            "plain/non-ip/cn-domain-full.txt",
            "plain/non-ip/ai.txt",
            "plain/non-ip/global.txt",
        ):
            bad = [
                line
                for line in (ROOT / rel).read_text(encoding="utf-8").splitlines()
                if line.strip() and not line.startswith(("DOMAIN,", "DOMAIN-SUFFIX,"))
            ]
            self.assertEqual([], bad, f"{rel} contains non-domainset rules: {bad[:5]}")


if __name__ == "__main__":
    unittest.main()
