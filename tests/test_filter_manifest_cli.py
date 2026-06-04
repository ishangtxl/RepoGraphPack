from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class FilterManifestCliTest(unittest.TestCase):
    def test_filter_manifest_by_complexity_limit_and_offset(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            manifest = root / "input.jsonl"
            rows = [
                {"task_id": "a", "complexity": "simple", "repo": "org/repo-a"},
                {"task_id": "b", "complexity": "simple", "repo": "org/repo-b"},
                {"task_id": "c", "complexity": "medium", "repo": "org/repo-c"},
                {"task_id": "d", "complexity": "simple", "repo": "org/repo-d"},
            ]
            with manifest.open("w", encoding="utf-8") as handle:
                for row in rows:
                    handle.write(json.dumps(row) + "\n")

            output = root / "simple.jsonl"
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "repo_graph_pack.cli.filter_manifest",
                    "--input",
                    str(manifest),
                    "--output",
                    str(output),
                    "--complexity",
                    "simple",
                    "--offset",
                    "1",
                    "--max-records",
                    "1",
                ],
                cwd=str(Path(__file__).resolve().parents[1]),
                env={"PYTHONPATH": "src"},
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, msg=result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["offset"], 1)
            self.assertEqual(payload["record_count"], 1)
            self.assertEqual(payload["task_ids"], ["b"])


if __name__ == "__main__":
    unittest.main()
