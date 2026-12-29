#!/usr/bin/env python3
"""Shrink guard, minimum-floor sanity check, and overlap/redundancy audit for generated rule sets."""

from __future__ import annotations

import argparse
import ipaddress
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PLAIN_ROOT = ROOT / "plain"
DEFAULT_THRESHOLD = 0.15
DEFAULT_MAX_UNCOVERED = 10

MIN_RULE_COUNTS: dict[str, int] = {
    "domainset/speedtest": 2000,
    "non-ip/ai": 150,
    "non-ip/crypto": 150,
    "non-ip/paypal": 150,
    "non-ip/stream-jp": 40,
    "non-ip/nsfw": 4000,
    "non-ip/stream": 250,
    "non-ip/download": 1500,
    "non-ip/cdn": 3500,
    "non-ip/google": 500,
    "non-ip/direct-process": 30,
    "domainset/cn-domain": 5500,
    "non-ip/cn-domain": 5500,
    "domainset/cn-domain-full": 80000,
    "non-ip/cn-domain-full": 80000,
    "domainset/global": 15000,
    "non-ip/global": 15000,
    "ip/china-ip": 3000,
}

POLICY_GROUPS: dict[str, tuple[str, ...]] = {
    "direct": (
        "non-ip/direct-extra",
        "non-ip/apple",
        "non-ip/direct",
        "non-ip/cn-domain",
    ),
    "download": (
        "domainset/game-download",
        "domainset/download",
        "non-ip/download",
    ),
    "cdn": (
        "domainset/cdn",
        "non-ip/cdn",
    ),
    "stream": (
        "non-ip/stream",
        "non-ip/stream-hk",
        "non-ip/stream-tw",
        "non-ip/stream-jp",
        "non-ip/stream-us",
        "non-ip/stream-kr",
        "non-ip/stream-eu",
    ),
}

PROXY_AUDIT_SETS = (
    "domainset/speedtest",
    "non-ip/ai",
    "non-ip/crypto",
    "non-ip/paypal",
    "non-ip/stream-jp",
    "non-ip/nsfw",
    "non-ip/stream",
    "non-ip/telegram",
    "non-ip/apple-proxy",
    "non-ip/download",
    "non-ip/cdn",
    "non-ip/google",
    "non-ip/global",
)

DIRECT_AUDIT_SETS = (
    "non-ip/apple",
    "non-ip/direct",
    "non-ip/cn-domain",
    "non-ip/cn-domain-full",
)


def parse_plain_domain_lines(lines: list[str]) -> tuple[set[str], set[str], set[str]]:
    exact: set[str] = set()
    suffix: set[str] = set()
    other: set[str] = set()
    for raw in lines:
        line = raw.strip()
        if not line or "," not in line:
            continue
        rule_type, value = line.split(",", 1)
        if rule_type == "DOMAIN":
            exact.add(value)
        elif rule_type == "DOMAIN-SUFFIX":
            suffix.add(value)
        else:
            other.add(line)
    return exact, suffix, other


def domain_covered(domain: str, exact: set[str], suffix: set[str], is_suffix: bool = False) -> bool:
    if not is_suffix and domain in exact:
        return True
    if domain in suffix:
        return True
    labels = domain.split(".")
    return any(".".join(labels[i:]) in suffix for i in range(1, len(labels)))


def load_plain_from_disk(plain_root: Path) -> dict[str, list[str]]:
    result: dict[str, list[str]] = {}
    for path in sorted(plain_root.rglob("*.txt")):
        rel = path.relative_to(plain_root).with_suffix("").as_posix()
        result[rel] = [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return result


def load_plain_from_git(repo_root: Path, ref: str) -> dict[str, list[str]]:
    listed = subprocess.run(
        ["git", "ls-tree", "-r", "--name-only", ref, "plain"],
        cwd=repo_root,
        check=True,
        capture_output=True,
        text=True,
    )
    result: dict[str, list[str]] = {}
    for rel_path in sorted(listed.stdout.splitlines()):
        if not rel_path.endswith(".txt"):
            continue
        shown = subprocess.run(
            ["git", "show", f"{ref}:{rel_path}"],
            cwd=repo_root,
            check=True,
            capture_output=True,
            text=True,
        )
        key = Path(rel_path).relative_to("plain").with_suffix("").as_posix()
        result[key] = [line.strip() for line in shown.stdout.splitlines() if line.strip()]
    return result


def sibling_sets_for(name: str) -> tuple[str, ...]:
    for members in POLICY_GROUPS.values():
        if name in members:
            return members
    return (name,)


def uncovered_domain_losses(
    name: str,
    baseline_lines: list[str],
    current_sets: dict[str, list[str]],
) -> list[str]:
    base_exact, base_suffix, base_other = parse_plain_domain_lines(baseline_lines)
    cur_exact: set[str] = set()
    cur_suffix: set[str] = set()
    cur_other: set[str] = set()
    for sibling in sibling_sets_for(name):
        ex, sf, ot = parse_plain_domain_lines(current_sets.get(sibling, []))
        cur_exact |= ex
        cur_suffix |= sf
        cur_other |= ot

    uncovered: list[str] = []
    for domain in sorted(base_exact):
        if not domain_covered(domain, cur_exact, cur_suffix, is_suffix=False):
            uncovered.append(f"DOMAIN,{domain}")
    for domain in sorted(base_suffix):
        if not domain_covered(domain, cur_exact, cur_suffix, is_suffix=True):
            uncovered.append(f"DOMAIN-SUFFIX,{domain}")
    for line in sorted(base_other - cur_other):
        uncovered.append(line)
    return uncovered


def uncovered_ip_losses(baseline_lines: list[str], current_lines: list[str]) -> list[str]:
    current_nets = [ipaddress.ip_network(line, strict=False) for line in current_lines]
    by_version = {
        4: [net for net in current_nets if net.version == 4],
        6: [net for net in current_nets if net.version == 6],
    }
    uncovered: list[str] = []
    for line in baseline_lines:
        net = ipaddress.ip_network(line, strict=False)
        if not any(net.subnet_of(cur) for cur in by_version[net.version]):
            uncovered.append(line)
    return uncovered


def check_min_counts(
    current: dict[str, list[str]],
    min_counts: dict[str, int] = MIN_RULE_COUNTS,
) -> list[str]:
    failures: list[str] = []
    for name, min_required in sorted(min_counts.items()):
        if name not in current:
            failures.append(f"{name}: required rule set missing (minimum {min_required})")
            continue
        actual = len(current[name])
        if actual < min_required:
            failures.append(f"{name}: has {actual} rules, below minimum floor {min_required}")
    return failures


def check_shrink(
    baseline: dict[str, list[str]],
    current: dict[str, list[str]],
    threshold: float = DEFAULT_THRESHOLD,
    max_uncovered: int = DEFAULT_MAX_UNCOVERED,
    min_counts: dict[str, int] | None = None,
) -> list[str]:
    failures: list[str] = []
    if not current:
        return ["no plain rule sets found"]

    for name, lines in sorted(current.items()):
        if not lines:
            failures.append(f"{name}: rule set is empty")

    if min_counts is not None:
        failures.extend(check_min_counts(current, min_counts))

    for name, base_lines in sorted(baseline.items()):
        if name not in current:
            failures.append(f"{name}: rule set disappeared (baseline had {len(base_lines)} rules)")
            continue
        cur_lines = current[name]
        base_count, cur_count = len(base_lines), len(cur_lines)
        if base_count == 0 or cur_count >= base_count:
            continue
        shrink_ratio = (base_count - cur_count) / base_count
        if name.startswith("ip/"):
            uncovered = uncovered_ip_losses(base_lines, cur_lines)
        else:
            uncovered = uncovered_domain_losses(name, base_lines, current)
        if shrink_ratio > threshold and len(uncovered) > max_uncovered:
            sample = ", ".join(uncovered[:10])
            failures.append(
                f"{name}: shrank {base_count} -> {cur_count} "
                f"(-{shrink_ratio:.1%}, {len(uncovered)} uncovered lost; sample: {sample})"
            )
    return failures


def audit_rules(current: dict[str, list[str]]) -> list[str]:
    parsed = {
        name: parse_plain_domain_lines(lines)
        for name, lines in current.items()
        if not name.startswith("ip/")
    }
    lines: list[str] = []

    if "non-ip/direct-extra" in parsed:
        de_exact, de_suffix, _ = parsed["non-ip/direct-extra"]
        carve_out, redundant, unique = [], [], []
        for domain, is_suffix in sorted(
            [(d, False) for d in de_exact] + [(d, True) for d in de_suffix]
        ):
            proxy_hits = [
                p for p in PROXY_AUDIT_SETS
                if p in parsed and domain_covered(domain, parsed[p][0], parsed[p][1], is_suffix=is_suffix)
            ]
            direct_hits = [
                d for d in DIRECT_AUDIT_SETS
                if d in parsed and domain_covered(domain, parsed[d][0], parsed[d][1], is_suffix=is_suffix)
            ]
            if proxy_hits:
                carve_out.append(domain)
            elif direct_hits:
                redundant.append(domain)
            else:
                unique.append(domain)
        lines.append(
            f"[audit] direct-extra: total={len(de_exact) + len(de_suffix)} "
            f"(carve-out={len(carve_out)}, unique={len(unique)}, covered-by-later-direct={len(redundant)})"
        )
        if redundant:
            lines.append(f"  covered-by-later-direct: {', '.join(redundant[:15])}")

    lines.append("[audit] proxy-vs-direct overlaps:")
    for proxy_set in PROXY_AUDIT_SETS:
        if proxy_set not in parsed:
            continue
        pe, ps, _ = parsed[proxy_set]
        for direct_set in DIRECT_AUDIT_SETS:
            if direct_set not in parsed:
                continue
            de, ds, _ = parsed[direct_set]
            overlaps = sorted(
                d for d in (pe | ps) if domain_covered(d, de, ds, is_suffix=(d in ps and d not in pe))
            )
            if overlaps:
                sample = ", ".join(overlaps[:8])
                lines.append(f"  {proxy_set} ∩ {direct_set}: {len(overlaps)} ({sample})")
    return lines


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-shrink", action="store_true")
    parser.add_argument("--audit", action="store_true")
    parser.add_argument("--baseline-ref", default="HEAD")
    parser.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD)
    parser.add_argument("--max-uncovered", type=int, default=DEFAULT_MAX_UNCOVERED)
    args = parser.parse_args()

    if not args.check_shrink and not args.audit:
        args.check_shrink = True
        args.audit = True

    current = load_plain_from_disk(PLAIN_ROOT)

    if args.audit:
        for line in audit_rules(current):
            print(line)

    if args.check_shrink:
        baseline = load_plain_from_git(ROOT, args.baseline_ref)
        failures = check_shrink(
            baseline,
            current,
            args.threshold,
            args.max_uncovered,
            min_counts=MIN_RULE_COUNTS,
        )
        if failures:
            print("check_rules_guard: shrink guard FAILED:", file=sys.stderr)
            for item in failures:
                print(f"  - {item}", file=sys.stderr)
            return 1
        print(f"check_rules_guard: shrink guard passed ({len(current)} sets vs {args.baseline_ref})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
