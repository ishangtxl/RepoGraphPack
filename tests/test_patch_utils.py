from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from repo_graph_pack.patch_utils import synthesize_workspace_diff


def _run(command: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        cwd=str(cwd),
        check=True,
        capture_output=True,
        text=True,
    )


class PatchUtilsTest(unittest.TestCase):
    def test_synthesize_workspace_diff_includes_staged_changes(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _init_repo(root)
            (root / "a.py").write_text("new\n", encoding="utf-8")
            _run(["git", "add", "a.py"], cwd=root)

            patch = synthesize_workspace_diff(root)

            self.assertIn("diff --git a/a.py b/a.py", patch)
            self.assertIn("-old", patch)
            self.assertIn("+new", patch)

    def test_synthesize_workspace_diff_includes_untracked_new_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _init_repo(root)
            (root / "new_file.py").write_text("created\n", encoding="utf-8")

            patch = synthesize_workspace_diff(root)

            self.assertIn("diff --git a/new_file.py b/new_file.py", patch)
            self.assertIn("new file mode", patch)
            self.assertIn("+created", patch)


def _init_repo(root: Path) -> None:
    _run(["git", "init"], cwd=root)
    _run(["git", "config", "user.email", "repo-graph-pack@example.com"], cwd=root)
    _run(["git", "config", "user.name", "Repo Graph Pack"], cwd=root)
    (root / "a.py").write_text("old\n", encoding="utf-8")
    _run(["git", "add", "."], cwd=root)
    _run(["git", "commit", "-m", "initial"], cwd=root)


if __name__ == "__main__":
    unittest.main()
