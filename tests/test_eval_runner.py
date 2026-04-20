import unittest

from eval.runner import (
    _check_keywords,
    _extract_detected_keywords,
    _extract_detected_signals,
    _normalize_swc,
    _normalize_tag,
    _severity_distance,
)


class EvalRunnerTests(unittest.TestCase):
    def test_normalize_tag_maps_aliases(self):
        self.assertEqual(_normalize_tag("重入"), "reentrancy")
        self.assertEqual(_normalize_tag("tx.origin"), "tx-origin")
        self.assertEqual(_normalize_tag("business logic"), "business-logic")

    def test_normalize_swc_extracts_code(self):
        self.assertEqual(_normalize_swc("SWC-107"), "SWC-107")
        self.assertEqual(_normalize_swc("swc 104"), "SWC-104")
        self.assertEqual(_normalize_swc("none"), "")

    def test_extract_detected_signals_uses_confirmed_findings(self):
        file_analyses = [
            {
                "file": "A.sol",
                "analysis": {
                    "confirmed_findings": [
                        {
                            "category": "reentrancy",
                            "swc_id": "SWC-107",
                            "severity": "Critical",
                        },
                        {
                            "category": "business-logic",
                            "source": "manual",
                            "severity": "Low",
                        },
                    ],
                    "additional_findings": [
                        {
                            "category": "tx-origin",
                            "swc_id": "SWC-115",
                            "severity": "Medium",
                        }
                    ],
                },
            }
        ]

        signals = _extract_detected_signals(file_analyses)

        self.assertEqual(signals["tags"], {"reentrancy", "business-logic"})
        self.assertEqual(signals["swc_ids"], {"SWC-107"})
        self.assertEqual(signals["confirmed_count"], 2)
        self.assertEqual(signals["severe_confirmed_count"], 1)

    def test_extract_detected_keywords_keeps_legacy_fallback(self):
        file_analyses = [
            {
                "file": "A.sol",
                "analysis": {
                    "confirmed_findings": [
                        {"title": "重入攻击", "description": "存在 reentrancy 风险", "category": "reentrancy", "impact": ""}
                    ],
                    "additional_findings": [],
                    "summary": "检测到重入问题",
                },
            }
        ]

        combined = _extract_detected_keywords(file_analyses)
        self.assertIn("reentrancy", combined)
        self.assertEqual(_check_keywords(combined, ["reentrancy", "重入"]), ["reentrancy", "重入"])

    def test_severity_distance_allows_one_level_slack(self):
        self.assertEqual(_severity_distance("high", "critical"), 1)
        self.assertEqual(_severity_distance("medium", "low"), 1)
        self.assertEqual(_severity_distance("high", "low"), 2)


if __name__ == "__main__":
    unittest.main()
