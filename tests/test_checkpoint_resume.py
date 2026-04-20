import unittest
from unittest.mock import patch

from main import _checkpoint_thread_id
from src.graph.nodes import (
    gas_analyze_file,
    llm_analyze_file,
    prepare_gas_analysis,
    prepare_llm_analysis,
    route_gas_progress,
    route_llm_progress,
)
from src.graph.state import initial_state


class _FakeResponse:
    def __init__(self, content: str):
        self.content = content


class _FakeLLM:
    def __init__(self, responses: list[str]):
        self._responses = list(responses)

    def invoke(self, prompt: str):
        return _FakeResponse(self._responses.pop(0))


class CheckpointResumeTests(unittest.TestCase):
    def test_checkpoint_thread_id_is_stable(self):
        tid1 = _checkpoint_thread_id(
            input_type="local",
            input_path="/tmp/A.sol",
            network="mainnet",
        )
        tid2 = _checkpoint_thread_id(
            input_type="local",
            input_path="/tmp/A.sol",
            network="mainnet",
        )
        tid3 = _checkpoint_thread_id(
            input_type="onchain",
            input_path="0xABCDEF",
            network="mainnet",
        )
        tid4 = _checkpoint_thread_id(
            input_type="onchain",
            input_path="0xabcdef",
            network="mainnet",
        )

        self.assertEqual(tid1, tid2)
        self.assertEqual(tid3, tid4)
        self.assertNotEqual(tid1, tid3)

    def test_prepare_llm_analysis_uses_completed_file_count(self):
        state = initial_state("/tmp/project", "local")
        state["sol_files"] = [
            {"path": "/tmp/A.sol", "content": "contract A {}", "size_bytes": 10},
            {"path": "/tmp/B.sol", "content": "contract B {}", "size_bytes": 10},
        ]
        state["file_analyses"] = [{"file": "/tmp/A.sol", "analysis": {"overall_risk": "Low"}}]

        result = prepare_llm_analysis(state)

        self.assertEqual(result["analysis_order"], ["/tmp/A.sol", "/tmp/B.sol"])
        self.assertEqual(result["current_file_index"], 1)
        self.assertEqual(route_llm_progress(result), "llm_analyze_file")

    def test_llm_analyze_file_advances_one_file(self):
        state = initial_state("/tmp/project", "local")
        state["sol_files"] = [
            {"path": "/tmp/A.sol", "content": "contract A {}", "size_bytes": 10},
            {"path": "/tmp/B.sol", "content": "contract B {}", "size_bytes": 10},
        ]
        state["analysis_order"] = ["/tmp/A.sol", "/tmp/B.sol"]
        state["current_file_index"] = 0
        state["slither_results"] = {"status": "ok", "issues": [], "raw": {}, "errors": []}
        state["mythril_results"] = {"status": "ok", "issues": [], "raw": {}, "errors": []}
        state["solhint_results"] = {"status": "ok", "issues": [], "raw": {}, "errors": []}

        fake_json = (
            '{"overall_risk":"Low","summary":"ok",'
            '"confirmed_findings":[],"additional_findings":[],"false_positives":[]}'
        )
        with patch("src.graph.nodes.llm_nodes._build_llm", return_value=_FakeLLM([fake_json])):
            result = llm_analyze_file(state)

        self.assertEqual(result["current_file_index"], 1)
        self.assertEqual(len(result["file_analyses"]), 1)
        self.assertEqual(result["file_analyses"][0]["file"], "/tmp/A.sol")
        self.assertEqual(route_llm_progress(result | {"analysis_order": state["analysis_order"]}), "llm_analyze_file")

    def test_prepare_gas_analysis_resumes_from_partial_progress(self):
        state = initial_state("/tmp/project", "local")
        state["sol_files"] = [
            {"path": "/tmp/A.sol", "content": "contract A {}", "size_bytes": 10},
            {"path": "/tmp/B.sol", "content": "contract B {}", "size_bytes": 10},
        ]
        state["analysis_order"] = ["/tmp/A.sol", "/tmp/B.sol"]
        state["gas_analysis"] = {
            "optimizations": [{"id": "GAS-1", "file": "/tmp/A.sol"}],
            "files_analyzed": 1,
            "estimated_total_saving": "Found 1 optimization opportunity(ies)",
        }

        result = prepare_gas_analysis(state)

        self.assertEqual(result["current_file_index"], 1)
        self.assertEqual(route_gas_progress(result), "gas_analyze_file")

    def test_gas_analyze_file_advances_one_file(self):
        state = initial_state("/tmp/project", "local")
        state["sol_files"] = [
            {"path": "/tmp/A.sol", "content": "contract A {}", "size_bytes": 10},
            {"path": "/tmp/B.sol", "content": "contract B {}", "size_bytes": 10},
        ]
        state["analysis_order"] = ["/tmp/A.sol", "/tmp/B.sol"]
        state["current_file_index"] = 1
        state["gas_analysis"] = {
            "optimizations": [{"id": "GAS-1", "file": "/tmp/A.sol"}],
            "files_analyzed": 1,
            "estimated_total_saving": "Found 1 optimization opportunity(ies)",
        }

        fake_json = '{"optimizations":[{"id":"GAS-2","title":"Cache length","priority":"Low"}]}'
        with patch("src.graph.nodes.gas_nodes._build_llm", return_value=_FakeLLM([fake_json])):
            result = gas_analyze_file(state)

        self.assertEqual(result["current_file_index"], 2)
        self.assertEqual(result["gas_analysis"]["files_analyzed"], 2)
        self.assertEqual(len(result["gas_analysis"]["optimizations"]), 2)
        self.assertEqual(
            route_gas_progress(result | {"analysis_order": state["analysis_order"]}),
            "generate_report",
        )


if __name__ == "__main__":
    unittest.main()
