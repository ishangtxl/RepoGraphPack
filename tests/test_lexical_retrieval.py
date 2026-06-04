from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from repo_graph_pack.config import RetrievalConfig, TokenBudgetConfig
from repo_graph_pack.packing.flat import (
    build_flat_context_sections,
    flatten_sections_to_text,
    select_injected_artifacts,
)
from repo_graph_pack.retrieval.lexical import build_flat_lexical_retrieval


class LexicalRetrievalTest(unittest.TestCase):
    def test_lexical_retrieval_ranks_relevant_file_first(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "auth.py").write_text(
                "def handle_login(user, password):\n    return True\n",
                encoding="utf-8",
            )
            (root / "math_utils.py").write_text(
                "def add(a, b):\n    return a + b\n",
                encoding="utf-8",
            )

            artifacts = build_flat_lexical_retrieval(
                task_text="Fix the login handling bug in authentication flow",
                workspace=root,
                config=RetrievalConfig(final_context_k=4, excerpt_hits_per_file=2),
            )

            self.assertTrue(artifacts)
            self.assertEqual(artifacts[0].file_path, "auth.py")

    def test_flat_packer_includes_ranked_file_and_code(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "auth.py").write_text(
                "def handle_login(user, password):\n    return True\n",
                encoding="utf-8",
            )

            artifacts = build_flat_lexical_retrieval(
                task_text="login authentication handle_login",
                workspace=root,
                config=RetrievalConfig(final_context_k=2, excerpt_hits_per_file=1),
            )
            sections = build_flat_context_sections(
                task_text="login authentication handle_login",
                artifacts=artifacts,
                budget=TokenBudgetConfig(max_input_tokens=2000),
            )
            rendered = flatten_sections_to_text(sections)

            self.assertIn("auth.py", rendered)
            self.assertIn("handle_login", rendered)

    def test_local_gate_keeps_only_top_file_when_one_file_dominates(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "separable.py").write_text(
                "def separability_matrix(x):\n    return x\n",
                encoding="utf-8",
            )
            (root / "test_separable.py").write_text(
                "def test_nested():\n    assert True\n",
                encoding="utf-8",
            )

            artifacts = build_flat_lexical_retrieval(
                task_text="Fix separability_matrix nested CompoundModels bug",
                workspace=root,
                config=RetrievalConfig(
                    final_context_k=4,
                    excerpt_hits_per_file=2,
                    max_snippets_per_file=1,
                    max_injected_files=2,
                ),
            )
            selected, meta = select_injected_artifacts(
                task_text="Fix separability_matrix nested CompoundModels bug",
                artifacts=artifacts,
                config=RetrievalConfig(
                    final_context_k=4,
                    excerpt_hits_per_file=2,
                    max_snippets_per_file=1,
                    max_injected_files=2,
                    enable_local_retrieval_gate=True,
                ),
            )

            self.assertTrue(meta["gate_triggered"])
            self.assertEqual(len({artifact.file_path for artifact in selected}), 1)


if __name__ == "__main__":
    unittest.main()
