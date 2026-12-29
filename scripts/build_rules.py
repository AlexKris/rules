#!/usr/bin/env python3
"""Build generated routing rule sets for multiple proxy clients."""

from __future__ import annotations

import argparse
import base64
import http.client
import io
import ipaddress
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable
from urllib.parse import quote


ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "config" / "rules.json"
MAX_RULES_PER_SET = 200000
V2FLY_DEFAULT_BASE_URL = "https://raw.githubusercontent.com/v2fly/domain-list-community/master/data"
V2FLY_ARCHIVE_URL = "https://github.com/v2fly/domain-list-community/archive/refs/heads/master.tar.gz"
V2FLY_ARCHIVE_CACHE: dict[str, list[str]] | None = None
REQUIRE_LOCAL_SOURCES = os.environ.get("RULES_REQUIRE_LOCAL_SOURCES") == "1"
SKK_RULESET_REPOSITORY = "sukkalab/ruleset.skk.moe"

DNSMASQ_SERVER_RE = re.compile(r"^server=/([^/]+)/")
GFWLIST_HOST_RE = re.compile(r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")

MULTI_LABEL_PUBLIC_SUFFIXES = frozenset({
    "ac.cn", "ac.id", "ac.jp", "ac.kr", "ac.th", "ac.uk", "ac.za",
    "ah.cn", "bj.cn", "co.id", "co.il", "co.in", "co.jp", "co.kr",
    "co.nz", "co.th", "co.uk", "co.za", "com.ar", "com.au", "com.br",
    "com.cn", "com.co", "com.hk", "com.mo", "com.mx", "com.my", "com.pe",
    "com.ph", "com.pl", "com.ru", "com.sa", "com.sg", "com.tr", "com.tw",
    "com.ua", "com.vn", "cq.cn", "edu.au", "edu.cn", "edu.hk", "edu.mo",
    "edu.my", "edu.sg", "edu.tw", "fj.cn", "gd.cn", "go.id", "go.jp",
    "go.kr", "go.th", "gov.au", "gov.cn", "gov.hk", "gov.mo", "gov.my",
    "gov.sg", "gov.tw", "gov.uk", "gs.cn", "gx.cn", "gz.cn", "ha.cn",
    "hb.cn", "he.cn", "hi.cn", "hl.cn", "hn.cn", "idv.hk", "idv.tw",
    "in.th", "jl.cn", "js.cn", "jx.cn", "ln.cn", "mil.cn", "ne.jp",
    "ne.kr", "net.au", "net.br", "net.cn", "net.hk", "net.in", "net.mo",
    "net.my", "net.nz", "net.sg", "net.tw", "nm.cn", "nx.cn", "or.id",
    "or.jp", "or.kr", "or.th", "org.au", "org.br", "org.cn", "org.hk",
    "org.in", "org.mo", "org.my", "org.nz", "org.sg", "org.tw", "org.uk",
    "qh.cn", "sc.cn", "sd.cn", "sh.cn", "sn.cn", "sx.cn", "tj.cn",
    "tw.cn", "xj.cn", "xz.cn", "yn.cn", "zj.cn",
})

DISALLOWED_CHINA_IP_CIDRS = tuple(
    ipaddress.ip_network(cidr)
    for cidr in (
        "10.0.0.0/8",
        "100.64.0.0/10",
        "127.0.0.0/8",
        "169.254.0.0/16",
        "172.16.0.0/12",
        "192.168.0.0/16",
        "198.18.0.0/15",
        "1.0.0.0/24",
        "1.1.1.0/24",
        "103.21.244.0/22",
        "103.22.200.0/22",
        "103.31.4.0/22",
        "104.16.0.0/13",
        "104.24.0.0/14",
        "108.162.192.0/18",
        "131.0.72.0/22",
        "141.101.64.0/18",
        "162.158.0.0/15",
        "172.64.0.0/13",
        "173.245.48.0/20",
        "188.114.96.0/20",
        "190.93.240.0/20",
        "197.234.240.0/22",
        "198.41.128.0/17",
        "91.105.192.0/23",
        "91.108.4.0/22",
        "91.108.8.0/21",
        "91.108.16.0/21",
        "91.108.56.0/22",
        "95.161.64.0/20",
        "149.154.160.0/20",
        "185.76.151.0/24",
        "194.221.250.50/32",
    )
)

RULE_TYPE_TO_ARRS = {
    "IP-CIDR": 0,
    "IP-CIDR6": 1,
    "DOMAIN": 2,
    "DOMAIN-SUFFIX": 2,
    "DOMAIN-KEYWORD": 3,
}

ALIASES = {
    "HOST": "DOMAIN",
    "HOST-SUFFIX": "DOMAIN-SUFFIX",
    "HOST-KEYWORD": "DOMAIN-KEYWORD",
    "IP6-CIDR": "IP-CIDR6",
}


@dataclass(frozen=True)
class Rule:
    rule_type: str
    value: str
    attrs: frozenset[str] = frozenset()

    @property
    def key(self) -> tuple[str, str]:
        return self.rule_type, self.value


def clean_line(raw: str) -> str | None:
    line = raw.strip()
    if not line or line.startswith("#") or line.startswith(";"):
        return None
    if line in {"payload:", "rules:", "rule-providers:"}:
        return None
    if line.startswith("- "):
        line = line[2:].strip()
    if line.startswith("'") and line.endswith("'"):
        line = line[1:-1].strip()
    if line.startswith('"') and line.endswith('"'):
        line = line[1:-1].strip()
    line = re.sub(r"\s+#.*$", "", line)
    line = re.sub(r"\s+//.*$", "", line)
    return line.strip() or None


def split_rule_line(line: str) -> list[str]:
    return [field.strip() for field in line.split(",") if field.strip()]


def normalize_domain(value: str) -> str | None:
    domain = value.strip().strip(".").lower()
    if not domain or " " in domain or "/" in domain:
        return None
    return domain


def normalize_keyword(value: str) -> str | None:
    keyword = value.strip().lower()
    return keyword or None


def normalize_wildcard(value: str) -> str | None:
    wildcard = value.strip().lower()
    if not wildcard or " " in wildcard or "/" in wildcard:
        return None
    return wildcard


def normalize_cidr(value: str, rule_type: str) -> str | None:
    try:
        network = ipaddress.ip_network(value.strip(), strict=False)
    except ValueError:
        return None
    if rule_type == "IP-CIDR" and network.version != 4:
        return None
    if rule_type == "IP-CIDR6" and network.version != 6:
        return None
    return str(network)


def normalize_text_matcher(value: str) -> str | None:
    matcher = value.strip()
    return matcher or None


def infer_bare_rule(line: str, default_domain_type: str) -> str:
    bare = line.strip().strip("'\"")
    if bare.startswith("+."):
        return f"DOMAIN-SUFFIX,{bare[2:]}"
    if bare.startswith("."):
        return f"DOMAIN-SUFFIX,{bare[1:]}"
    try:
        network = ipaddress.ip_network(bare, strict=False)
    except ValueError:
        network = None
    if network is not None:
        return f"IP-CIDR6,{bare}" if network.version == 6 else f"IP-CIDR,{bare}"
    if "," not in bare and "." in bare and " " not in bare:
        return f"{default_domain_type},{bare}"
    return bare


def parse_rule(line: str, default_domain_type: str) -> tuple[Rule | None, str | None]:
    cleaned = clean_line(line)
    if cleaned is None:
        return None, None

    if cleaned.upper().startswith(("URL-REGEX,", "DOMAIN-REGEX,", "PROCESS-PATH-REGEX,")):
        rule_type, raw_val = cleaned.split(",", 1)
        normalized = normalize_text_matcher(raw_val)
        rt = rule_type.strip().upper()
        return (Rule(rt, normalized), None) if normalized else (None, rt)

    fields = split_rule_line(infer_bare_rule(cleaned, default_domain_type))
    if len(fields) < 2:
        return None, "UNKNOWN"

    rule_type = ALIASES.get(fields[0].upper(), fields[0].upper())
    value = fields[1]

    if rule_type in {"DOMAIN", "DOMAIN-SUFFIX"}:
        normalized = normalize_domain(value)
        return (Rule(rule_type, normalized), None) if normalized else (None, rule_type)
    if rule_type == "DOMAIN-KEYWORD":
        normalized = normalize_keyword(value)
        return (Rule(rule_type, normalized), None) if normalized else (None, rule_type)
    if rule_type == "DOMAIN-WILDCARD":
        normalized = normalize_wildcard(value)
        return (Rule(rule_type, normalized), None) if normalized else (None, rule_type)
    if rule_type in {"IP-CIDR", "IP-CIDR6"}:
        normalized = normalize_cidr(value, rule_type)
        return (Rule(rule_type, normalized), None) if normalized else (None, rule_type)
    if rule_type in {"USER-AGENT", "PROCESS-NAME", "PROCESS-PATH-REGEX", "URL-REGEX", "DOMAIN-REGEX"}:
        normalized = normalize_text_matcher(value)
        return (Rule(rule_type, normalized), None) if normalized else (None, rule_type)
    return None, rule_type


def fetch_bytes(url: str, timeout: int = 30, retries: int = 3) -> bytes:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "AlexKris-rules-builder/1.0"},
    )
    last_error: Exception | None = None
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read()
        except (urllib.error.URLError, TimeoutError, http.client.HTTPException, OSError) as error:
            last_error = error
            if attempt + 1 < retries:
                time.sleep(0.5 * (2 ** attempt))
        except Exception as error:
            raise RuntimeError(f"failed to fetch {url}: {error}") from error
    raise RuntimeError(f"failed to fetch {url}: {last_error}") from last_error


def fetch_lines(url: str) -> list[str]:
    return fetch_bytes(url, timeout=30).decode("utf-8-sig", errors="replace").splitlines()


def root_path(path: str) -> Path:
    local_path = Path(path)
    if local_path.is_absolute():
        return local_path
    return ROOT / local_path


def read_local_lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8-sig", errors="replace").splitlines()


def read_configured_lines(source_id: str, source_config: dict) -> list[str]:
    paths = [root_path(path) for path in source_config.get("paths", [])]
    existing_paths = [path for path in paths if path.is_file()]

    if paths and len(existing_paths) == len(paths):
        lines: list[str] = []
        for path in paths:
            lines.extend(read_local_lines(path))
            lines.append("")
        return lines

    if existing_paths:
        missing = ", ".join(str(path.relative_to(ROOT)) for path in paths if not path.is_file())
        raise FileNotFoundError(f"{source_id} has incomplete local sources, missing: {missing}")

    if REQUIRE_LOCAL_SOURCES:
        missing = ", ".join(str(path.relative_to(ROOT)) for path in paths) if paths else "no paths configured"
        raise FileNotFoundError(f"{source_id} requires local sources, missing: {missing}")

    lines = []
    for url in source_config["urls"]:
        lines.extend(fetch_lines(url))
        lines.append("")
    return lines


def parse_dnsmasq_lines(lines: Iterable[str]) -> tuple[list[Rule], dict[str, int]]:
    rules: list[Rule] = []
    seen: set[tuple[str, str]] = set()
    skipped: dict[str, int] = {}
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        match = DNSMASQ_SERVER_RE.match(line)
        if match is None:
            skipped["UNKNOWN"] = skipped.get("UNKNOWN", 0) + 1
            continue
        domain = normalize_domain(match.group(1))
        if domain is None:
            skipped["DOMAIN-SUFFIX"] = skipped.get("DOMAIN-SUFFIX", 0) + 1
            continue
        rule = Rule("DOMAIN-SUFFIX", domain)
        if rule.key not in seen:
            rules.append(rule)
            seen.add(rule.key)
    return rules, skipped


def decode_gfwlist_lines(lines: Iterable[str]) -> list[str]:
    joined = "".join(line.strip() for line in lines if line.strip())
    if not joined:
        return []
    if "[AutoProxy" in joined or "||" in joined or joined.startswith("!"):
        return "\n".join(lines).splitlines()
    try:
        decoded = base64.b64decode(joined, validate=False).decode("utf-8", errors="replace")
    except Exception:
        return list(lines)
    if "[AutoProxy" in decoded or "||" in decoded:
        return decoded.splitlines()
    return list(lines)


def parse_gfwlist_lines(lines: Iterable[str]) -> tuple[list[Rule], dict[str, int]]:
    decoded_lines = decode_gfwlist_lines(lines)
    blocked: list[str] = []
    blocked_set: set[str] = set()
    whitelisted: set[str] = set()
    skipped: dict[str, int] = {}

    for raw_line in decoded_lines:
        line = raw_line.strip()
        if not line or line.startswith(("!", "[")):
            continue
        is_whitelist = line.startswith("@@")
        if is_whitelist:
            line = line[2:].strip()
        if line.startswith("/") and line.endswith("/"):
            skipped["REGEXP"] = skipped.get("REGEXP", 0) + 1
            continue
        line = urllib.parse.unquote(line).lstrip("|")
        if "://" in line:
            line = line.split("://", 1)[1]
        host = re.split(r"[/\?:]", line, maxsplit=1)[0].strip().lower()
        if host.startswith("*."):
            host = host[2:]
        if "*" in host:
            if ".*" in host:
                skipped["WILDCARD"] = skipped.get("WILDCARD", 0) + 1
                continue
            host = ".".join(part for part in host.split(".") if "*" not in part)
        host = host.strip(".")
        if not host:
            continue
        try:
            ipaddress.ip_address(host)
            skipped["IP"] = skipped.get("IP", 0) + 1
            continue
        except ValueError:
            pass
        if not GFWLIST_HOST_RE.match(host):
            continue
        if is_whitelist:
            whitelisted.add(host)
        elif host not in blocked_set:
            blocked.append(host)
            blocked_set.add(host)

    rules = [Rule("DOMAIN-SUFFIX", host) for host in blocked if host not in whitelisted]
    return rules, skipped


def v2fly_data_url(base_url: str, list_name: str) -> str:
    return f"{base_url.rstrip('/')}/{quote(list_name, safe='!-._~/')}"


def load_v2fly_archive() -> dict[str, list[str]]:
    global V2FLY_ARCHIVE_CACHE
    if V2FLY_ARCHIVE_CACHE is not None:
        return V2FLY_ARCHIVE_CACHE

    archive_data = fetch_bytes(V2FLY_ARCHIVE_URL, timeout=60)
    data_files: dict[str, list[str]] = {}
    with tarfile.open(fileobj=io.BytesIO(archive_data), mode="r:gz") as archive:
        for member in archive.getmembers():
            if not member.isfile():
                continue
            parts = member.name.split("/", 2)
            if len(parts) != 3 or parts[1] != "data":
                continue
            extracted = archive.extractfile(member)
            if extracted is None:
                continue
            data_files[parts[2]] = extracted.read().decode("utf-8-sig", errors="replace").splitlines()

    V2FLY_ARCHIVE_CACHE = data_files
    return data_files


def v2fly_local_dir(source_config: dict) -> Path | None:
    local_dir = source_config.get("local_dir")
    if local_dir is None:
        if REQUIRE_LOCAL_SOURCES:
            raise FileNotFoundError("v2fly source requires local_dir")
        return None

    path = root_path(local_dir)
    if path.is_dir():
        return path
    if REQUIRE_LOCAL_SOURCES:
        raise FileNotFoundError(f"v2fly local_dir not found: {path.relative_to(ROOT)}")
    return None


def read_v2fly_lines(base_url: str, list_name: str, local_dir: Path | None) -> list[str]:
    if local_dir is not None:
        path = local_dir / list_name
        if not path.is_file():
            raise KeyError(f"v2fly list not found in local_dir: {path.relative_to(ROOT)}")
        return read_local_lines(path)
    if base_url.rstrip("/") == V2FLY_DEFAULT_BASE_URL:
        data_files = load_v2fly_archive()
        if list_name not in data_files:
            raise KeyError(f"v2fly list not found in archive: {list_name}")
        return data_files[list_name]
    return fetch_lines(v2fly_data_url(base_url, list_name))


def iter_all_v2fly_files(base_url: str, local_dir: Path | None) -> Iterable[tuple[str, list[str]]]:
    if local_dir is not None:
        for path in sorted(local_dir.iterdir()):
            if path.is_file():
                yield path.name, read_local_lines(path)
        return
    if base_url.rstrip("/") == V2FLY_DEFAULT_BASE_URL:
        for name, lines in sorted(load_v2fly_archive().items()):
            yield name, lines
        return
    raise ValueError("collect_attr requires local_dir or default v2fly archive base_url")


def split_v2fly_attrs(line: str) -> tuple[str, frozenset[str]]:
    fields = line.split()
    if not fields:
        return "", frozenset()
    main_tok = fields[0]
    raw_attrs: set[str] = set()
    if ":@" in main_tok:
        main_tok, inline_part = main_tok.split(":@", 1)
        for item in inline_part.split("@"):
            cleaned_attr = item.strip().lower()
            if cleaned_attr and not cleaned_attr.startswith("-"):
                raw_attrs.add(cleaned_attr)
    for field in fields[1:]:
        if field.startswith("@") and len(field) > 1 and not field.startswith("@-"):
            raw_attrs.add(field[1:].lower())
    return main_tok, frozenset(raw_attrs)


def parse_v2fly_rule_line(line: str, allow_regexp: bool = False) -> tuple[Rule | None, str | None]:
    cleaned = clean_line(line)
    if cleaned is None:
        return None, None

    expression, attrs = split_v2fly_attrs(cleaned)
    if not expression:
        return None, None

    if expression.startswith("regexp:"):
        if not allow_regexp:
            return None, "REGEXP"
        pattern = normalize_text_matcher(expression.removeprefix("regexp:"))
        return (Rule("DOMAIN-REGEX", pattern, attrs), None) if pattern else (None, "REGEXP")
    if expression.startswith("domain:"):
        value = expression.removeprefix("domain:")
        normalized = normalize_domain(value)
        return (Rule("DOMAIN-SUFFIX", normalized, attrs), None) if normalized else (None, "DOMAIN")
    if expression.startswith("full:"):
        value = expression.removeprefix("full:")
        normalized = normalize_domain(value)
        return (Rule("DOMAIN", normalized, attrs), None) if normalized else (None, "FULL")
    if expression.startswith("keyword:"):
        value = expression.removeprefix("keyword:")
        normalized = normalize_keyword(value)
        return (Rule("DOMAIN-KEYWORD", normalized, attrs), None) if normalized else (None, "KEYWORD")
    if expression.startswith("include:"):
        return None, None
    if ":" in expression:
        return None, expression.split(":", 1)[0].upper()

    normalized = normalize_domain(expression)
    return (Rule("DOMAIN-SUFFIX", normalized, attrs), None) if normalized else (None, "DOMAIN")


def v2fly_include_filter(expression: str) -> tuple[str, Callable[[Rule], bool]]:
    fields = expression.split()
    target = fields[0].removeprefix("include:")
    include_attrs = {
        field[1:].lower()
        for field in fields[1:]
        if field.startswith("@") and len(field) > 1 and not field.startswith("@-")
    }
    exclude_attrs = {
        field[2:].lower()
        for field in fields[1:]
        if field.startswith("@-") and len(field) > 2
    }

    def matches(rule: Rule) -> bool:
        return include_attrs.issubset(rule.attrs) and rule.attrs.isdisjoint(exclude_attrs)

    return target, matches


def parse_v2fly_list(
    list_name: str,
    base_url: str,
    local_dir: Path | None,
    cache: dict[str, tuple[list[Rule], dict[str, int]]],
    stack: tuple[str, ...] = (),
    allow_regexp: bool = False,
) -> tuple[list[Rule], dict[str, int]]:
    if list_name in cache:
        return cache[list_name]
    if list_name in stack:
        chain = " -> ".join((*stack, list_name))
        raise ValueError(f"recursive v2fly include detected: {chain}")

    rules: list[Rule] = []
    skipped: dict[str, int] = {}
    seen: set[tuple[str, str, frozenset[str]]] = set()

    for line in read_v2fly_lines(base_url, list_name, local_dir):
        cleaned = clean_line(line)
        if cleaned is None:
            continue

        if cleaned.startswith("include:"):
            target, matches = v2fly_include_filter(cleaned)
            included_rules, included_skipped = parse_v2fly_list(
                target, base_url, local_dir, cache, (*stack, list_name), allow_regexp=allow_regexp
            )
            for skipped_type, count in included_skipped.items():
                skipped[skipped_type] = skipped.get(skipped_type, 0) + count
            for rule in included_rules:
                if not matches(rule):
                    continue
                full_key = (rule.rule_type, rule.value, rule.attrs)
                if full_key not in seen:
                    rules.append(rule)
                    seen.add(full_key)
            continue

        rule, skipped_type = parse_v2fly_rule_line(cleaned, allow_regexp=allow_regexp)
        if rule is not None:
            full_key = (rule.rule_type, rule.value, rule.attrs)
            if full_key not in seen:
                rules.append(rule)
                seen.add(full_key)
        elif skipped_type:
            skipped[skipped_type] = skipped.get(skipped_type, 0) + 1

    cache[list_name] = (rules, skipped)
    return rules, skipped


def parse_v2fly_source(source_config: dict) -> tuple[list[Rule], dict[str, int]]:
    base_url = source_config.get("base_url", V2FLY_DEFAULT_BASE_URL)
    local_dir = v2fly_local_dir(source_config)
    allow_regexp = bool(source_config.get("allow_regexp", False))
    include_attrs = {attr.lower() for attr in source_config.get("include_attrs", [])}
    exclude_attrs = {attr.lower() for attr in source_config.get("exclude_attrs", [])}
    collect_attr = source_config.get("collect_attr")

    cache: dict[str, tuple[list[Rule], dict[str, int]]] = {}
    rules: list[Rule] = []
    skipped: dict[str, int] = {}
    seen: set[tuple[str, str]] = set()

    def accept(rule: Rule) -> bool:
        if include_attrs and not include_attrs.issubset(rule.attrs):
            return False
        if exclude_attrs and not rule.attrs.isdisjoint(exclude_attrs):
            return False
        return True

    for list_name in source_config.get("lists", []):
        parsed_rules, parsed_skipped = parse_v2fly_list(
            list_name, base_url, local_dir, cache, allow_regexp=allow_regexp
        )
        for skipped_type, count in parsed_skipped.items():
            skipped[skipped_type] = skipped.get(skipped_type, 0) + count
        for rule in parsed_rules:
            if accept(rule) and rule.key not in seen:
                rules.append(rule)
                seen.add(rule.key)

    if collect_attr:
        target_attr = collect_attr.lower()
        for _, lines in iter_all_v2fly_files(base_url, local_dir):
            for line in lines:
                cleaned = clean_line(line)
                if cleaned is None or cleaned.startswith("include:"):
                    continue
                rule, _ = parse_v2fly_rule_line(cleaned, allow_regexp=allow_regexp)
                if rule is not None and target_attr in rule.attrs and accept(rule) and rule.key not in seen:
                    rules.append(rule)
                    seen.add(rule.key)

    return rules, skipped


def parse_lines(
    lines: Iterable[str],
    default_domain_type: str,
    source_marker_domains: set[str],
) -> tuple[list[Rule], dict[str, int]]:
    rules: list[Rule] = []
    seen: set[tuple[str, str]] = set()
    skipped: dict[str, int] = {}
    for line in lines:
        rule, skipped_type = parse_rule(line, default_domain_type)
        if rule is not None and rule.value in source_marker_domains:
            continue
        if rule is not None and rule.key not in seen:
            rules.append(rule)
            seen.add(rule.key)
        elif skipped_type:
            skipped[skipped_type] = skipped.get(skipped_type, 0) + 1
    return rules, skipped


def is_skk_ruleset_source(source_config: dict) -> bool:
    return any(
        SKK_RULESET_REPOSITORY in url.lower()
        for url in source_config.get("urls", [])
    )


def detect_skk_marker_domain(lines: Iterable[str], default_domain_type: str) -> str | None:
    """Return SKK's rotating first-rule marker without filtering other *.skk.moe domains."""
    for line in lines:
        if clean_line(line) is None:
            continue
        rule, _ = parse_rule(line, default_domain_type)
        if rule is not None and rule.rule_type == "DOMAIN" and rule.value.endswith(".skk.moe"):
            return rule.value
        return None
    return None


def registrable_site(domain: str) -> str:
    labels = domain.split(".")
    if len(labels) < 2:
        return domain
    last_two = ".".join(labels[-2:])
    if len(labels) >= 3 and last_two in MULTI_LABEL_PUBLIC_SUFFIXES:
        return ".".join(labels[-3:])
    return last_two


def keep_own_site_rules(rules: list[Rule]) -> tuple[list[Rule], int]:
    """Keep domain rules whose registrable site is itself present in the source.

    Foreign enterprises that delegate only a China subdomain to mainland DNS
    (e.g. `cn.bing.com`, `dl.google.com`) are dropped because their root domain
    is absent from `dnsmasq-china-list`, while multi-label public suffixes such
    as `.com.hk` and `.gov.mo` keep their 3-label registrable root.
    """
    values = {rule.value for rule in rules}
    kept = [rule for rule in rules if registrable_site(rule.value) in values]
    return kept, len(rules) - len(kept)


def keep_ranked_rules(rules: list[Rule], ranked: set[str]) -> tuple[list[Rule], int]:
    values = {rule.value for rule in rules}
    kept = []
    for rule in rules:
        site = registrable_site(rule.value)
        if site in values and site in ranked:
            kept.append(rule)
    return kept, len(rules) - len(kept)


def wildcard_trailing_domain(pattern: str) -> str | None:
    labels = pattern.split(".")
    clean_tail: list[str] = []
    for label in reversed(labels):
        if "*" in label or "?" in label:
            break
        clean_tail.append(label)
    if len(clean_tail) < 2:
        return None
    return ".".join(reversed(clean_tail))


def drop_listed_rules(rules: list[Rule], listed: list[Rule]) -> list[Rule]:
    """Drop domain/wildcard rules equal to or under a DOMAIN-SUFFIX (or exact DOMAIN) of a listed source."""
    suffixes = {rule.value for rule in listed if rule.rule_type == "DOMAIN-SUFFIX"}
    exacts = {rule.value for rule in listed if rule.rule_type == "DOMAIN"}

    def is_under_suffix(value: str) -> bool:
        labels = value.split(".")
        return any(".".join(labels[index:]) in suffixes for index in range(len(labels)))

    kept: list[Rule] = []
    for rule in rules:
        if rule.rule_type == "DOMAIN":
            if rule.value in exacts or is_under_suffix(rule.value):
                continue
        elif rule.rule_type == "DOMAIN-SUFFIX":
            if is_under_suffix(rule.value):
                continue
        elif rule.rule_type == "DOMAIN-WILDCARD":
            tail = wildcard_trailing_domain(rule.value)
            if tail is not None and is_under_suffix(tail):
                continue
        kept.append(rule)
    return kept


def drop_excluded_rules(rules: list[Rule], exclude_entries: Iterable[str]) -> list[Rule]:
    """Drop rules matching exclude entries; bare domains exclude the suffix and all subdomains."""
    exact_keys: set[tuple[str, str]] = set()
    suffix_rules: list[Rule] = []

    for raw in exclude_entries:
        entry = raw.strip()
        if not entry:
            continue
        if "," in entry:
            parsed, _ = parse_rule(entry, "DOMAIN-SUFFIX")
            if parsed is None:
                continue
            if parsed.rule_type == "DOMAIN-SUFFIX":
                suffix_rules.append(parsed)
            else:
                exact_keys.add(parsed.key)
        else:
            normalized = normalize_domain(entry)
            if normalized is not None:
                suffix_rules.append(Rule("DOMAIN-SUFFIX", normalized))

    filtered = [rule for rule in rules if rule.key not in exact_keys]
    if suffix_rules:
        filtered = drop_listed_rules(filtered, suffix_rules)
    return filtered


def collapse_ip_rules(rules: list[Rule]) -> list[Rule]:
    v4_nets: list[ipaddress.IPv4Network] = []
    v6_nets: list[ipaddress.IPv6Network] = []
    has_ip = False
    for rule in rules:
        if rule.rule_type == "IP-CIDR":
            v4_nets.append(ipaddress.IPv4Network(rule.value, strict=False))
            has_ip = True
        elif rule.rule_type == "IP-CIDR6":
            v6_nets.append(ipaddress.IPv6Network(rule.value, strict=False))
            has_ip = True
    if not has_ip:
        return rules

    non_ip = [rule for rule in rules if rule.rule_type not in {"IP-CIDR", "IP-CIDR6"}]
    collapsed_v4 = [Rule("IP-CIDR", str(net)) for net in ipaddress.collapse_addresses(v4_nets)]
    collapsed_v6 = [Rule("IP-CIDR6", str(net)) for net in ipaddress.collapse_addresses(v6_nets)]
    return non_ip + collapsed_v4 + collapsed_v6


def validate_china_ip_disjoint(rules: list[Rule]) -> None:
    for rule in rules:
        if rule.rule_type != "IP-CIDR":
            continue
        net = ipaddress.IPv4Network(rule.value, strict=False)
        for forbidden in DISALLOWED_CHINA_IP_CIDRS:
            if net.overlaps(forbidden):
                raise ValueError(f"china-ip CIDR {net} overlaps disallowed network {forbidden}")


def read_config(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def load_source_rules(config: dict) -> tuple[dict[str, list[Rule]], dict[str, dict[str, int]]]:
    source_marker_domains = set(config.get("source_marker_domains", []))
    loaded: dict[str, list[Rule]] = {}
    skipped_by_source: dict[str, dict[str, int]] = {}

    for source_id, source_config in config["sources"].items():
        kind = source_config.get("kind")
        if kind == "v2fly":
            rules, skipped = parse_v2fly_source(source_config)
        elif kind == "dnsmasq":
            lines = read_configured_lines(source_id, source_config)
            rules, skipped = parse_dnsmasq_lines(lines)
        elif kind == "gfwlist":
            lines = read_configured_lines(source_id, source_config)
            rules, skipped = parse_gfwlist_lines(lines)
        elif kind == "inline":
            default_type = source_config.get("default_type", "DOMAIN-SUFFIX")
            rules, skipped = parse_lines(source_config.get("rules", []), default_type, source_marker_domains)
        else:
            default_type = "DOMAIN" if kind == "domainset" else "DOMAIN-SUFFIX"
            lines = read_configured_lines(source_id, source_config)
            marker_domains = source_marker_domains
            if is_skk_ruleset_source(source_config):
                detected_marker = detect_skk_marker_domain(lines, default_type)
                if detected_marker is not None:
                    marker_domains = source_marker_domains | {detected_marker}
            rules, skipped = parse_lines(lines, default_type, marker_domains)

        if "keep_ranked" in source_config:
            ranking_lines = read_configured_lines(f"{source_id}.keep_ranked", source_config["keep_ranked"])
            ranked = {line.split(",", 1)[1].strip().lower() for line in ranking_lines if "," in line}
            rules, unranked = keep_ranked_rules(rules, ranked)
            skipped["UNRANKED"] = unranked

        if source_config.get("drop_bare_tlds"):
            bare_before = len(rules)
            rules = [rule for rule in rules if "." in rule.value]
            skipped["BARE_TLD"] = bare_before - len(rules)

        if source_config.get("keep_own_site"):
            rules, foreign_subdomains = keep_own_site_rules(rules)
            skipped["FOREIGN_SUBDOMAIN"] = foreign_subdomains

        if source_config.get("drop_rule_types"):
            dropped_types = set(source_config["drop_rule_types"])
            rules = [rule for rule in rules if rule.rule_type not in dropped_types]

        if source_config.get("exclude"):
            rules = drop_excluded_rules(rules, source_config["exclude"])

        for listed_id in source_config.get("exclude_listed_by", []):
            if listed_id not in loaded:
                raise KeyError(f"{source_id} excludes rules listed by an unknown or later source: {listed_id}")
            rules = drop_listed_rules(rules, loaded[listed_id])

        if kind == "ip":
            rules = collapse_ip_rules(rules)

        loaded[source_id] = rules
        skipped_by_source[source_id] = skipped
    return loaded, skipped_by_source


def remove_redundant_domain_rules(rules: list[Rule]) -> list[Rule]:
    """Drop domain rules already covered by a DOMAIN-SUFFIX in the same set."""
    suffixes = {rule.value for rule in rules if rule.rule_type == "DOMAIN-SUFFIX"}

    def covered(value: str, include_self: bool) -> bool:
        labels = value.split(".")
        start = 0 if include_self else 1
        return any(".".join(labels[index:]) in suffixes for index in range(start, len(labels)))

    result: list[Rule] = []
    for rule in rules:
        if rule.rule_type == "DOMAIN" and covered(rule.value, include_self=True):
            continue
        if rule.rule_type == "DOMAIN-SUFFIX" and covered(rule.value, include_self=False):
            continue
        result.append(rule)
    return result


def collect_output_rules(
    output_id: str,
    output_config: dict,
    source_rules: dict[str, list[Rule]],
    source_skipped: dict[str, dict[str, int]],
    source_marker_domains: set[str],
    built_outputs: dict[str, list[Rule]],
) -> tuple[list[Rule], dict[str, int]]:
    rules: list[Rule] = []
    skipped: dict[str, int] = {}
    seen: set[tuple[str, str]] = set()

    for source_id in output_config.get("sources", []):
        for skipped_type, count in source_skipped.get(source_id, {}).items():
            skipped[skipped_type] = skipped.get(skipped_type, 0) + count
        for rule in source_rules[source_id]:
            if rule.key not in seen:
                rules.append(rule)
                seen.add(rule.key)

    if output_config.get("rules"):
        parsed, parsed_skipped = parse_lines(output_config["rules"], "DOMAIN-SUFFIX", source_marker_domains)
        skipped.update(parsed_skipped)
        for rule in parsed:
            if rule.key not in seen:
                rules.append(rule)
                seen.add(rule.key)

    if output_config.get("add"):
        parsed, parsed_skipped = parse_lines(output_config["add"], "DOMAIN-SUFFIX", source_marker_domains)
        skipped.update(parsed_skipped)
        for rule in parsed:
            if rule.key not in seen:
                rules.append(rule)
                seen.add(rule.key)

    if output_config.get("drop_rule_types"):
        dropped_types = set(output_config["drop_rule_types"])
        rules = [rule for rule in rules if rule.rule_type not in dropped_types]

    if output_config.get("exclude"):
        rules = drop_excluded_rules(rules, output_config["exclude"])

    for listed_id in output_config.get("exclude_listed_by", []):
        if listed_id in built_outputs:
            listed = built_outputs[listed_id]
        elif listed_id in source_rules:
            listed = source_rules[listed_id]
        else:
            raise KeyError(f"{output_id} excludes rules listed by an unknown or later output: {listed_id}")
        rules = drop_listed_rules(rules, listed)

    rules = collapse_ip_rules(remove_redundant_domain_rules(rules))
    if output_id == "china-ip":
        validate_china_ip_disjoint(rules)
    if not rules:
        rules = [Rule("DOMAIN", f"{output_id}.invalid")]

    if len(rules) > MAX_RULES_PER_SET:
        raise ValueError(f"{output_id} has {len(rules)} rules, above Anywhere limit {MAX_RULES_PER_SET}")
    return rules, skipped


def apply_rule_overrides(
    rules: list[Rule],
    overrides: dict | None,
    source_marker_domains: set[str],
) -> list[Rule]:
    if overrides is None:
        return list(rules)

    result = list(rules)
    seen = {rule.key for rule in result}

    for line in overrides.get("add", []):
        rule, _ = parse_rule(line, "DOMAIN-SUFFIX")
        if rule is not None and rule.value not in source_marker_domains and rule.key not in seen:
            result.append(rule)
            seen.add(rule.key)

    if overrides.get("drop_rule_types"):
        dropped_types = set(overrides["drop_rule_types"])
        result = [rule for rule in result if rule.rule_type not in dropped_types]

    if overrides.get("exclude"):
        result = drop_excluded_rules(result, overrides["exclude"])
    return result


def write_text(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def clean_mihomo_classical() -> None:
    directory = ROOT / "mihomo" / "classical"
    if not directory.exists():
        return
    for path in directory.glob("*.list"):
        if path.is_file():
            path.unlink()


def source_urls_for(output_config: dict, config: dict) -> list[str]:
    urls: list[str] = []
    for source_id in output_config.get("sources", []):
        source_config = config["sources"][source_id]
        if "urls" in source_config:
            urls.extend(source_config["urls"])
        elif source_config.get("kind") == "v2fly":
            base_url = source_config.get("base_url", V2FLY_DEFAULT_BASE_URL)
            urls.extend(v2fly_data_url(base_url, list_name) for list_name in source_config.get("lists", []))
    return urls


def write_anywhere(
    path: Path,
    output_config: dict,
    rules: list[Rule],
    skipped: dict[str, int],
    sources: list[str],
) -> None:
    body_lines = [
        f"{RULE_TYPE_TO_ARRS[rule.rule_type]}, {rule.value}"
        for rule in rules
        if rule.rule_type in RULE_TYPE_TO_ARRS
    ]
    header = [
        f"# NAME: {output_config['name']}",
        f"# DESCRIPTION: {output_config['description']}",
    ]
    if "routing" in output_config:
        header.append(f"# ROUTING: {output_config['routing']}")
    header.append(f"# COUNT: {len(body_lines)}")
    for source_url in sources:
        header.append(f"# SOURCE: {source_url}")
    for skipped_type, count in sorted(skipped.items()):
        header.append(f"# SKIPPED_{skipped_type}: {count}")
    header.append(f"name = {output_config['name']}")
    if "routing" in output_config:
        header.append(f"routing = {output_config['routing']}")
    header.append("")
    write_text(path, header + body_lines)


def write_surge_domainset(path: Path, rules: list[Rule]) -> None:
    write_text(path, domainset_rule_lines(rules))


def write_surge_non_ip(path: Path, rules: list[Rule], include_client_rules: bool = False) -> None:
    write_text(path, surge_non_ip_rule_lines(rules, include_client_rules))


def write_surge_ip(path: Path, rules: list[Rule], no_resolve: bool = True) -> None:
    write_text(path, surge_ip_rule_lines(rules, no_resolve=no_resolve))


def write_loon_domainset(path: Path, rules: list[Rule]) -> None:
    write_text(path, loon_domainset_rule_lines(rules))


def write_loon_non_ip(path: Path, rules: list[Rule], include_client_rules: bool = False) -> None:
    write_text(path, loon_non_ip_rule_lines(rules, include_client_rules))


def write_loon_ip(path: Path, rules: list[Rule], no_resolve: bool = True) -> None:
    write_text(path, surge_ip_rule_lines(rules, no_resolve=no_resolve))


def domainset_rule_lines(rules: list[Rule]) -> list[str]:
    lines = []
    for rule in rules:
        if rule.rule_type == "DOMAIN":
            lines.append(rule.value)
        elif rule.rule_type == "DOMAIN-SUFFIX":
            lines.append(f".{rule.value}")
    return lines


def mihomo_domain_lines(rules: list[Rule]) -> list[str]:
    lines = []
    for rule in rules:
        if rule.rule_type == "DOMAIN":
            lines.append(rule.value)
        elif rule.rule_type == "DOMAIN-SUFFIX":
            lines.append(f"+.{rule.value}")
        elif rule.rule_type == "DOMAIN-WILDCARD" and mihomo_supports_wildcard(rule.value):
            lines.append(rule.value)
    return lines


def mihomo_supports_wildcard(value: str) -> bool:
    return all(label == "*" for label in value.split(".") if "*" in label)


def mihomo_classical_lines(rules: list[Rule], include_process_rules: bool = False) -> list[str]:
    lines = [f"DOMAIN-KEYWORD,{rule.value}" for rule in rules if rule.rule_type == "DOMAIN-KEYWORD"]
    lines += [
        f"DOMAIN-REGEX,{wildcard_to_domain_regex(rule.value)}"
        for rule in rules
        if rule.rule_type == "DOMAIN-WILDCARD" and not mihomo_supports_wildcard(rule.value)
    ]
    lines += [f"DOMAIN-REGEX,{rule.value}" for rule in rules if rule.rule_type == "DOMAIN-REGEX"]
    if include_process_rules:
        lines += [f"PROCESS-NAME,{rule.value}" for rule in rules if rule.rule_type == "PROCESS-NAME"]
        lines += [f"PROCESS-PATH-REGEX,{rule.value}" for rule in rules if rule.rule_type == "PROCESS-PATH-REGEX"]
    return lines


def domain_rule_lines(rules: list[Rule], include_process_rules: bool = False) -> list[str]:
    allowed = {"DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD", "DOMAIN-WILDCARD", "DOMAIN-REGEX"}
    if include_process_rules:
        allowed.update({"PROCESS-NAME", "PROCESS-PATH-REGEX"})
    return [f"{rule.rule_type},{rule.value}" for rule in rules if rule.rule_type in allowed]


def loon_domainset_rule_lines(rules: list[Rule]) -> list[str]:
    return [
        f"{rule.rule_type},{rule.value}"
        for rule in rules
        if rule.rule_type in {"DOMAIN", "DOMAIN-SUFFIX"}
    ]


def loon_non_ip_rule_lines(rules: list[Rule], include_client_rules: bool) -> list[str]:
    rule_types = {"DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD", "URL-REGEX"}
    if include_client_rules:
        rule_types.add("USER-AGENT")
    return [
        f"{rule.rule_type},{rule.value}"
        for rule in rules
        if rule.rule_type in rule_types
    ]


def surge_non_ip_rule_lines(rules: list[Rule], include_client_rules: bool) -> list[str]:
    rule_types = {"DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD", "DOMAIN-WILDCARD", "URL-REGEX"}
    if include_client_rules:
        rule_types.update({"USER-AGENT", "PROCESS-NAME"})
    return [
        f"{rule.rule_type},{rule.value}"
        for rule in rules
        if rule.rule_type in rule_types
    ]


def ip_rule_lines(rules: list[Rule]) -> list[str]:
    return [
        rule.value
        for rule in rules
        if rule.rule_type in {"IP-CIDR", "IP-CIDR6"}
    ]


def surge_ip_rule_lines(rules: list[Rule], no_resolve: bool = True) -> list[str]:
    suffix = ",no-resolve" if no_resolve else ""
    return [
        f"{rule.rule_type},{rule.value}{suffix}"
        for rule in rules
        if rule.rule_type in {"IP-CIDR", "IP-CIDR6"}
    ]


def write_mihomo_mrs(path: Path, plain_path: Path, behavior: str) -> None:
    if not plain_path.read_text(encoding="utf-8").strip():
        relative_path = plain_path.relative_to(ROOT)
        raise ValueError(f"{relative_path} has no domain rules for Mihomo MRS")

    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["mihomo", "convert-ruleset", behavior, "text", str(plain_path), str(path)],
        cwd=ROOT,
        check=True,
    )


def write_mihomo_domain_mrs(path: Path, rules: list[Rule]) -> None:
    lines = mihomo_domain_lines(rules)
    if not lines:
        relative_path = path.relative_to(ROOT)
        raise ValueError(f"{relative_path} has no domain rules for Mihomo MRS")

    path.parent.mkdir(parents=True, exist_ok=True)
    src_path = path.with_name(path.name + ".src.txt")
    write_text(src_path, lines)
    try:
        result = subprocess.run(
            ["mihomo", "convert-ruleset", "domain", "text", str(src_path), str(path)],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        )
    finally:
        src_path.unlink(missing_ok=True)
    if "skip invalid domain" in result.stderr:
        relative_path = path.relative_to(ROOT)
        raise ValueError(f"{relative_path}: mihomo skipped rules:\n{result.stderr}")


def wildcard_to_domain_regex(value: str) -> str:
    return "^" + re.escape(value).replace("\\*", ".*").replace("\\?", ".") + "$"


def sing_box_rule_set(rules: list[Rule], include_process_rules: bool = False) -> dict:
    domain: list[str] = []
    domain_suffix: list[str] = []
    domain_keyword: list[str] = []
    domain_regex: list[str] = []
    ip_cidr: list[str] = []
    process_name: list[str] = []
    process_path_regex: list[str] = []
    for rule in rules:
        if rule.rule_type == "DOMAIN":
            domain.append(rule.value)
        elif rule.rule_type == "DOMAIN-SUFFIX":
            domain_suffix.append(rule.value)
        elif rule.rule_type == "DOMAIN-KEYWORD":
            domain_keyword.append(rule.value)
        elif rule.rule_type == "DOMAIN-WILDCARD":
            domain_regex.append(wildcard_to_domain_regex(rule.value))
        elif rule.rule_type == "DOMAIN-REGEX":
            if rule.value not in domain_regex:
                domain_regex.append(rule.value)
        elif rule.rule_type in {"IP-CIDR", "IP-CIDR6"}:
            ip_cidr.append(rule.value)
        elif include_process_rules and rule.rule_type == "PROCESS-NAME":
            process_name.append(rule.value)
        elif include_process_rules and rule.rule_type == "PROCESS-PATH-REGEX":
            process_path_regex.append(rule.value)

    rule_objects: list[dict[str, list[str]]] = []
    rule_object: dict[str, list[str]] = {}
    if domain:
        rule_object["domain"] = domain
    if domain_suffix:
        rule_object["domain_suffix"] = domain_suffix
    if domain_keyword:
        rule_object["domain_keyword"] = domain_keyword
    if domain_regex:
        rule_object["domain_regex"] = domain_regex
    if ip_cidr:
        rule_object["ip_cidr"] = ip_cidr
    if rule_object:
        rule_objects.append(rule_object)
    if process_name:
        rule_objects.append({"process_name": process_name})
    if process_path_regex:
        rule_objects.append({"process_path_regex": process_path_regex})

    return {"version": 3, "rules": rule_objects}


def write_sing_box_srs(path: Path, rules: list[Rule], include_process_rules: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".json", delete=False) as temp:
        json.dump(sing_box_rule_set(rules, include_process_rules), temp, ensure_ascii=False, indent=2)
        temp.write("\n")
        temp_path = Path(temp.name)
    try:
        subprocess.run(
            ["sing-box", "rule-set", "compile", str(temp_path), "-o", str(path)],
            cwd=ROOT,
            check=True,
        )
    finally:
        temp_path.unlink(missing_ok=True)


def write_plain_domainset(path: Path, rules: list[Rule]) -> None:
    write_text(path, domain_rule_lines(rules))


def write_plain_non_ip(path: Path, rules: list[Rule], include_process_rules: bool = False) -> None:
    write_text(path, domain_rule_lines(rules, include_process_rules))


def write_plain_ip(path: Path, rules: list[Rule]) -> None:
    write_text(path, ip_rule_lines(rules))


def artifact_rules(
    artifact_id: str,
    artifact_config: dict,
    config: dict,
    source_rules: dict[str, list[Rule]],
    built_outputs: dict[str, list[Rule]],
) -> list[Rule]:
    source_marker_domains = set(config.get("source_marker_domains", []))
    source_ids = artifact_config["sources"] if "sources" in artifact_config else [artifact_config["source"]]
    rules: list[Rule] = []
    seen: set[tuple[str, str]] = set()

    for source_id in source_ids:
        if source_id in built_outputs:
            source = built_outputs[source_id]
        elif source_id in source_rules:
            source = source_rules[source_id]
        else:
            raise KeyError(f"{artifact_id} uses unknown artifact source: {source_id}")
        for rule in source:
            if rule.key not in seen:
                rules.append(rule)
                seen.add(rule.key)

    rules = apply_rule_overrides(rules, artifact_config, source_marker_domains)
    for listed_id in artifact_config.get("exclude_listed_by", []):
        if listed_id in built_outputs:
            listed = built_outputs[listed_id]
        elif listed_id in source_rules:
            listed = source_rules[listed_id]
        else:
            raise KeyError(f"{artifact_id} excludes rules listed by an unknown source/output: {listed_id}")
        rules = drop_listed_rules(rules, listed)

    rules = collapse_ip_rules(remove_redundant_domain_rules(rules))
    if artifact_id == "china-ip":
        validate_china_ip_disjoint(rules)
    if not rules:
        rules = [Rule("DOMAIN", f"{artifact_id}.invalid")]
    return rules


def surge_always_real_ip_patterns(rules: list[Rule], extra_patterns: Iterable[str] = ()) -> list[str]:
    patterns: list[str] = []
    seen: set[str] = set()

    def add(item: str) -> None:
        cleaned = item.strip()
        if cleaned and cleaned not in seen:
            patterns.append(cleaned)
            seen.add(cleaned)

    for item in extra_patterns:
        add(item)
    for rule in rules:
        if rule.rule_type == "DOMAIN":
            add(rule.value)
        elif rule.rule_type == "DOMAIN-SUFFIX":
            add(rule.value)
            add(f"*.{rule.value}")
        elif rule.rule_type == "DOMAIN-WILDCARD":
            add(rule.value)
        elif rule.rule_type == "DOMAIN-REGEX" and rule.value == r"^stun\.":
            add("stun.*")
    return patterns


def write_surge_modules(
    config: dict,
    source_rules: dict[str, list[Rule]],
    built_outputs: dict[str, list[Rule]],
) -> None:
    for module_id, module_config in config.get("surge_modules", {}).items():
        path = ROOT / module_config["path"]
        kind = module_config["kind"]
        header = [
            f"#!name={module_config['name']}",
            f"#!desc={module_config['description']}",
            "",
        ]
        if kind == "always-real-ip":
            rules = artifact_rules(module_id, module_config, config, source_rules, built_outputs)
            patterns = surge_always_real_ip_patterns(rules, module_config.get("extra_patterns", []))
            lines = header + [
                "[General]",
                f"always-real-ip = %APPEND% {', '.join(patterns)}",
            ]
            write_text(path, lines)
        elif kind == "local-dns-mapping":
            lines = header + ["[Host]"]
            lines.extend(module_config.get("hosts", []))
            for entry in module_config.get("domainsets", []):
                lines.append(f"DOMAIN-SET:{entry['url']} = server:{entry['server']}")
            write_text(path, lines)
        else:
            raise ValueError(f"unknown surge module kind: {kind}")


def write_generated_outputs(
    config: dict,
    source_rules: dict[str, list[Rule]],
    source_skipped: dict[str, dict[str, int]],
) -> dict[str, list[Rule]]:
    source_marker_domains = set(config.get("source_marker_domains", []))
    built_outputs: dict[str, list[Rule]] = {}
    skipped_outputs: dict[str, dict[str, int]] = {}
    clean_mihomo_classical()

    def artifact_clients(artifact_config: dict) -> set[str]:
        return set(artifact_config.get("clients", ["surge", "mihomo", "sing-box", "loon"]))

    for output_id, output_config in config["outputs"].items():
        rules, skipped = collect_output_rules(
            output_id, output_config, source_rules, source_skipped, source_marker_domains, built_outputs
        )
        built_outputs[output_id] = rules
        skipped_outputs[output_id] = skipped
        if "anywhere" in output_config.get("targets", {}):
            write_anywhere(
                ROOT / output_config["targets"]["anywhere"],
                output_config,
                rules,
                skipped,
                source_urls_for(output_config, config),
            )

    for name, artifact_config in config["artifacts"]["domainset"].items():
        rules = artifact_rules(name, artifact_config, config, source_rules, built_outputs)
        clients = artifact_clients(artifact_config)
        plain_path = ROOT / "plain" / "domainset" / f"{name}.txt"
        write_plain_domainset(plain_path, rules)
        if "surge" in clients:
            write_surge_domainset(ROOT / "surge" / "domainset" / f"{name}.conf", rules)
        if "loon" in clients:
            write_loon_domainset(ROOT / "loon" / "domainset" / f"{name}.list", rules)
        if "mihomo" in clients:
            write_mihomo_domain_mrs(ROOT / "mihomo" / "domainset" / f"{name}.mrs", rules)
        if "sing-box" in clients:
            write_sing_box_srs(ROOT / "sing-box" / "domainset" / f"{name}.srs", rules)

    for name, artifact_config in config["artifacts"]["non-ip"].items():
        rules = artifact_rules(name, artifact_config, config, source_rules, built_outputs)
        clients = artifact_clients(artifact_config)
        include_process = artifact_config.get("process-rules", False)
        plain_path = ROOT / "plain" / "non-ip" / f"{name}.txt"
        write_plain_non_ip(plain_path, rules, include_process)
        if "surge" in clients:
            write_surge_non_ip(
                ROOT / "surge" / "non-ip" / f"{name}.conf",
                rules,
                artifact_config.get("surge-client-rules", False),
            )
        if "loon" in clients:
            write_loon_non_ip(
                ROOT / "loon" / "non-ip" / f"{name}.list",
                rules,
                artifact_config.get("surge-client-rules", False),
            )
        if "mihomo" in clients:
            if artifact_config.get("mihomo-domain", True):
                write_mihomo_domain_mrs(ROOT / "mihomo" / "non-ip" / f"{name}.mrs", rules)
            if artifact_config.get("mihomo-classical", True):
                classical_lines = mihomo_classical_lines(rules, include_process)
                if classical_lines:
                    write_text(ROOT / "mihomo" / "classical" / f"{name}.list", classical_lines)
        if "sing-box" in clients:
            srs_path = ROOT / "sing-box" / "non-ip" / f"{name}.srs"
            write_sing_box_srs(srs_path, rules, include_process)
            for extra_rel in artifact_config.get("extra_sing_box_paths", []):
                extra_path = ROOT / extra_rel
                extra_path.parent.mkdir(parents=True, exist_ok=True)
                extra_path.write_bytes(srs_path.read_bytes())

    for name, artifact_config in config["artifacts"].get("ip", {}).items():
        rules = artifact_rules(name, artifact_config, config, source_rules, built_outputs)
        clients = artifact_clients(artifact_config)
        no_resolve = artifact_config.get("no-resolve", True)
        plain_path = ROOT / "plain" / "ip" / f"{name}.txt"
        write_plain_ip(plain_path, rules)
        if "surge" in clients:
            write_surge_ip(ROOT / "surge" / "ip" / f"{name}.conf", rules, no_resolve=no_resolve)
        if "loon" in clients:
            write_loon_ip(ROOT / "loon" / "ip" / f"{name}.list", rules, no_resolve=no_resolve)
        if "mihomo" in clients:
            write_mihomo_mrs(ROOT / "mihomo" / "ip" / f"{name}.mrs", plain_path, "ipcidr")
        if "sing-box" in clients:
            write_sing_box_srs(ROOT / "sing-box" / "ip" / f"{name}.srs", rules)

    write_surge_modules(config, source_rules, built_outputs)
    return built_outputs


def sync_sing_box_mirrors(config: dict) -> None:
    mirrors = config.get("sing_box_mirrors", {})
    if not mirrors:
        return
    validated: dict[Path, bytes] = {}
    with tempfile.TemporaryDirectory(prefix="sing-box-mirrors-") as directory:
        candidate = Path(directory) / "rules.srs"
        decoded = Path(directory) / "rules.json"
        for target, source in mirrors.items():
            path = root_path(source["path"])
            if path.is_file():
                data = path.read_bytes()
            elif REQUIRE_LOCAL_SOURCES:
                raise FileNotFoundError(f"{target} requires local source: {source['path']}")
            else:
                request = urllib.request.Request(
                    source["url"], headers={"User-Agent": "AlexKris-rules-builder/1.0"}
                )
                with urllib.request.urlopen(request, timeout=30) as response:
                    data = response.read()
            candidate.write_bytes(data)
            subprocess.run(
                ["sing-box", "rule-set", "decompile", str(candidate), "-o", str(decoded)],
                check=True,
                capture_output=True,
                text=True,
            )
            if not json.loads(decoded.read_text(encoding="utf-8")).get("rules"):
                raise ValueError(f"empty mirrored rule set: {target}")
            validated[ROOT / "sing-box" / target] = data

    for path, data in validated.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        print(f"{path.relative_to(ROOT)}: mirrored {len(data)} bytes")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=CONFIG_PATH)
    args = parser.parse_args()

    config = read_config(args.config)
    sync_sing_box_mirrors(config)
    source_rules, source_skipped = load_source_rules(config)
    built_outputs = write_generated_outputs(config, source_rules, source_skipped)
    for output_id, rules in built_outputs.items():
        print(f"{output_id}: {len(rules)} rules")
    return 0


if __name__ == "__main__":
    sys.exit(main())
