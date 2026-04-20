import os
import subprocess
import unittest
from unittest.mock import patch

from src.tools.mythril_runner import run_mythril


def _completed(stdout: str = "", stderr: str = "", returncode: int = 0) -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr=stderr)


class MythrilRunnerTests(unittest.TestCase):
    def test_run_mythril_uses_fast_scan_params(self):
        sol_files = [{"path": "contracts/A.sol", "content": "pragma solidity ^0.8.20; contract A {}"}]

        with patch("src.tools.mythril_runner.subprocess.run") as mock_run:
            mock_run.side_effect = [
                _completed(stdout="Mythril version 0.24.8"),
                _completed(stdout='{"issues": []}'),
            ]

            result = run_mythril(
                sol_files,
                timeout=77,
                execution_timeout=33,
                max_transactions=2,
                max_workers=1,
            )

        self.assertEqual(result["status"], "ok")
        analyze_call = mock_run.call_args_list[1]
        cmd = analyze_call.args[0]
        self.assertEqual(
            cmd,
            [
                "myth", "analyze", "contracts/A.sol",
                "-o", "json",
                "--execution-timeout", "33",
                "-t", "2",
                "--solv", "0.8.20",
            ],
        )
        self.assertEqual(analyze_call.kwargs["timeout"], 77)
        self.assertTrue(analyze_call.kwargs["text"])

    def test_run_mythril_reads_env_defaults(self):
        sol_files = [{"path": "contracts/B.sol", "content": "contract B {}"}]

        with patch.dict(
            os.environ,
            {
                "MYTHRIL_TIMEOUT": "65",
                "MYTHRIL_EXECUTION_TIMEOUT": "21",
                "MYTHRIL_MAX_TRANSACTIONS": "1",
            },
            clear=False,
        ):
            with patch("src.tools.mythril_runner.subprocess.run") as mock_run:
                mock_run.side_effect = [
                    _completed(stdout="Mythril version 0.24.8"),
                    _completed(stdout='{"issues": []}'),
                ]

                run_mythril(sol_files, max_workers=1)

        analyze_call = mock_run.call_args_list[1]
        cmd = analyze_call.args[0]
        self.assertIn("--execution-timeout", cmd)
        self.assertEqual(cmd[cmd.index("--execution-timeout") + 1], "21")
        self.assertEqual(cmd[cmd.index("-t") + 1], "1")
        self.assertEqual(analyze_call.kwargs["timeout"], 65)

    def test_run_mythril_returns_error_when_version_check_fails(self):
        sol_files = [{"path": "contracts/C.sol", "content": "contract C {}"}]

        with patch("src.tools.mythril_runner.subprocess.run") as mock_run:
            mock_run.return_value = _completed(
                stdout="",
                stderr="ModuleNotFoundError: No module named 'pkg_resources'",
                returncode=1,
            )

            result = run_mythril(sol_files, max_workers=1)

        self.assertEqual(result["status"], "error")
        self.assertIn("myth version failed", result["errors"][0])
