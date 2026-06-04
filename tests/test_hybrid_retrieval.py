from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from repo_graph_pack.config import RetrievalConfig, TokenBudgetConfig
from repo_graph_pack.packing.flat import build_flat_context_sections, flatten_sections_to_text
from repo_graph_pack.retrieval.hybrid import build_flat_hybrid_retrieval
from repo_graph_pack.retrieval.rerank import apply_path_reranking
from repo_graph_pack.retrieval.lexical import RankedDocument
from repo_graph_pack.schemas import CodeSpan


class HybridRetrievalTest(unittest.TestCase):
    def test_hybrid_retrieval_handles_morphological_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "separable.py").write_text(
                "def compute_separable_outputs(matrix):\n    return matrix\n",
                encoding="utf-8",
            )
            (root / "totally_unrelated.py").write_text(
                "def render_banner():\n    return 'hello'\n",
                encoding="utf-8",
            )

            artifacts = build_flat_hybrid_retrieval(
                task_text="Fix the separability bug in nested models",
                workspace=root,
                config=RetrievalConfig(final_context_k=3, excerpt_hits_per_file=2),
            )

            self.assertTrue(artifacts)
            self.assertEqual(artifacts[0].file_path, "separable.py")

    def test_flat_hybrid_packer_mentions_hybrid_retrieval(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "separable.py").write_text(
                "def compute_separable_outputs(matrix):\n    return matrix\n",
                encoding="utf-8",
            )

            artifacts = build_flat_hybrid_retrieval(
                task_text="separability nested model issue",
                workspace=root,
                config=RetrievalConfig(final_context_k=2, excerpt_hits_per_file=1),
            )
            sections = build_flat_context_sections(
                task_text="separability nested model issue",
                artifacts=artifacts,
                budget=TokenBudgetConfig(max_input_tokens=2000),
                retrieval_label="Flat hybrid retrieval",
                retrieval_purpose="Flat ranked file list from hybrid lexical + semantic retrieval.",
                context_purpose="Flat hybrid top-k snippets without graph structure.",
            )
            rendered = flatten_sections_to_text(sections)

            self.assertIn("Flat hybrid retrieval", rendered)
            self.assertIn("separable.py", rendered)

    def test_hybrid_and_lexical_penalize_test_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "separable.py").write_text(
                "def separability_matrix(matrix):\n    return matrix\n",
                encoding="utf-8",
            )
            (root / "test_separable.py").write_text(
                "def test_separability_matrix():\n    assert True\n",
                encoding="utf-8",
            )

            artifacts = build_flat_hybrid_retrieval(
                task_text="Fix separability_matrix nested model bug",
                workspace=root,
                config=RetrievalConfig(
                    final_context_k=2,
                    test_file_penalty=0.2,
                    max_snippets_per_file=1,
                ),
            )
            self.assertTrue(artifacts)
            self.assertEqual(artifacts[0].file_path, "separable.py")

    def test_reranker_prefers_source_over_docs_for_bugfix_tasks(self) -> None:
        docs = [
            RankedDocument(
                relative_path="docs/blueprints.rst",
                score=0.0343,
                snippets=[
                    CodeSpan(
                        file_path="docs/blueprints.rst",
                        start_line=1,
                        end_line=5,
                        content="Blueprint docs",
                    )
                ],
                rationale="base",
            ),
            RankedDocument(
                relative_path="src/flask/blueprints.py",
                score=0.0342,
                snippets=[
                    CodeSpan(
                        file_path="src/flask/blueprints.py",
                        start_line=1,
                        end_line=5,
                        content="class Blueprint: ...",
                    )
                ],
                rationale="base",
            ),
        ]
        reranked = apply_path_reranking(
            docs,
            task_text="Require a non-empty name for Blueprints. Raise ValueError when empty.",
            config=RetrievalConfig(),
        )
        self.assertEqual(reranked[0].relative_path, "src/flask/blueprints.py")

    def test_reranker_penalizes_issue_template_and_example_for_bug_report(self) -> None:
        docs = [
            RankedDocument(
                relative_path=".github/ISSUE_TEMPLATE.md",
                score=10.0,
                snippets=[
                    CodeSpan(
                        file_path=".github/ISSUE_TEMPLATE.md",
                        start_line=1,
                        end_line=3,
                        content="Bug report template",
                    )
                ],
                rationale="base",
            ),
            RankedDocument(
                relative_path="lib/matplotlib/axis.py",
                score=8.0,
                snippets=[
                    CodeSpan(
                        file_path="lib/matplotlib/axis.py",
                        start_line=1,
                        end_line=3,
                        content="Axis implementation",
                    )
                ],
                rationale="base",
            ),
        ]
        reranked = apply_path_reranking(
            docs,
            task_text="Inverting an axis using its limits does not work for log scale.",
            config=RetrievalConfig(),
        )
        self.assertEqual(reranked[0].relative_path, "lib/matplotlib/axis.py")


if __name__ == "__main__":
    unittest.main()
