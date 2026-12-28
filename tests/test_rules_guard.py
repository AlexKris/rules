from __future__ import annotations

import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_rules_guard as guard  # noqa: E402


class RulesGuardTests(unittest.TestCase):
    def test_empty_or_disappeared_set_fails(self) -> None:
        baseline = {"non-ip/ai": ["DOMAIN-SUFFIX,openai.com"], "ip/china-ip": ["223.5.5.0/24"]}
        self.assertTrue(guard.check_shrink(baseline, {"non-ip/ai": []}))
        self.assertTrue(guard.check_shrink(baseline, {"non-ip/ai": ["DOMAIN-SUFFIX,openai.com"]}))

    def test_min_count_floor_fails_when_below_minimum(self) -> None:
        current = {"non-ip/cn-domain": ["DOMAIN-SUFFIX,cn"] * 10}
        failures = guard.check_shrink({}, current, min_counts={"non-ip/cn-domain": 100})
        self.assertEqual(1, len(failures))
        self.assertIn("below minimum floor", failures[0])

    def test_large_uncovered_domain_shrink_fails(self) -> None:
        baseline = {"non-ip/cn-domain": [f"DOMAIN-SUFFIX,site{i}.com" for i in range(20)]}
        current = {"non-ip/cn-domain": [f"DOMAIN-SUFFIX,site{i}.com" for i in range(5)]}
        failures = guard.check_shrink(baseline, current, threshold=0.15, max_uncovered=10)
        self.assertEqual(len(failures), 1)
        self.assertIn("non-ip/cn-domain", failures[0])

    def test_shrink_absorbed_by_parent_suffix_or_sibling_direct_set_passes(self) -> None:
        baseline = {
            "non-ip/direct-extra": [f"DOMAIN,sub{i}.example.cn" for i in range(15)]
            + ["DOMAIN-SUFFIX,kept.org"],
            "non-ip/cn-domain": ["DOMAIN-SUFFIX,cn"],
        }
        current = {
            "non-ip/direct-extra": ["DOMAIN-SUFFIX,kept.org"],
            "non-ip/cn-domain": ["DOMAIN-SUFFIX,cn"],
        }
        self.assertEqual([], guard.check_shrink(baseline, current, threshold=0.15, max_uncovered=10))

    def test_ip_shrink_absorbed_by_supernet_passes_but_real_drop_fails(self) -> None:
        baseline = {"ip/china-ip": [f"10.0.{i}.0/24" for i in range(16)]}
        merged = {"ip/china-ip": ["10.0.0.0/20"]}
        dropped = {"ip/china-ip": ["10.0.0.0/24"]}
        self.assertEqual([], guard.check_shrink(baseline, merged, threshold=0.15, max_uncovered=10))
        self.assertEqual(1, len(guard.check_shrink(baseline, dropped, threshold=0.15, max_uncovered=10)))


if __name__ == "__main__":
    unittest.main()
