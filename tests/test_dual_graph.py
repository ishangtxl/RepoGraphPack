from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from repo_graph_pack.config import ConditionName, RetrievalConfig, RunConfig
from repo_graph_pack.eval.task import TaskComplexity, TaskInstance
from repo_graph_pack.graph.static_graph import build_static_repo_graph
from repo_graph_pack.graph.task_graph import build_task_graph
from repo_graph_pack.methods.strategies import GraphPackStrategy


class DualGraphTest(unittest.TestCase):
    def test_static_graph_builds_symbol_and_test_links(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "flask").mkdir()
            (root / "tests").mkdir()
            (root / "flask" / "__init__.py").write_text("", encoding="utf-8")
            (root / "flask" / "blueprints.py").write_text(
                "class Blueprint:\n"
                "    def __init__(self, name):\n"
                "        return name\n",
                encoding="utf-8",
            )
            (root / "tests" / "test_blueprints.py").write_text(
                "from flask.blueprints import Blueprint\n\n"
                "def test_empty_name_not_allowed():\n"
                "    Blueprint('bp')\n",
                encoding="utf-8",
            )

            graph = build_static_repo_graph(root, RetrievalConfig(final_context_k=4))

            self.assertIn("blueprint", graph.token_to_symbol_files)
            self.assertIn("flask/blueprints.py", graph.token_to_symbol_files["blueprint"])
            self.assertIn("flask/blueprints.py", graph.test_links["tests/test_blueprints.py"])

    def test_task_graph_extracts_test_targets_and_symbol_hints(self) -> None:
        task = TaskInstance(
            benchmark_name="contextbench",
            task_id="flask-1",
            repo="pallets/flask",
            base_commit="abc123",
            problem_statement="Require a non-empty name for `Blueprint` objects.",
            language="python",
            complexity=TaskComplexity.SIMPLE,
            metadata={
                "test_commands": ["python3 -m pytest tests/test_blueprints.py::test_empty_name_not_allowed"],
            },
        )
        task_graph = build_task_graph(task)
        self.assertIn("tests/test_blueprints.py", task_graph.test_targets)
        self.assertIn("Blueprint", task_graph.symbol_hints)
        self.assertIn("blueprint", task_graph.query_tokens)

    def test_task_graph_strips_issue_template_noise_and_repo_tokens(self) -> None:
        task = TaskInstance(
            benchmark_name="contextbench",
            task_id="noise-1",
            repo="astropy/astropy",
            base_commit="abc123",
            problem_statement=(
                "<!-- hidden issue template comment with https://github.com/astropy/astropy/blob/main/CONTRIBUTING.md -->\n"
                "Inconsistent behavior of `world_to_pixel` in `SlicedLowLevelWCS`.\n"
                "```python\n"
                "from astropy import units as u\n"
                "obj = None\n"
                "```\n"
            ),
            language="python",
            complexity=TaskComplexity.SIMPLE,
            metadata={
                "test_commands": ["python3 -m pytest astropy/wcs/wcsapi/wrappers/tests/test_sliced_wcs.py::test_coupled_world_slicing"],
            },
        )
        task_graph = build_task_graph(task)
        self.assertIn("world_to_pixel", task_graph.symbol_hints)
        self.assertIn("SlicedLowLevelWCS", task_graph.symbol_hints)
        self.assertNotIn("None", task_graph.symbol_hints)
        self.assertNotIn("github", task_graph.query_tokens)
        self.assertNotIn("blob", task_graph.query_tokens)
        self.assertNotIn("astropy", task_graph.query_tokens)
        self.assertEqual(task_graph.test_source_prefixes, ["astropy/wcs/wcsapi/wrappers"])

    def test_graph_pack_prefers_source_file_over_docs_noise(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "docs").mkdir()
            (root / "flask").mkdir()
            (root / "tests").mkdir()
            (root / "flask" / "__init__.py").write_text("", encoding="utf-8")
            (root / "docs" / "blueprints.rst").write_text(
                "Blueprints should reject empty names.\n"
                "Require a non-empty name for Blueprints.\n"
                "Blueprints empty name Blueprints empty name.\n",
                encoding="utf-8",
            )
            (root / "flask" / "blueprints.py").write_text(
                "class Blueprint:\n"
                "    def __init__(self, name):\n"
                "        if not name:\n"
                "            raise ValueError('name may not be empty')\n",
                encoding="utf-8",
            )
            (root / "tests" / "test_blueprints.py").write_text(
                "from flask.blueprints import Blueprint\n\n"
                "def test_empty_name_not_allowed():\n"
                "    Blueprint('bp')\n",
                encoding="utf-8",
            )

            task = TaskInstance(
                benchmark_name="contextbench",
                task_id="flask-2",
                repo="pallets/flask",
                base_commit="abc123",
                problem_statement="Require a non-empty name for `Blueprint` objects.",
                language="python",
                complexity=TaskComplexity.SIMPLE,
                metadata={
                    "test_commands": ["python3 -m pytest tests/test_blueprints.py::test_empty_name_not_allowed"],
                },
            )
            config = RunConfig(
                benchmark_name="contextbench",
                condition=ConditionName.GRAPH_PACK,
                model_name="opus",
                retrieval=RetrievalConfig(
                    final_context_k=4,
                    max_injected_files=1,
                    max_snippets_per_file=1,
                    seed_file_k=4,
                    rerank_k=8,
                ),
            )

            prepared = GraphPackStrategy().build_initial_context(task, root, config)

            self.assertTrue(prepared.retrieved_artifacts)
            self.assertEqual(prepared.retrieved_artifacts[0].file_path, "flask/blueprints.py")
            self.assertIn("Graph Seeds", [section.title for section in prepared.sections])
            self.assertIn("Likely Change Regions", [section.title for section in prepared.sections])
            self.assertIn("Primary Test Expectations", [section.title for section in prepared.sections])
            self.assertIn("Working Hypothesis", [section.title for section in prepared.sections])
            self.assertEqual(prepared.metadata["retriever"], "graph_pack")
            self.assertTrue(prepared.metadata["graph_primary_files"])
            self.assertTrue(prepared.metadata["graph_primary_regions"])
            self.assertTrue(prepared.metadata["graph_test_regions"])
            self.assertIn("tests/test_blueprints.py::test_empty_name_not_allowed", prepared.injected_text)

    def test_graph_pack_penalizes_test_file_when_source_neighbors_exist(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "pkg").mkdir()
            (root / "tests").mkdir()
            (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
            (root / "pkg" / "scales.py").write_text(
                "class Nominal:\n"
                "    def tweak_axis(self):\n"
                "        return None\n",
                encoding="utf-8",
            )
            (root / "pkg" / "plot.py").write_text(
                "from pkg.scales import Nominal\n\n"
                "class Plotter:\n"
                "    def _finalize_figure(self):\n"
                "        scale = Nominal()\n"
                "        return scale\n",
                encoding="utf-8",
            )
            (root / "tests" / "test_plot.py").write_text(
                "from pkg.plot import Plotter\n\n"
                "def test_nominal_axis_tweaks():\n"
                "    Plotter()._finalize_figure()\n",
                encoding="utf-8",
            )

            task = TaskInstance(
                benchmark_name="contextbench",
                task_id="seaborn-like",
                repo="org/repo",
                base_commit="abc123",
                problem_statement="Nominal scales should tweak axes in Plotter._finalize_figure.",
                language="python",
                complexity=TaskComplexity.MEDIUM,
                metadata={
                    "test_commands": ["python3 -m pytest tests/test_plot.py::test_nominal_axis_tweaks"],
                },
            )
            config = RunConfig(
                benchmark_name="contextbench",
                condition=ConditionName.GRAPH_PACK,
                model_name="opus",
                retrieval=RetrievalConfig(
                    final_context_k=4,
                    max_injected_files=2,
                    max_snippets_per_file=1,
                    test_file_penalty=0.2,
                ),
            )

            prepared = GraphPackStrategy().build_initial_context(task, root, config)
            selected_files = [artifact.file_path for artifact in prepared.retrieved_artifacts]

            self.assertIn("pkg/plot.py", selected_files)
            self.assertIn("pkg/scales.py", selected_files)
            self.assertNotIn("tests/test_plot.py", selected_files[:2])

    def test_graph_pack_alignment_bonus_prefers_semantic_neighbor_over_generic_neighbor(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "pkg").mkdir()
            (root / "tests").mkdir()
            (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
            (root / "pkg" / "plot.py").write_text(
                "from pkg.properties import CategoricalScale\n"
                "from pkg.groupby import GroupBy\n\n"
                "class Plotter:\n"
                "    def _finalize_figure(self):\n"
                "        return CategoricalScale(), GroupBy()\n",
                encoding="utf-8",
            )
            (root / "pkg" / "properties.py").write_text(
                "class CategoricalScale:\n"
                "    def invert_axis(self):\n"
                "        return None\n",
                encoding="utf-8",
            )
            (root / "pkg" / "groupby.py").write_text(
                "class GroupBy:\n"
                "    def aggregate(self):\n"
                "        return None\n",
                encoding="utf-8",
            )
            (root / "tests" / "test_plot.py").write_text(
                "from pkg.plot import Plotter\n\n"
                "def test_nominal_axis_tweaks():\n"
                "    Plotter()._finalize_figure()\n",
                encoding="utf-8",
            )

            task = TaskInstance(
                benchmark_name="contextbench",
                task_id="semantic-neighbor",
                repo="org/repo",
                base_commit="abc123",
                problem_statement="Nominal or categorical scales should invert the axis in Plotter._finalize_figure.",
                language="python",
                complexity=TaskComplexity.MEDIUM,
                metadata={
                    "test_commands": ["python3 -m pytest tests/test_plot.py::test_nominal_axis_tweaks"],
                },
            )
            config = RunConfig(
                benchmark_name="contextbench",
                condition=ConditionName.GRAPH_PACK,
                model_name="opus",
                retrieval=RetrievalConfig(
                    final_context_k=6,
                    max_injected_files=3,
                    max_snippets_per_file=1,
                    test_file_penalty=0.2,
                ),
            )

            prepared = GraphPackStrategy().build_initial_context(task, root, config)
            selected_files = [artifact.file_path for artifact in prepared.retrieved_artifacts]

            self.assertIn("pkg/properties.py", selected_files[:2])
            self.assertNotIn("pkg/groupby.py", selected_files[:2])

    def test_graph_pack_prefers_test_local_source_over_generic_init_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "pkg").mkdir()
            (root / "pkg" / "sub").mkdir(parents=True)
            (root / "pkg" / "sub" / "tests").mkdir(parents=True)
            (root / "pkg" / "__init__.py").write_text(
                "def get_version():\n"
                "    return '1.0'\n",
                encoding="utf-8",
            )
            (root / "pkg" / "units.py").write_text(
                "def version_units():\n"
                "    return 'u'\n",
                encoding="utf-8",
            )
            (root / "pkg" / "utils.py").write_text(
                "def get_repr():\n"
                "    return 'repr'\n",
                encoding="utf-8",
            )
            (root / "pkg" / "sub" / "feature.py").write_text(
                "class SlicedLowLevelWCS:\n"
                "    def world_to_pixel(self):\n"
                "        return 0\n",
                encoding="utf-8",
            )
            (root / "pkg" / "sub" / "tests" / "test_feature.py").write_text(
                "import pkg.units as u\n"
                "from pkg.sub.feature import SlicedLowLevelWCS\n\n"
                "def test_world_to_pixel():\n"
                "    assert u.version_units() == 'u'\n"
                "    SlicedLowLevelWCS().world_to_pixel()\n",
                encoding="utf-8",
            )
            task = TaskInstance(
                benchmark_name="contextbench",
                task_id="noise-2",
                repo="pkg/pkg",
                base_commit="abc123",
                problem_statement=(
                    "<!-- hidden comment with https://github.com/pkg/pkg/blob/main/CONTRIBUTING.md -->\n"
                    "Inconsistent behavior of `world_to_pixel` in `SlicedLowLevelWCS`.\n"
                    "```python\n"
                    "from pkg import units\n"
                    "obj = None\n"
                    "```\n"
                ),
                language="python",
                complexity=TaskComplexity.MEDIUM,
                metadata={
                    "test_commands": ["python3 -m pytest pkg/sub/tests/test_feature.py::test_world_to_pixel"],
                },
            )
            config = RunConfig(
                benchmark_name="contextbench",
                condition=ConditionName.GRAPH_PACK,
                model_name="opus",
                retrieval=RetrievalConfig(
                    final_context_k=6,
                    max_injected_files=2,
                    max_snippets_per_file=1,
                    seed_file_k=8,
                    rerank_k=12,
                ),
            )
            prepared = GraphPackStrategy().build_initial_context(task, root, config)
            selected_files = [artifact.file_path for artifact in prepared.retrieved_artifacts]
            self.assertEqual(selected_files[0], "pkg/sub/feature.py")
            self.assertNotIn("pkg/__init__.py", selected_files[:1])
            self.assertNotIn("pkg/utils.py", selected_files[:1])

    def test_graph_pack_snippet_targets_deeper_semantic_region_not_import_header(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "pkg").mkdir()
            (root / "tests").mkdir()
            (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
            (root / "pkg" / "plot.py").write_text(
                "from pkg.scales import Nominal\n"
                "from pkg.properties import Properties\n\n"
                "class Plotter:\n"
                "    pass\n\n"
                "def helper():\n"
                "    return None\n\n"
                "class Finalizer:\n"
                "    def _finalize_figure(self):\n"
                "        # categorical axis tweak and grid removal happen here\n"
                "        return Nominal(), Properties()\n",
                encoding="utf-8",
            )
            (root / "pkg" / "scales.py").write_text(
                "class Nominal:\n"
                "    def invert_axis(self):\n"
                "        return None\n",
                encoding="utf-8",
            )
            (root / "pkg" / "properties.py").write_text(
                "class Properties:\n"
                "    def disable_grid(self):\n"
                "        return None\n",
                encoding="utf-8",
            )
            (root / "tests" / "test_plot.py").write_text(
                "from pkg.plot import Finalizer\n\n"
                "def test_nominal_axis_tweaks():\n"
                "    Finalizer()._finalize_figure()\n",
                encoding="utf-8",
            )

            task = TaskInstance(
                benchmark_name="contextbench",
                task_id="snippet-focus",
                repo="org/repo",
                base_commit="abc123",
                problem_statement="Nominal scale should disable grid and invert axis in `Finalizer._finalize_figure`.",
                language="python",
                complexity=TaskComplexity.MEDIUM,
                metadata={
                    "test_commands": ["python3 -m pytest tests/test_plot.py::test_nominal_axis_tweaks"],
                },
            )
            config = RunConfig(
                benchmark_name="contextbench",
                condition=ConditionName.GRAPH_PACK,
                model_name="opus",
                retrieval=RetrievalConfig(
                    final_context_k=6,
                    max_injected_files=2,
                    max_snippets_per_file=1,
                    excerpt_line_window=12,
                ),
            )

            prepared = GraphPackStrategy().build_initial_context(task, root, config)
            plot_artifact = next(
                artifact for artifact in prepared.retrieved_artifacts
                if artifact.file_path == "pkg/plot.py"
            )

            self.assertIsNotNone(plot_artifact.span)
            assert plot_artifact.span is not None
            self.assertGreater(plot_artifact.span.start_line, 4)
            self.assertIn("def _finalize_figure", plot_artifact.span.content)
            self.assertIn("_finalize_figure", plot_artifact.span.content)

    def test_graph_snippet_body_terms_beat_import_header_without_import_issue(self) -> None:
        from repo_graph_pack.graph.builder import extract_graph_snippets_for_document
        from repo_graph_pack.retrieval.lexical import tokenize_query

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "pkg").mkdir()
            (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
            (root / "pkg" / "models.py").write_text(
                "from pkg.defaults import cleaned_data, default, overwrite, construct_instance\n"
                "from pkg.other import FormBase\n"
                "\n"
                "class ModelForm(FormBase):\n"
                "    pass\n"
                "\n"
                "def helper():\n"
                "    return None\n"
                "\n"
                "def construct_instance(form, instance, fields=None):\n"
                "    for field in fields:\n"
                "        if field not in form.cleaned_data:\n"
                "            continue\n"
                "        instance.cleaned_data = form.cleaned_data[field]\n"
                "    return instance\n",
                encoding="utf-8",
            )

            graph = build_static_repo_graph(root, RetrievalConfig(final_context_k=4))
            task_text = (
                "cleaned_data default overwrite construct_instance should allow forms "
                "to update missing values."
            )
            snippets = extract_graph_snippets_for_document(
                doc=graph.documents["pkg/models.py"],
                task_text=task_text,
                query_tokens=tokenize_query(task_text),
                symbol_hints=[],
                config=RetrievalConfig(excerpt_line_window=6, excerpt_hits_per_file=1),
                ast_index=graph.ast_index["pkg/models.py"],
            )

            self.assertEqual(len(snippets), 1)
            self.assertGreater(snippets[0].start_line, 4)
            self.assertIn("form.cleaned_data", snippets[0].content)
            self.assertNotIn("from pkg.defaults import", snippets[0].content)
            self.assertIn("snippet_anchor_reason", snippets[0].metadata)

    def test_graph_snippet_symbol_span_includes_task_term_body_line(self) -> None:
        from repo_graph_pack.graph.builder import extract_graph_snippets_for_document
        from repo_graph_pack.retrieval.lexical import tokenize_query

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "pkg").mkdir()
            (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
            (root / "pkg" / "models.py").write_text(
                "def unrelated():\n"
                "    return None\n"
                "\n"
                "def construct_instance(form, instance, fields=None):\n"
                "    opts = instance._meta\n"
                "    cleaned_data = form.cleaned_data\n"
                "    for field in fields:\n"
                "        if field in cleaned_data and field.has_default():\n"
                "            instance.default = cleaned_data[field]\n"
                "    return instance\n",
                encoding="utf-8",
            )

            graph = build_static_repo_graph(root, RetrievalConfig(final_context_k=4))
            task_text = "construct_instance cleaned_data default overwrite model fields"
            snippets = extract_graph_snippets_for_document(
                doc=graph.documents["pkg/models.py"],
                task_text=task_text,
                query_tokens=tokenize_query(task_text),
                symbol_hints=["construct_instance"],
                config=RetrievalConfig(excerpt_line_window=4, excerpt_hits_per_file=1),
                ast_index=graph.ast_index["pkg/models.py"],
            )

            self.assertEqual(len(snippets), 1)
            self.assertIn("field.has_default()", snippets[0].content)
            self.assertIn("instance.default", snippets[0].content)
            self.assertIn("snippet_anchor_reason", snippets[0].metadata)

    def test_graph_snippet_broad_symbol_hint_does_not_duplicate_same_symbol(self) -> None:
        from repo_graph_pack.graph.builder import extract_graph_snippets_for_document
        from repo_graph_pack.retrieval.lexical import tokenize_query

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "pkg").mkdir()
            (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
            (root / "pkg" / "qtargs.py").write_text(
                "def _qtwebengine_features(versions, special_flags):\n"
                "    enabled_features = []\n"
                "    disabled_features = []\n"
                "    # QtWebEngine only started picking up PipeWire correctly\n"
                "    # when the renderer can start without a dialog.\n"
                "    enabled_features.append('WebRTCPipeWireCapturer')\n"
                "    return enabled_features, disabled_features\n"
                "\n"
                "\n"
                "def _qtwebengine_args(versions, namespace, special_flags):\n"
                "    enabled_features, disabled_features = _qtwebengine_features(\n"
                "        versions, special_flags\n"
                "    )\n"
                "    if namespace.disable_accelerated_2d_canvas:\n"
                "        disabled_features.append('Accelerated2dCanvas')\n"
                "    if disabled_features:\n"
                "        yield '--disable-features=' + ','.join(disabled_features)\n",
                encoding="utf-8",
            )

            graph = build_static_repo_graph(root, RetrievalConfig(final_context_k=4))
            task_text = (
                "QtWebEngine rendering glitches in Google Sheets and PDF.js should "
                "disable accelerated 2d canvas correctly on start."
            )
            snippets = extract_graph_snippets_for_document(
                doc=graph.documents["pkg/qtargs.py"],
                task_text=task_text,
                query_tokens=tokenize_query(task_text),
                symbol_hints=["QtWebEngine"],
                config=RetrievalConfig(excerpt_line_window=6, excerpt_hits_per_file=2),
                ast_index=graph.ast_index["pkg/qtargs.py"],
            )

            self.assertEqual(len(snippets), 2)
            self.assertIn("_qtwebengine_features", snippets[0].content)
            self.assertIn("_qtwebengine_args", snippets[1].content)
            self.assertIn("Accelerated2dCanvas", snippets[1].content)

    def test_graph_snippet_duplicate_symbol_hints_leave_room_for_body_anchor(self) -> None:
        from repo_graph_pack.graph.builder import extract_graph_snippets_for_document
        from repo_graph_pack.retrieval.lexical import tokenize_query

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "pkg").mkdir()
            (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
            (root / "pkg" / "saving_api.py").write_text(
                "@keras_export(['keras.saving.save_model', 'keras.models.save_model'])\n"
                "def save_model(model, filepath, overwrite=True, **kwargs):\n"
                "    \"\"\"Saves a model as a `.keras` file.\n"
                "\n"
                "    Example:\n"
                "        model.save('model.keras')\n"
                "\n"
                "    Note that `model.save()` is an alias for `keras.saving.save_model()`.\n"
                "    \"\"\"\n"
                "    include_optimizer = kwargs.pop('include_optimizer', True)\n"
                "    save_format = kwargs.pop('save_format', False)\n"
                "    if kwargs:\n"
                "        raise ValueError('unsupported kwargs')\n"
                "\n"
                "    # Deprecation warnings\n"
                "    if str(filepath).endswith(('.h5', '.hdf5')):\n"
                "        logging.warning(\n"
                "            'You are saving your model as an HDF5 file via `model.save()`. '\n"
                "            'This file format is considered legacy. '\n"
                "            'We recommend using instead the native Keras format.'\n"
                "        )\n"
                "\n"
                "    saving_lib.save_model(model, filepath)\n",
                encoding="utf-8",
            )

            graph = build_static_repo_graph(root, RetrievalConfig(final_context_k=4))
            task_text = (
                "Feature duplication on model.save() and keras.saving.save_model(). "
                "The warning for HDF5 legacy format should be centralized in save_model."
            )
            snippets = extract_graph_snippets_for_document(
                doc=graph.documents["pkg/saving_api.py"],
                task_text=task_text,
                query_tokens=tokenize_query(task_text),
                symbol_hints=["model.save()", "keras.saving.save_model()"],
                config=RetrievalConfig(excerpt_line_window=8, excerpt_hits_per_file=2),
                ast_index=graph.ast_index["pkg/saving_api.py"],
            )

            self.assertEqual(len(snippets), 2)
            self.assertIn("def save_model", snippets[0].content)
            self.assertIn("HDF5 file", snippets[1].content)
            self.assertIn("native Keras format", snippets[1].content)

    def test_graph_snippet_import_header_allowed_when_task_mentions_imports(self) -> None:
        from repo_graph_pack.graph.builder import extract_graph_snippets_for_document
        from repo_graph_pack.retrieval.lexical import tokenize_query

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "pkg").mkdir()
            (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
            (root / "pkg" / "loader.py").write_text(
                "import optional_backend\n"
                "from pkg.registry import backend_registry\n"
                "\n"
                "def load_backend(name):\n"
                "    return backend_registry[name]\n",
                encoding="utf-8",
            )

            graph = build_static_repo_graph(root, RetrievalConfig(final_context_k=4))
            task_text = "module import optional_backend should be preserved"
            snippets = extract_graph_snippets_for_document(
                doc=graph.documents["pkg/loader.py"],
                task_text=task_text,
                query_tokens=tokenize_query(task_text),
                symbol_hints=[],
                config=RetrievalConfig(excerpt_line_window=4, excerpt_hits_per_file=1),
                ast_index=graph.ast_index["pkg/loader.py"],
            )

            self.assertEqual(len(snippets), 1)
            self.assertIn("import optional_backend", snippets[0].content)

    def test_graph_line_targeting_preserves_ranked_file_order(self) -> None:
        from repo_graph_pack.graph.builder import rank_documents_with_dual_graph

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "pkg").mkdir()
            (root / "tests").mkdir()
            (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
            (root / "pkg" / "models.py").write_text(
                "from pkg.defaults import cleaned_data\n\n"
                "def construct_instance(form, instance):\n"
                "    instance.cleaned_data = form.cleaned_data\n"
                "    return instance\n",
                encoding="utf-8",
            )
            (root / "pkg" / "other.py").write_text(
                "def unrelated():\n"
                "    return None\n",
                encoding="utf-8",
            )
            (root / "tests" / "test_models.py").write_text(
                "from pkg.models import construct_instance\n\n"
                "def test_construct_instance():\n"
                "    assert construct_instance(None, None)\n",
                encoding="utf-8",
            )
            task = TaskInstance(
                benchmark_name="contextbench",
                task_id="line-order",
                repo="org/repo",
                base_commit="abc123",
                problem_statement="construct_instance cleaned_data should update model fields.",
                language="python",
                complexity=TaskComplexity.SIMPLE,
                metadata={
                    "test_commands": ["python3 -m pytest tests/test_models.py::test_construct_instance"],
                },
            )
            config = RetrievalConfig(final_context_k=4)
            graph = build_static_repo_graph(root, config)
            task_graph = build_task_graph(task)

            ranked_docs, _ = rank_documents_with_dual_graph(
                task=task,
                static_graph=graph,
                task_graph=task_graph,
                config=config,
            )

            self.assertTrue(ranked_docs)
            self.assertEqual(ranked_docs[0].relative_path, "pkg/models.py")

    def test_graph_pack_prefers_method_definition_over_earlier_callsite_for_dotted_hint(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "pkg").mkdir()
            (root / "tests").mkdir()
            (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
            (root / "pkg" / "plot.py").write_text(
                "def bootstrap():\n"
                "    plotter = object()\n"
                "    plotter._finalize_figure(None)\n\n"
                "class Plotter:\n"
                "    def _finalize_figure(self, p):\n"
                "        return p\n",
                encoding="utf-8",
            )
            (root / "tests" / "test_plot.py").write_text(
                "from pkg.plot import Plotter\n\n"
                "def test_nominal_axis_tweaks():\n"
                "    Plotter()._finalize_figure(None)\n",
                encoding="utf-8",
            )
            task = TaskInstance(
                benchmark_name="contextbench",
                task_id="dotted-hint",
                repo="org/repo",
                base_commit="abc123",
                problem_statement="Investigate `Plotter._finalize_figure` behavior for nominal scales.",
                language="python",
                complexity=TaskComplexity.MEDIUM,
                metadata={
                    "test_commands": ["python3 -m pytest tests/test_plot.py::test_nominal_axis_tweaks"],
                },
            )
            config = RunConfig(
                benchmark_name="contextbench",
                condition=ConditionName.GRAPH_PACK,
                model_name="opus",
                retrieval=RetrievalConfig(
                    final_context_k=4,
                    max_injected_files=1,
                    max_snippets_per_file=1,
                    excerpt_line_window=10,
                ),
            )
            prepared = GraphPackStrategy().build_initial_context(task, root, config)
            plot_artifact = next(
                artifact for artifact in prepared.retrieved_artifacts
                if artifact.file_path == "pkg/plot.py"
            )
            assert plot_artifact.span is not None
            self.assertIn("def _finalize_figure", plot_artifact.span.content)
            self.assertNotIn("plotter._finalize_figure(None)", plot_artifact.span.content.splitlines()[0])

    def test_graph_pack_reads_past_default_file_char_limit_for_deep_method_anchor(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "pkg").mkdir()
            (root / "tests").mkdir()
            (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
            filler = ("# filler line to push method deeper into file\n" * 1800)
            (root / "pkg" / "plot.py").write_text(
                "from pkg.scales import Nominal\n\n"
                + filler
                + "class Plotter:\n"
                + "    def _finalize_figure(self, p):\n"
                + "        return Nominal()\n",
                encoding="utf-8",
            )
            (root / "pkg" / "scales.py").write_text(
                "class Nominal:\n"
                "    pass\n",
                encoding="utf-8",
            )
            (root / "tests" / "test_plot.py").write_text(
                "from pkg.plot import Plotter\n\n"
                "def test_nominal_axis_tweaks():\n"
                "    Plotter()._finalize_figure(None)\n",
                encoding="utf-8",
            )
            task = TaskInstance(
                benchmark_name="contextbench",
                task_id="deep-anchor",
                repo="org/repo",
                base_commit="abc123",
                problem_statement="Investigate `Plotter._finalize_figure` behavior for nominal scales.",
                language="python",
                complexity=TaskComplexity.MEDIUM,
                metadata={
                    "test_commands": ["python3 -m pytest tests/test_plot.py::test_nominal_axis_tweaks"],
                },
            )
            config = RunConfig(
                benchmark_name="contextbench",
                condition=ConditionName.GRAPH_PACK,
                model_name="opus",
                retrieval=RetrievalConfig(
                    max_file_chars=2_000,
                    final_context_k=4,
                    max_injected_files=1,
                    max_snippets_per_file=1,
                ),
            )
            prepared = GraphPackStrategy().build_initial_context(task, root, config)
            plot_artifact = next(
                artifact for artifact in prepared.retrieved_artifacts
                if artifact.file_path == "pkg/plot.py"
            )
            assert plot_artifact.span is not None
            self.assertIn("def _finalize_figure", plot_artifact.span.content)

    def test_graph_pack_keeps_multiple_snippets_within_top_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "pkg").mkdir()
            (root / "tests").mkdir()
            (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
            (root / "pkg" / "wcs.py").write_text(
                "class SlicedLowLevelWCS:\n"
                "    def helper(self):\n"
                "        return 0\n\n"
                + ("# filler to keep methods apart\n" * 40)
                + "    def world_to_pixel_values(self, *world_arrays):\n"
                + "        return 1\n\n"
                + ("# more filler\n" * 40)
                + "    def pixel_to_world_values(self, *pixel_arrays):\n"
                + "        return 2\n",
                encoding="utf-8",
            )
            (root / "tests" / "test_wcs.py").write_text(
                "from pkg.wcs import SlicedLowLevelWCS\n\n"
                "def test_world_to_pixel():\n"
                "    SlicedLowLevelWCS().world_to_pixel_values(1)\n",
                encoding="utf-8",
            )
            task = TaskInstance(
                benchmark_name="contextbench",
                task_id="multi-snippet",
                repo="org/repo",
                base_commit="abc123",
                problem_statement=(
                    "Inconsistent behavior of `world_to_pixel` and `pixel_to_world` "
                    "in `SlicedLowLevelWCS`."
                ),
                language="python",
                complexity=TaskComplexity.MEDIUM,
                metadata={
                    "test_commands": ["python3 -m pytest tests/test_wcs.py::test_world_to_pixel"],
                },
            )
            config = RunConfig(
                benchmark_name="contextbench",
                condition=ConditionName.GRAPH_PACK,
                model_name="opus",
                retrieval=RetrievalConfig(
                    final_context_k=6,
                    max_injected_files=2,
                    max_snippets_per_file=1,
                    excerpt_line_window=12,
                ),
            )
            prepared = GraphPackStrategy().build_initial_context(task, root, config)
            file_artifacts = [
                artifact for artifact in prepared.retrieved_artifacts
                if artifact.file_path == "pkg/wcs.py"
            ]
            self.assertGreaterEqual(len(file_artifacts), 2)

    def test_graph_pack_sorts_anchor_lines_before_interval_merge(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "pkg").mkdir()
            (root / "tests").mkdir()
            (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
            (root / "pkg" / "wcs.py").write_text(
                "class SlicedLowLevelWCS:\n"
                "    def helper(self):\n"
                "        return 0\n\n"
                + ("# filler line\n" * 50)
                + "    def world_to_pixel_values(self, *world_arrays):\n"
                + "        return 1\n",
                encoding="utf-8",
            )
            (root / "tests" / "test_wcs.py").write_text(
                "from pkg.wcs import SlicedLowLevelWCS\n\n"
                "def test_world_to_pixel():\n"
                "    SlicedLowLevelWCS().world_to_pixel_values(1)\n",
                encoding="utf-8",
            )
            task = TaskInstance(
                benchmark_name="contextbench",
                task_id="anchor-order",
                repo="org/repo",
                base_commit="abc123",
                problem_statement=(
                    "Investigate `world_to_pixel` and `SlicedLowLevelWCS` behavior."
                ),
                language="python",
                complexity=TaskComplexity.MEDIUM,
                metadata={
                    "test_commands": ["python3 -m pytest tests/test_wcs.py::test_world_to_pixel"],
                },
            )
            config = RunConfig(
                benchmark_name="contextbench",
                condition=ConditionName.GRAPH_PACK,
                model_name="opus",
                retrieval=RetrievalConfig(
                    final_context_k=4,
                    max_injected_files=1,
                    max_snippets_per_file=1,
                    excerpt_line_window=12,
                ),
            )
            prepared = GraphPackStrategy().build_initial_context(task, root, config)
            file_artifacts = [
                artifact for artifact in prepared.retrieved_artifacts
                if artifact.file_path == "pkg/wcs.py"
            ]
            self.assertGreaterEqual(len(file_artifacts), 2)
            starts = sorted(artifact.span.start_line for artifact in file_artifacts if artifact.span)
            self.assertLess(starts[0], starts[-1])

    def test_static_graph_creates_symbol_to_symbol_calls_edges(self) -> None:
        """Verify CALLS edges are symbol-to-symbol (not file-level) and don't affect file_neighbor_weights."""
        from repo_graph_pack.graph.schema import GraphEdgeKind

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "pkg").mkdir()
            (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
            (root / "pkg" / "a.py").write_text(
                "class A:\n"
                "    def helper(self):\n"
                "        pass\n"
                "\n"
                "    def main(self):\n"
                "        self.helper()\n"
                "\n"
                "def top_helper():\n"
                "    pass\n"
                "\n"
                "def top_main():\n"
                "    top_helper()\n",
                encoding="utf-8",
            )
            (root / "pkg" / "b.py").write_text(
                "from pkg.a import top_helper\n"
                "\n"
                "def caller():\n"
                "    top_helper()\n",
                encoding="utf-8",
            )

            graph = build_static_repo_graph(root, RetrievalConfig(final_context_k=4))

            calls_edges = [
                edge
                for outgoing in graph.graph.outgoing.values()
                for edge in outgoing
                if edge.kind == GraphEdgeKind.CALLS
            ]

            self.assertTrue(calls_edges, "Expected CALLS edges to exist")

            source_ids = {e.source_id for e in calls_edges}
            target_ids = {e.target_id for e in calls_edges}

            self.assertIn("symbol:pkg/a.py:A.main", source_ids)
            self.assertIn("symbol:pkg/a.py:A.helper", target_ids)
            self.assertIn("symbol:pkg/a.py:top_main", source_ids)
            self.assertIn("symbol:pkg/a.py:top_helper", target_ids)

            for edge in calls_edges:
                self.assertTrue(edge.source_id.startswith("symbol:"))
                self.assertTrue(edge.target_id.startswith("symbol:"))

            self.assertNotIn("pkg/a.py", graph.neighbor_files("pkg/a.py"))
            self.assertEqual(graph.neighbor_files("pkg/b.py").get("pkg/a.py"), 0.6)

    def test_graph_evidence_confidence_constants_preserve_call_edge_values(self) -> None:
        from repo_graph_pack.graph.evidence import (
            DIRECT_FROM_IMPORT_CALL_CONFIDENCE,
            MODULE_MEMBER_IMPORT_CALL_CONFIDENCE,
            SAME_CLASS_SELF_CALL_CONFIDENCE,
            SAME_FILE_DIRECT_CALL_CONFIDENCE,
            clamp_confidence,
        )
        from repo_graph_pack.graph.schema import GraphEdgeKind

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "pkg").mkdir()
            (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
            (root / "pkg" / "a.py").write_text(
                "class A:\n"
                "    def helper(self):\n"
                "        pass\n"
                "    def main(self):\n"
                "        self.helper()\n"
                "\n"
                "def top_helper():\n"
                "    pass\n"
                "\n"
                "def top_main():\n"
                "    top_helper()\n",
                encoding="utf-8",
            )
            (root / "pkg" / "from_import.py").write_text(
                "from pkg.a import top_helper\n"
                "\n"
                "def caller():\n"
                "    top_helper()\n",
                encoding="utf-8",
            )
            (root / "pkg" / "module_import.py").write_text(
                "import pkg.a as a\n"
                "\n"
                "def caller():\n"
                "    a.top_helper()\n",
                encoding="utf-8",
            )

            graph = build_static_repo_graph(root, RetrievalConfig(final_context_k=4))
            call_confidences = {
                (edge.source_id, edge.target_id): edge.confidence
                for outgoing in graph.graph.outgoing.values()
                for edge in outgoing
                if edge.kind == GraphEdgeKind.CALLS
            }

            self.assertEqual(
                call_confidences[("symbol:pkg/a.py:top_main", "symbol:pkg/a.py:top_helper")],
                SAME_FILE_DIRECT_CALL_CONFIDENCE,
            )
            self.assertEqual(
                call_confidences[("symbol:pkg/a.py:A.main", "symbol:pkg/a.py:A.helper")],
                SAME_CLASS_SELF_CALL_CONFIDENCE,
            )
            self.assertEqual(
                call_confidences[("symbol:pkg/from_import.py:caller", "symbol:pkg/a.py:top_helper")],
                DIRECT_FROM_IMPORT_CALL_CONFIDENCE,
            )
            self.assertEqual(
                call_confidences[("symbol:pkg/module_import.py:caller", "symbol:pkg/a.py:top_helper")],
                MODULE_MEMBER_IMPORT_CALL_CONFIDENCE,
            )
            for outgoing in graph.graph.outgoing.values():
                for edge in outgoing:
                    self.assertEqual(edge.confidence, clamp_confidence(edge.confidence))
                    self.assertGreaterEqual(edge.confidence, 0.0)
                    self.assertLessEqual(edge.confidence, 1.0)

    def test_graph_evidence_constants_preserve_test_reference_confidences(self) -> None:
        from repo_graph_pack.graph.evidence import (
            TEST_IMPORTED_SOURCE_CONFIDENCE,
            TEST_PATH_OVERLAP_CONFIDENCE_BASE,
            TEST_PATH_OVERLAP_CONFIDENCE_MAX,
            TEST_PATH_OVERLAP_CONFIDENCE_PER_TOKEN,
            TEST_REVERSE_CONFIDENCE_MULTIPLIER,
        )
        from repo_graph_pack.graph.schema import GraphEdgeKind

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "pkg").mkdir()
            (root / "tests").mkdir()
            (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
            (root / "pkg" / "imported_source.py").write_text(
                "def imported_source():\n"
                "    return None\n",
                encoding="utf-8",
            )
            (root / "pkg" / "overlap_only.py").write_text(
                "def overlap_only():\n"
                "    return None\n",
                encoding="utf-8",
            )
            (root / "tests" / "test_imported_source.py").write_text(
                "from pkg.imported_source import imported_source\n\n"
                "def test_imported_source():\n"
                "    imported_source()\n",
                encoding="utf-8",
            )
            (root / "tests" / "test_overlap_only.py").write_text(
                "def test_overlap_only():\n"
                "    assert True\n",
                encoding="utf-8",
            )

            graph = build_static_repo_graph(root, RetrievalConfig(final_context_k=4))
            test_reference_confidences = {
                (edge.source_id, edge.target_id): edge.confidence
                for outgoing in graph.graph.outgoing.values()
                for edge in outgoing
                if edge.kind == GraphEdgeKind.TEST_REFERENCES
            }

            imported_pair = (
                "file:tests/test_imported_source.py",
                "file:pkg/imported_source.py",
            )
            inferred_pair = (
                "file:tests/test_overlap_only.py",
                "file:pkg/overlap_only.py",
            )
            self.assertEqual(
                test_reference_confidences[imported_pair],
                TEST_IMPORTED_SOURCE_CONFIDENCE,
            )
            self.assertEqual(
                test_reference_confidences[tuple(reversed(imported_pair))],
                TEST_IMPORTED_SOURCE_CONFIDENCE * TEST_REVERSE_CONFIDENCE_MULTIPLIER,
            )
            expected_inferred_confidence = min(
                TEST_PATH_OVERLAP_CONFIDENCE_BASE + (2 * TEST_PATH_OVERLAP_CONFIDENCE_PER_TOKEN),
                TEST_PATH_OVERLAP_CONFIDENCE_MAX,
            )
            self.assertEqual(
                test_reference_confidences[inferred_pair],
                expected_inferred_confidence,
            )

    def test_static_graph_resolves_module_import_member_calls(self) -> None:
        from repo_graph_pack.graph.schema import EdgeProvenance, GraphEdgeKind

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "pkg").mkdir()
            (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
            (root / "pkg" / "a.py").write_text(
                "def top_helper():\n"
                "    pass\n",
                encoding="utf-8",
            )
            (root / "pkg" / "imported.py").write_text(
                "import pkg.a\n"
                "\n"
                "def caller():\n"
                "    pkg.a.top_helper()\n",
                encoding="utf-8",
            )
            (root / "pkg" / "aliased.py").write_text(
                "import pkg.a as a\n"
                "\n"
                "def caller():\n"
                "    a.top_helper()\n",
                encoding="utf-8",
            )
            (root / "pkg" / "from_pkg.py").write_text(
                "from pkg import a\n"
                "\n"
                "def caller():\n"
                "    a.top_helper()\n",
                encoding="utf-8",
            )
            (root / "pkg" / "package_alias.py").write_text(
                "import pkg as p\n"
                "\n"
                "def caller():\n"
                "    p.a.top_helper()\n",
                encoding="utf-8",
            )

            graph = build_static_repo_graph(root, RetrievalConfig(final_context_k=4))
            calls_edges = [
                edge
                for outgoing in graph.graph.outgoing.values()
                for edge in outgoing
                if edge.kind == GraphEdgeKind.CALLS
            ]
            call_pairs = {(edge.source_id, edge.target_id) for edge in calls_edges}
            expected_pairs = {
                ("symbol:pkg/imported.py:caller", "symbol:pkg/a.py:top_helper"),
                ("symbol:pkg/aliased.py:caller", "symbol:pkg/a.py:top_helper"),
                ("symbol:pkg/from_pkg.py:caller", "symbol:pkg/a.py:top_helper"),
                ("symbol:pkg/package_alias.py:caller", "symbol:pkg/a.py:top_helper"),
            }

            self.assertTrue(expected_pairs <= call_pairs)
            for edge in calls_edges:
                if (edge.source_id, edge.target_id) in expected_pairs:
                    self.assertEqual(edge.provenance, EdgeProvenance.EXTRACTED)
                    self.assertGreaterEqual(edge.confidence, 0.80)
                    self.assertLessEqual(edge.confidence, 0.85)

    def test_static_graph_keeps_direct_from_import_call_resolution(self) -> None:
        from repo_graph_pack.graph.schema import GraphEdgeKind

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "pkg").mkdir()
            (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
            (root / "pkg" / "a.py").write_text(
                "def top_helper():\n"
                "    pass\n",
                encoding="utf-8",
            )
            (root / "pkg" / "b.py").write_text(
                "from pkg.a import top_helper\n"
                "\n"
                "def caller():\n"
                "    top_helper()\n",
                encoding="utf-8",
            )

            graph = build_static_repo_graph(root, RetrievalConfig(final_context_k=4))
            matching_edges = [
                edge
                for outgoing in graph.graph.outgoing.values()
                for edge in outgoing
                if edge.kind == GraphEdgeKind.CALLS
                and edge.source_id == "symbol:pkg/b.py:caller"
                and edge.target_id == "symbol:pkg/a.py:top_helper"
            ]

            self.assertEqual(len(matching_edges), 1)
            self.assertEqual(matching_edges[0].confidence, 0.85)

    def test_static_graph_does_not_resolve_unimported_object_method_cross_file(self) -> None:
        from repo_graph_pack.graph.schema import GraphEdgeKind

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "pkg").mkdir()
            (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
            (root / "pkg" / "a.py").write_text(
                "def top_helper():\n"
                "    pass\n",
                encoding="utf-8",
            )
            (root / "pkg" / "b.py").write_text(
                "from pkg.a import top_helper\n"
                "\n"
                "def caller(obj):\n"
                "    obj.top_helper()\n",
                encoding="utf-8",
            )

            graph = build_static_repo_graph(root, RetrievalConfig(final_context_k=4))
            call_pairs = {
                (edge.source_id, edge.target_id)
                for outgoing in graph.graph.outgoing.values()
                for edge in outgoing
                if edge.kind == GraphEdgeKind.CALLS
            }

            self.assertNotIn(
                ("symbol:pkg/b.py:caller", "symbol:pkg/a.py:top_helper"),
                call_pairs,
            )

    def test_static_graph_does_not_resolve_parameter_shadowed_module_alias(self) -> None:
        from repo_graph_pack.graph.schema import GraphEdgeKind

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "pkg").mkdir()
            (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
            (root / "pkg" / "a.py").write_text(
                "def top_helper():\n"
                "    pass\n",
                encoding="utf-8",
            )
            (root / "pkg" / "b.py").write_text(
                "import pkg.a as a\n"
                "\n"
                "def caller(a):\n"
                "    a.top_helper()\n",
                encoding="utf-8",
            )

            graph = build_static_repo_graph(root, RetrievalConfig(final_context_k=4))
            call_pairs = {
                (edge.source_id, edge.target_id)
                for outgoing in graph.graph.outgoing.values()
                for edge in outgoing
                if edge.kind == GraphEdgeKind.CALLS
            }

            self.assertNotIn(
                ("symbol:pkg/b.py:caller", "symbol:pkg/a.py:top_helper"),
                call_pairs,
            )

    def test_static_graph_does_not_resolve_local_shadowed_module_alias(self) -> None:
        from repo_graph_pack.graph.schema import GraphEdgeKind

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "pkg").mkdir()
            (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
            (root / "pkg" / "a.py").write_text(
                "def top_helper():\n"
                "    pass\n",
                encoding="utf-8",
            )
            (root / "pkg" / "b.py").write_text(
                "import pkg.a as a\n"
                "\n"
                "def caller():\n"
                "    a = make_obj()\n"
                "    a.top_helper()\n",
                encoding="utf-8",
            )

            graph = build_static_repo_graph(root, RetrievalConfig(final_context_k=4))
            call_pairs = {
                (edge.source_id, edge.target_id)
                for outgoing in graph.graph.outgoing.values()
                for edge in outgoing
                if edge.kind == GraphEdgeKind.CALLS
            }

            self.assertNotIn(
                ("symbol:pkg/b.py:caller", "symbol:pkg/a.py:top_helper"),
                call_pairs,
            )

    def test_static_graph_resolves_self_calls_to_same_class_method(self) -> None:
        from repo_graph_pack.graph.schema import GraphEdgeKind

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "pkg").mkdir()
            (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
            (root / "pkg" / "a.py").write_text(
                "class First:\n"
                "    def helper(self):\n"
                "        pass\n"
                "    def main(self):\n"
                "        self.helper()\n"
                "\n"
                "class Second:\n"
                "    def helper(self):\n"
                "        pass\n",
                encoding="utf-8",
            )

            graph = build_static_repo_graph(root, RetrievalConfig(final_context_k=4))
            call_pairs = {
                (edge.source_id, edge.target_id)
                for outgoing in graph.graph.outgoing.values()
                for edge in outgoing
                if edge.kind == GraphEdgeKind.CALLS
            }

            self.assertIn(
                ("symbol:pkg/a.py:First.main", "symbol:pkg/a.py:First.helper"),
                call_pairs,
            )
            self.assertNotIn(
                ("symbol:pkg/a.py:First.main", "symbol:pkg/a.py:Second.helper"),
                call_pairs,
            )

    def test_symbol_match_scoring_prefers_exact_qualified_over_partial(self) -> None:
        """Verify symbol match scoring uses AST symbols with correct precedence."""
        from repo_graph_pack.graph.builder import compute_symbol_match_scores
        from repo_graph_pack.graph.task_graph import TaskGraph
        from repo_graph_pack.graph.schema import RepoGraph

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "pkg").mkdir()
            (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
            (root / "pkg" / "target.py").write_text(
                "class Blueprint:\n"
                "    def add_url_rule(self):\n"
                "        pass\n"
                "\n"
                "class BlueprintHelper:\n"
                "    pass\n",
                encoding="utf-8",
            )
            (root / "pkg" / "other.py").write_text(
                "def blueprint_factory():\n"
                "    pass\n",
                encoding="utf-8",
            )

            graph = build_static_repo_graph(root, RetrievalConfig(final_context_k=4))

            task_graph = TaskGraph(
                graph=RepoGraph(),
                test_targets=[],
                test_source_prefixes=[],
                symbol_hints=["Blueprint", "add_url_rule"],
                query_tokens=["blueprint"],
                repo_tokens=[],
            )

            scores, reasons = compute_symbol_match_scores(graph, task_graph)

            self.assertIn("pkg/target.py", scores)
            self.assertGreater(scores["pkg/target.py"], scores.get("pkg/other.py", 0))

            target_reasons = reasons.get("pkg/target.py", [])
            self.assertTrue(
                any("exact" in r for r in target_reasons),
                f"Expected exact match reason, got {target_reasons}"
            )

    def test_ranking_debug_includes_symbol_hints_and_top_files(self) -> None:
        """Verify ranking_debug is included in PreparedContext metadata."""
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "pkg").mkdir()
            (root / "tests").mkdir()
            (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
            (root / "pkg" / "core.py").write_text(
                "class Handler:\n"
                "    def process(self):\n"
                "        pass\n",
                encoding="utf-8",
            )
            (root / "tests" / "test_core.py").write_text(
                "from pkg.core import Handler\n\n"
                "def test_process():\n"
                "    Handler().process()\n",
                encoding="utf-8",
            )

            task = TaskInstance(
                benchmark_name="contextbench",
                task_id="test-1",
                repo="org/repo",
                base_commit="abc123",
                problem_statement="Handler.process should validate input.",
                language="python",
                complexity=TaskComplexity.SIMPLE,
                metadata={
                    "test_commands": ["python3 -m pytest tests/test_core.py::test_process"],
                },
            )
            config = RunConfig(
                benchmark_name="contextbench",
                condition=ConditionName.GRAPH_PACK,
                model_name="opus",
                retrieval=RetrievalConfig(final_context_k=4),
            )

            prepared = GraphPackStrategy().build_initial_context(task, root, config)

            self.assertIn("ranking_debug", prepared.metadata)
            debug = prepared.metadata["ranking_debug"]
            self.assertIn("top_files", debug)
            self.assertIn("symbol_hints", debug)
            self.assertTrue(debug["top_files"])
            self.assertTrue(
                any(artifact.metadata.get("evidence_reasons") for artifact in prepared.retrieved_artifacts),
                "selected graph artifacts should preserve ranking evidence reasons for context reports",
            )

    def test_utility_penalty_applies_only_to_weak_graph_expansion(self) -> None:
        from repo_graph_pack.graph.builder import (
            UTILITY_GRAPH_PENALTY_MULTIPLIER,
            UTILITY_STRONG_LEXICAL_SCORE_THRESHOLD,
            utility_graph_penalty_decision,
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "pkg").mkdir()
            (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
            (root / "pkg" / "feature.py").write_text(
                "def feature():\n"
                "    pass\n",
                encoding="utf-8",
            )
            (root / "pkg" / "utils.py").write_text(
                "def normalize_value(value):\n"
                "    return value\n",
                encoding="utf-8",
            )

            graph = build_static_repo_graph(root, RetrievalConfig(final_context_k=4))

            multiplier, reason = utility_graph_penalty_decision(
                relative_path="pkg/utils.py",
                static_graph=graph,
                graph_reasons=["call_callee:feature"],
                base_score=0.0,
                locality_bonus=0.0,
            )
            self.assertEqual(multiplier, UTILITY_GRAPH_PENALTY_MULTIPLIER)
            self.assertIsNotNone(reason)
            assert reason is not None
            self.assertIn("utility_graph_penalty", reason)

            multiplier, reason = utility_graph_penalty_decision(
                relative_path="pkg/utils.py",
                static_graph=graph,
                graph_reasons=["exact_simple:normalize_value", "call_callee:feature"],
                base_score=0.0,
                locality_bonus=0.0,
            )
            self.assertEqual(multiplier, 1.0)
            self.assertIsNone(reason)

            multiplier, reason = utility_graph_penalty_decision(
                relative_path="pkg/utils.py",
                static_graph=graph,
                graph_reasons=["exact_qualified:Utils.normalize_value", "call_callee:feature"],
                base_score=0.0,
                locality_bonus=0.0,
            )
            self.assertEqual(multiplier, 1.0)
            self.assertIsNone(reason)

            multiplier, reason = utility_graph_penalty_decision(
                relative_path="pkg/utils.py",
                static_graph=graph,
                graph_reasons=["test neighbor:test_feature.py"],
                base_score=0.0,
                locality_bonus=0.0,
            )
            self.assertEqual(multiplier, 1.0)
            self.assertIsNone(reason)

            multiplier, reason = utility_graph_penalty_decision(
                relative_path="pkg/utils.py",
                static_graph=graph,
                graph_reasons=["call_callee:feature"],
                base_score=UTILITY_STRONG_LEXICAL_SCORE_THRESHOLD,
                locality_bonus=0.0,
            )
            self.assertEqual(multiplier, 1.0)
            self.assertIsNone(reason)

            multiplier, reason = utility_graph_penalty_decision(
                relative_path="pkg/utils.py",
                static_graph=graph,
                graph_reasons=["call_callee:feature"],
                base_score=0.0,
                locality_bonus=0.35,
            )
            self.assertEqual(multiplier, 1.0)
            self.assertIsNone(reason)

            multiplier, reason = utility_graph_penalty_decision(
                relative_path="pkg/feature.py",
                static_graph=graph,
                graph_reasons=["call_callee:feature"],
                base_score=0.0,
                locality_bonus=0.0,
            )
            self.assertEqual(multiplier, 1.0)
            self.assertIsNone(reason)

    def test_ranking_debug_includes_utility_penalty_reason(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "pkg").mkdir()
            (root / "tests").mkdir()
            (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
            (root / "pkg" / "core.py").write_text(
                "from pkg.utils import normalize_value\n\n"
                "class Processor:\n"
                "    def run(self, value):\n"
                "        return normalize_value(value)\n",
                encoding="utf-8",
            )
            (root / "pkg" / "utils.py").write_text(
                "def normalize_value(value):\n"
                "    return value.strip()\n",
                encoding="utf-8",
            )
            (root / "tests" / "test_core.py").write_text(
                "from pkg.core import Processor\n\n"
                "def test_processor():\n"
                "    assert Processor().run(' x ') == 'x'\n",
                encoding="utf-8",
            )

            task = TaskInstance(
                benchmark_name="contextbench",
                task_id="utility-debug",
                repo="org/repo",
                base_commit="abc123",
                problem_statement="Processor.run should strip whitespace from empty input.",
                language="python",
                complexity=TaskComplexity.SIMPLE,
                metadata={
                    "test_commands": ["python3 -m pytest tests/test_core.py::test_processor"],
                },
            )
            config = RunConfig(
                benchmark_name="contextbench",
                condition=ConditionName.GRAPH_PACK,
                model_name="opus",
                retrieval=RetrievalConfig(
                    final_context_k=6,
                    max_injected_files=3,
                    max_snippets_per_file=1,
                ),
            )

            prepared = GraphPackStrategy().build_initial_context(task, root, config)
            debug = prepared.metadata["ranking_debug"]
            utils_entry = next(
                entry for entry in debug["top_files"]
                if entry["path"] == "pkg/utils.py"
            )

            self.assertTrue(
                any("utility_graph_penalty" in reason for reason in utils_entry["other_reasons"]),
                utils_entry,
            )

    def test_ast_snippet_interval_includes_selected_line_inside_long_function(self) -> None:
        """Verify snippet intervals include the matched line, not just symbol start."""
        from repo_graph_pack.graph.builder import compute_ast_span_intervals
        from repo_graph_pack.graph.python_ast import extract_python_ast

        code = "\n".join([
            "def long_function():",
            *[f"    line_{i} = {i}" for i in range(1, 100)],
            "    return result",
        ])
        ast_index = extract_python_ast(code, "test.py")

        selected_lines = [50]
        intervals = compute_ast_span_intervals(
            ast_index=ast_index,
            selected_lines=selected_lines,
            line_count=101,
            line_window=12,
        )

        self.assertEqual(len(intervals), 1)
        start, end = intervals[0]
        self.assertLessEqual(start, 50)
        self.assertGreaterEqual(end, 50)
        self.assertLessEqual(end - start + 1, 12 + 5)

    def test_unqualified_symbol_hint_scores_1_0_not_1_5(self) -> None:
        """Verify unqualified hints like 'Blueprint' score 1.0, not 1.5."""
        from repo_graph_pack.graph.builder import compute_symbol_match_scores
        from repo_graph_pack.graph.task_graph import TaskGraph
        from repo_graph_pack.graph.schema import RepoGraph

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "pkg").mkdir()
            (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
            (root / "pkg" / "target.py").write_text(
                "class Blueprint:\n"
                "    pass\n",
                encoding="utf-8",
            )

            graph = build_static_repo_graph(root, RetrievalConfig(final_context_k=4))

            task_graph = TaskGraph(
                graph=RepoGraph(),
                test_targets=[],
                test_source_prefixes=[],
                symbol_hints=["Blueprint"],
                query_tokens=[],
                repo_tokens=[],
            )

            scores, reasons = compute_symbol_match_scores(graph, task_graph)

            self.assertIn("pkg/target.py", scores)
            self.assertEqual(scores["pkg/target.py"], 1.0)
            self.assertTrue(
                any("exact_simple" in r for r in reasons.get("pkg/target.py", [])),
                f"Expected exact_simple reason, got {reasons.get('pkg/target.py', [])}"
            )

    def test_qualified_symbol_hint_includes_exact_qualified_reason(self) -> None:
        """Verify qualified hints like 'Blueprint.add_url' include exact_qualified reason."""
        from repo_graph_pack.graph.builder import compute_symbol_match_scores
        from repo_graph_pack.graph.task_graph import TaskGraph
        from repo_graph_pack.graph.schema import RepoGraph

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "pkg").mkdir()
            (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
            (root / "pkg" / "target.py").write_text(
                "class Blueprint:\n"
                "    def add_url(self):\n"
                "        pass\n",
                encoding="utf-8",
            )

            graph = build_static_repo_graph(root, RetrievalConfig(final_context_k=4))

            task_graph = TaskGraph(
                graph=RepoGraph(),
                test_targets=[],
                test_source_prefixes=[],
                symbol_hints=["Blueprint.add_url"],
                query_tokens=[],
                repo_tokens=[],
            )

            scores, reasons = compute_symbol_match_scores(graph, task_graph)

            self.assertIn("pkg/target.py", scores)
            self.assertGreaterEqual(scores["pkg/target.py"], 1.5)
            self.assertTrue(
                any("exact_qualified" in r for r in reasons.get("pkg/target.py", [])),
                f"Expected exact_qualified reason, got {reasons.get('pkg/target.py', [])}"
            )

    def test_call_expansion_boosts_callee_files(self) -> None:
        """Verify call expansion boosts files connected by high-confidence CALLS edges."""
        from repo_graph_pack.graph.builder import expand_by_call_graph

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "pkg").mkdir()
            (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
            (root / "pkg" / "main.py").write_text(
                "from pkg.helper import do_work\n"
                "\n"
                "def process():\n"
                "    do_work()\n",
                encoding="utf-8",
            )
            (root / "pkg" / "helper.py").write_text(
                "def do_work():\n"
                "    pass\n",
                encoding="utf-8",
            )

            graph = build_static_repo_graph(root, RetrievalConfig(final_context_k=4))

            seed_scores = {"pkg/main.py": 1.0}
            expanded, reasons = expand_by_call_graph(
                static_graph=graph,
                seed_scores=seed_scores,
                min_confidence=0.5,
            )

            self.assertIn("pkg/helper.py", expanded)
            self.assertGreater(expanded["pkg/helper.py"], 0.0)
            self.assertTrue(
                any("call_callee" in r for r in reasons.get("pkg/helper.py", [])),
                f"Expected call_callee reason, got {reasons.get('pkg/helper.py', [])}"
            )

    def test_call_expansion_skips_low_confidence_edges(self) -> None:
        """Verify call expansion skips edges below confidence threshold."""
        from repo_graph_pack.graph.builder import expand_by_call_graph
        from repo_graph_pack.graph.schema import GraphEdgeKind

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "pkg").mkdir()
            (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
            (root / "pkg" / "main.py").write_text(
                "from pkg.helper import do_work\n"
                "\n"
                "def process():\n"
                "    do_work()\n",
                encoding="utf-8",
            )
            (root / "pkg" / "helper.py").write_text(
                "def do_work():\n"
                "    pass\n",
                encoding="utf-8",
            )

            graph = build_static_repo_graph(root, RetrievalConfig(final_context_k=4))

            for edges in graph.graph.outgoing.values():
                for edge in edges:
                    if edge.kind == GraphEdgeKind.CALLS:
                        edge.confidence = 0.4

            seed_scores = {"pkg/main.py": 1.0}
            expanded, _ = expand_by_call_graph(
                static_graph=graph,
                seed_scores=seed_scores,
                min_confidence=0.5,
            )

            self.assertNotIn(
                "pkg/helper.py",
                expanded,
                "Low-confidence CALLS edge (0.4) should be skipped with min_confidence=0.5"
            )


if __name__ == "__main__":
    unittest.main()
