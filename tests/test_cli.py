from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from agent_bridge.cli import main  # noqa: E402


class CLITestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.project_root = Path(self.tempdir.name)

    def tearDown(self) -> None:
        self.tempdir.cleanup()

    def run_cli(self, *argv: str, stdin_text: str | None = None) -> tuple[int, str, str]:
        stdout = io.StringIO()
        stderr = io.StringIO()
        stdin = io.StringIO(stdin_text or "")
        original_stdin = sys.stdin
        sys.stdin = stdin
        try:
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                exit_code = main(list(argv))
        finally:
            sys.stdin = original_stdin
        return exit_code, stdout.getvalue(), stderr.getvalue()

    def initialize(self) -> None:
        exit_code, _, stderr = self.run_cli("init", str(self.project_root))
        self.assertEqual(exit_code, 0, stderr)

    def test_init_creates_config_and_prompts(self) -> None:
        exit_code, stdout, stderr = self.run_cli("init", str(self.project_root))
        self.assertEqual(exit_code, 0, stderr)
        bridge_root = self.project_root / ".agent-bridge"
        self.assertTrue((bridge_root / "config.json").exists())
        self.assertTrue((bridge_root / "README.md").exists())
        self.assertTrue((bridge_root / "prompts" / "codex.md").exists())
        self.assertTrue((bridge_root / "prompts" / "claude.md").exists())
        self.assertIn("Configured agents:", stdout)

    def test_agents_and_prompt_path(self) -> None:
        self.initialize()
        exit_code, stdout, stderr = self.run_cli("agents", "--root", str(self.project_root))
        self.assertEqual(exit_code, 0, stderr)
        self.assertIn("codex", stdout)
        exit_code, stdout, stderr = self.run_cli(
            "prompt-path",
            "--root",
            str(self.project_root),
            "--agent",
            "claude",
        )
        self.assertEqual(exit_code, 0, stderr)
        self.assertTrue(stdout.strip().endswith(".agent-bridge/prompts/claude.md"))

    def test_init_with_custom_agents(self) -> None:
        exit_code, stdout, stderr = self.run_cli(
            "init",
            str(self.project_root),
            "--agent",
            "reviewer-bot",
            "--agent",
            "qa-bot",
        )
        self.assertEqual(exit_code, 0, stderr)
        self.assertIn("Configured agents: 2", stdout)

        exit_code, stdout, stderr = self.run_cli("agents", "--root", str(self.project_root))
        self.assertEqual(exit_code, 0, stderr)
        self.assertIn("reviewer-bot", stdout)
        self.assertIn("qa-bot", stdout)
        self.assertNotIn("codex", stdout)

        exit_code, stdout, stderr = self.run_cli(
            "init",
            str(self.project_root),
            "--agent",
            "deploy-bot",
        )
        self.assertEqual(exit_code, 0, stderr)

        exit_code, stdout, stderr = self.run_cli("agents", "--root", str(self.project_root))
        self.assertEqual(exit_code, 0, stderr)
        self.assertIn("deploy-bot", stdout)

    def test_send_show_ack_flow(self) -> None:
        self.initialize()
        exit_code, stdout, stderr = self.run_cli(
            "send",
            "--root",
            str(self.project_root),
            "--from",
            "codex",
            "--to",
            "claude",
            "--subject",
            "Need review",
            "--body",
            "Please inspect src/auth/login.py",
        )
        self.assertEqual(exit_code, 0, stderr)
        record_id = stdout.strip()

        exit_code, stdout, stderr = self.run_cli(
            "inbox", "--root", str(self.project_root), "--agent", "claude"
        )
        self.assertEqual(exit_code, 0, stderr)
        self.assertIn(record_id, stdout)
        self.assertIn("unread", stdout)

        exit_code, stdout, stderr = self.run_cli(
            "show", "--root", str(self.project_root), record_id
        )
        self.assertEqual(exit_code, 0, stderr)
        self.assertIn("Need review", stdout)
        self.assertIn("Please inspect src/auth/login.py", stdout)

        exit_code, stdout, stderr = self.run_cli(
            "ack", "--root", str(self.project_root), record_id, "--by", "claude"
        )
        self.assertEqual(exit_code, 0, stderr)
        self.assertIn("Acknowledged", stdout)

        exit_code, stdout, stderr = self.run_cli(
            "inbox",
            "--root",
            str(self.project_root),
            "--agent",
            "claude",
            "--include-read",
        )
        self.assertEqual(exit_code, 0, stderr)
        self.assertIn("read", stdout)

    def test_status_set_and_show(self) -> None:
        self.initialize()
        exit_code, stdout, stderr = self.run_cli(
            "status-set",
            "--root",
            str(self.project_root),
            "--agent",
            "gemini",
            "--text",
            "Reviewing test failures",
        )
        self.assertEqual(exit_code, 0, stderr)
        self.assertIn("Updated status", stdout)

        exit_code, stdout, stderr = self.run_cli(
            "status-show", "--root", str(self.project_root)
        )
        self.assertEqual(exit_code, 0, stderr)
        self.assertIn("gemini", stdout)
        self.assertIn("Reviewing test failures", stdout)

    def test_claim_release_and_overlap_protection(self) -> None:
        self.initialize()
        exit_code, stdout, stderr = self.run_cli(
            "claim",
            "--root",
            str(self.project_root),
            "--agent",
            "codex",
            "--scope",
            "src/auth/*",
            "--note",
            "Updating login flow",
        )
        self.assertEqual(exit_code, 0, stderr)
        claim_id = stdout.strip()

        exit_code, stdout, stderr = self.run_cli(
            "claim",
            "--root",
            str(self.project_root),
            "--agent",
            "claude",
            "--scope",
            "src/auth/*",
            "--note",
            "Overlapping work",
        )
        self.assertEqual(exit_code, 2)
        self.assertIn("already claimed", stderr)

        exit_code, stdout, stderr = self.run_cli(
            "claim",
            "--root",
            str(self.project_root),
            "--agent",
            "codex",
            "--scope",
            "src/auth/*",
            "--note",
            "Duplicate same-agent claim",
        )
        self.assertEqual(exit_code, 2)
        self.assertIn("already claimed", stderr)

        exit_code, stdout, stderr = self.run_cli(
            "claims", "--root", str(self.project_root)
        )
        self.assertEqual(exit_code, 0, stderr)
        self.assertIn(claim_id, stdout)
        self.assertIn("active", stdout)

        exit_code, stdout, stderr = self.run_cli(
            "release", "--root", str(self.project_root), claim_id
        )
        self.assertEqual(exit_code, 0, stderr)
        self.assertIn("Released", stdout)

        exit_code, stdout, stderr = self.run_cli(
            "claims", "--root", str(self.project_root), "--include-released"
        )
        self.assertEqual(exit_code, 0, stderr)
        self.assertIn("released", stdout)


if __name__ == "__main__":
    unittest.main()
