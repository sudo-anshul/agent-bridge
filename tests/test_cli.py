from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from agent_bridge.bridge import BridgePaths, create_claim, list_claims  # noqa: E402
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

    def test_send_with_missing_body_file_returns_cli_error(self) -> None:
        self.initialize()
        missing_path = self.project_root / "missing-body.txt"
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
            "--body-file",
            str(missing_path),
        )
        self.assertEqual(exit_code, 2)
        self.assertEqual(stdout, "")
        self.assertIn("Could not read body file", stderr)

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

    def test_claim_is_race_safe_for_same_scope(self) -> None:
        self.initialize()
        paths = BridgePaths(self.project_root)
        scope = "src/auth/*"
        barrier = threading.Barrier(2)
        results: list[str] = []
        errors: list[str] = []

        def worker(agent_name: str) -> None:
            try:
                barrier.wait()
                claim_id = create_claim(paths, agent_name, scope, note=f"Claimed by {agent_name}")
                results.append(claim_id)
            except Exception as exc:  # noqa: BLE001
                errors.append(str(exc))

        threads = [
            threading.Thread(target=worker, args=("codex",)),
            threading.Thread(target=worker, args=("claude",)),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(len(results), 1)
        self.assertEqual(len(errors), 1)
        self.assertIn("already claimed", errors[0])

        claims = [claim for claim in list_claims(paths) if claim["scope"] == scope]
        self.assertEqual(len(claims), 1)
        self.assertEqual(claims[0]["status"], "active")

        lock_files = list((self.project_root / ".agent-bridge" / "claims").glob("*.lock"))
        self.assertEqual(len(lock_files), 1)

        claim_id = claims[0]["id"]
        exit_code, _, stderr = self.run_cli("release", "--root", str(self.project_root), claim_id)
        self.assertEqual(exit_code, 0, stderr)
        self.assertEqual(list((self.project_root / ".agent-bridge" / "claims").glob("*.lock")), [])

    def test_generated_bridge_readme_mentions_root_usage(self) -> None:
        self.initialize()
        readme_text = (self.project_root / ".agent-bridge" / "README.md").read_text(encoding="utf-8")
        self.assertIn("--root /path/to/project", readme_text)
        self.assertIn("auto-discover `.agent-bridge`", readme_text)

    def test_claim_records_do_not_include_lock_files(self) -> None:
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

        claim_files = sorted((self.project_root / ".agent-bridge" / "claims").glob("*.json"))
        self.assertEqual(len(claim_files), 1)
        claim_record = json.loads(claim_files[0].read_text(encoding="utf-8"))
        self.assertEqual(claim_record["id"], claim_id)
        self.assertEqual(claim_record["scope"], "src/auth/*")

        lock_files = list((self.project_root / ".agent-bridge" / "claims").glob("*.lock"))
        self.assertEqual(len(lock_files), 1)
        lock_path = lock_files[0]
        self.assertTrue(lock_path.name.endswith(".lock"))

        exit_code, _, stderr = self.run_cli("release", "--root", str(self.project_root), claim_id)
        self.assertEqual(exit_code, 0, stderr)

        released_record = json.loads(claim_files[0].read_text(encoding="utf-8"))
        self.assertEqual(released_record["status"], "released")
        self.assertIsNotNone(released_record["released_at"])
        self.assertFalse(os.path.exists(lock_path))
        self.assertEqual(list((self.project_root / ".agent-bridge" / "claims").glob("*.lock")), [])

    def test_distinct_scopes_do_not_collide_on_lock_name(self) -> None:
        self.initialize()
        first_scope = "src/auth/*"
        second_scope = "src:auth/*"

        first_exit_code, first_stdout, first_stderr = self.run_cli(
            "claim",
            "--root",
            str(self.project_root),
            "--agent",
            "codex",
            "--scope",
            first_scope,
            "--note",
            "First scope",
        )
        self.assertEqual(first_exit_code, 0, first_stderr)

        second_exit_code, second_stdout, second_stderr = self.run_cli(
            "claim",
            "--root",
            str(self.project_root),
            "--agent",
            "claude",
            "--scope",
            second_scope,
            "--note",
            "Second distinct scope",
        )
        self.assertEqual(second_exit_code, 0, second_stderr)
        self.assertNotEqual(first_stdout.strip(), second_stdout.strip())

        claims = list_claims(BridgePaths(self.project_root))
        scopes = sorted(claim["scope"] for claim in claims)
        self.assertEqual(scopes, sorted([first_scope, second_scope]))

    def test_generated_gitignore_ignores_lock_files(self) -> None:
        self.initialize()
        gitignore_text = (self.project_root / ".agent-bridge" / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("claims/*.lock", gitignore_text)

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

        subprocess.run(["git", "init", "-q"], cwd=self.project_root, check=True)
        git_status = subprocess.run(
            ["git", "status", "--short", "--ignored", ".agent-bridge"],
            cwd=self.project_root,
            check=True,
            capture_output=True,
            text=True,
        ).stdout
        self.assertIn("!! .agent-bridge/claims/", git_status)
        self.assertNotIn("?? .agent-bridge/claims/", git_status)

        exit_code, _, stderr = self.run_cli("release", "--root", str(self.project_root), claim_id)
        self.assertEqual(exit_code, 0, stderr)
        self.assertEqual(list((self.project_root / ".agent-bridge" / "claims").glob("*.lock")), [])


if __name__ == "__main__":
    unittest.main()
