from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from repo_graph_pack.config import RetrievalConfig
from repo_graph_pack.graph.evidence import (
    CONTAINS_EDGE_CONFIDENCE,
    CONTAINS_EDGE_WEIGHT,
    DEFAULT_EDGE_CONFIDENCE,
    DIRECT_FROM_IMPORT_CALL_CONFIDENCE,
    FILE_IMPORTED_BY_EDGE_WEIGHT,
    FILE_IMPORT_EDGE_CONFIDENCE,
    FILE_IMPORT_EDGE_WEIGHT,
    MODULE_MEMBER_IMPORT_CALL_CONFIDENCE,
    SAME_CLASS_SELF_CALL_CONFIDENCE,
    SAME_FILE_DIRECT_CALL_CONFIDENCE,
    TEST_GENERIC_SUPPORT_SOURCE_WEIGHT,
    TEST_IMPORTED_SOURCE_CONFIDENCE,
    TEST_IMPORTED_SOURCE_WEIGHT,
    TEST_PATH_OVERLAP_CONFIDENCE_BASE,
    TEST_PATH_OVERLAP_CONFIDENCE_MAX,
    TEST_PATH_OVERLAP_CONFIDENCE_PER_TOKEN,
    TEST_PATH_OVERLAP_WEIGHT_BASE,
    TEST_PATH_OVERLAP_WEIGHT_PER_TOKEN,
    TEST_REVERSE_CONFIDENCE_MULTIPLIER,
    TEST_REVERSE_REFERENCE_WEIGHT_MIN,
    TEST_REVERSE_REFERENCE_WEIGHT_MULTIPLIER,
    clamp_confidence,
)
from repo_graph_pack.graph.schema import EdgeProvenance, GraphEdge, GraphEdgeKind, GraphNode, GraphNodeKind, RepoGraph
from repo_graph_pack.graph.python_ast import PythonAstIndex, PythonImport, PythonSymbol, extract_python_ast
from repo_graph_pack.retrieval.lexical import IndexedDocument, dedupe_preserve_order, index_workspace, is_test_like_path, split_identifier


PYTHON_SYMBOL_PATTERN = re.compile(r"^\s*(?:async\s+def|def|class)\s+([A-Za-z_][A-Za-z0-9_]*)", re.M)
PYTHON_FROM_IMPORT_PATTERN = re.compile(r"^\s*from\s+([A-Za-z_\.][A-Za-z0-9_\.]*)\s+import\s+", re.M)
PYTHON_IMPORT_PATTERN = re.compile(r"^\s*import\s+([A-Za-z_][A-Za-z0-9_\., ]*)", re.M)
GENERIC_PATH_STOPWORDS = {"py", "src", "lib", "tests", "test", "__init__"}


@dataclass(slots=True)
class StaticRepoGraph:
    graph: RepoGraph
    documents: dict[str, IndexedDocument]
    file_tokens: dict[str, set[str]]
    symbol_tokens: dict[str, set[str]]
    token_to_files: dict[str, set[str]]
    token_to_symbol_files: dict[str, set[str]]
    import_edges: dict[str, set[str]]
    reverse_import_edges: dict[str, set[str]]
    test_links: dict[str, set[str]]
    file_neighbor_weights: dict[str, dict[str, float]] = field(default_factory=dict)
    ast_index: dict[str, PythonAstIndex] = field(default_factory=dict)
    symbol_index: dict[str, list[PythonSymbol]] = field(default_factory=dict)

    def neighbor_files(self, file_path: str) -> dict[str, float]:
        return dict(self.file_neighbor_weights.get(file_path, {}))


@dataclass(slots=True)
class ImportedSymbolBinding:
    target_path: str
    imported_name: str


@dataclass(slots=True)
class ModuleImportBinding:
    module_name: str


def build_static_repo_graph(
    workspace: Path,
    config: RetrievalConfig,
) -> StaticRepoGraph:
    documents = {
        doc.relative_path: doc
        for doc in index_workspace(workspace=workspace, config=config)
    }
    graph = RepoGraph()
    file_tokens: dict[str, set[str]] = {}
    symbol_tokens: dict[str, set[str]] = {}
    token_to_files: dict[str, set[str]] = defaultdict(set)
    token_to_symbol_files: dict[str, set[str]] = defaultdict(set)
    import_edges: dict[str, set[str]] = defaultdict(set)
    reverse_import_edges: dict[str, set[str]] = defaultdict(set)
    test_links: dict[str, set[str]] = defaultdict(set)
    file_neighbor_weights: dict[str, dict[str, float]] = defaultdict(dict)

    module_index = build_python_module_index(documents)
    ast_index_map: dict[str, PythonAstIndex] = {}
    symbol_index_map: dict[str, list[PythonSymbol]] = {}

    for relative_path, doc in documents.items():
        graph.add_node(
            GraphNode(
                node_id=file_node_id(relative_path),
                kind=GraphNodeKind.FILE,
                label=relative_path,
                metadata={"is_test": is_test_like_path(relative_path)},
            )
        )
        file_token_set = set(tokens_for_path(relative_path))
        file_tokens[relative_path] = file_token_set
        for token in file_token_set:
            token_to_files[token].add(relative_path)

        symbols, ast_idx = extract_symbols_with_ast(relative_path, doc.text)
        if ast_idx is not None:
            ast_index_map[relative_path] = ast_idx
            symbol_index_map[relative_path] = ast_idx.symbols

        for symbol in symbols:
            symbol_id = symbol_node_id(relative_path, symbol.qualified_name)
            graph.add_node(
                GraphNode(
                    node_id=symbol_id,
                    kind=GraphNodeKind.SYMBOL,
                    label=symbol.simple_name,
                    metadata={
                        "file_path": relative_path,
                        "qualified_name": symbol.qualified_name,
                        "kind": symbol.kind,
                        "start_line": symbol.start_line,
                        "end_line": symbol.end_line,
                        "parent_symbol": symbol.parent_symbol,
                        "decorators": symbol.decorators,
                    },
                )
            )
            graph.add_edge(
                GraphEdge(
                    source_id=file_node_id(relative_path),
                    target_id=symbol_id,
                    kind=GraphEdgeKind.CONTAINS,
                    weight=CONTAINS_EDGE_WEIGHT,
                    provenance=EdgeProvenance.EXTRACTED,
                    confidence=CONTAINS_EDGE_CONFIDENCE,
                )
            )
            for token in tokens_for_symbol(symbol.simple_name):
                symbol_tokens.setdefault(relative_path, set()).add(token)
                token_to_symbol_files[token].add(relative_path)
            for token in tokens_for_symbol(symbol.qualified_name):
                symbol_tokens.setdefault(relative_path, set()).add(token)
                token_to_symbol_files[token].add(relative_path)

    for relative_path, doc in documents.items():
        imported_files = resolve_imported_files(
            current_path=relative_path,
            text=doc.text,
            module_index=module_index,
        )
        for imported_path in imported_files:
            if imported_path not in documents:
                continue
            add_file_neighbor(
                graph=graph,
                file_neighbor_weights=file_neighbor_weights,
                source_path=relative_path,
                target_path=imported_path,
                kind=GraphEdgeKind.IMPORTS,
                weight=FILE_IMPORT_EDGE_WEIGHT,
                provenance=EdgeProvenance.EXTRACTED,
                confidence=FILE_IMPORT_EDGE_CONFIDENCE,
            )
            add_file_neighbor(
                graph=graph,
                file_neighbor_weights=file_neighbor_weights,
                source_path=imported_path,
                target_path=relative_path,
                kind=GraphEdgeKind.IMPORTED_BY,
                weight=FILE_IMPORTED_BY_EDGE_WEIGHT,
                provenance=EdgeProvenance.EXTRACTED,
                confidence=FILE_IMPORT_EDGE_CONFIDENCE,
            )
            import_edges[relative_path].add(imported_path)
            reverse_import_edges[imported_path].add(relative_path)

    for relative_path, ast_idx in ast_index_map.items():
        add_call_edges_from_ast(
            graph=graph,
            relative_path=relative_path,
            ast_index=ast_idx,
            documents=documents,
            module_index=module_index,
            ast_index_map=ast_index_map,
        )

    for relative_path in documents:
        if not is_test_like_path(relative_path):
            continue
        for target_path, link_info in infer_test_links(
            test_path=relative_path,
            documents=documents,
            imported_files=import_edges.get(relative_path, set()),
        ).items():
            weight = link_info["weight"]
            provenance = link_info["provenance"]
            confidence = link_info["confidence"]
            add_file_neighbor(
                graph=graph,
                file_neighbor_weights=file_neighbor_weights,
                source_path=relative_path,
                target_path=target_path,
                kind=GraphEdgeKind.TEST_REFERENCES,
                weight=weight,
                provenance=provenance,
                confidence=confidence,
            )
            add_file_neighbor(
                graph=graph,
                file_neighbor_weights=file_neighbor_weights,
                source_path=target_path,
                target_path=relative_path,
                kind=GraphEdgeKind.TEST_REFERENCES,
                weight=max(
                    TEST_REVERSE_REFERENCE_WEIGHT_MIN,
                    weight * TEST_REVERSE_REFERENCE_WEIGHT_MULTIPLIER,
                ),
                provenance=provenance,
                confidence=clamp_confidence(
                    confidence * TEST_REVERSE_CONFIDENCE_MULTIPLIER
                ),
            )
            test_links[relative_path].add(target_path)

    return StaticRepoGraph(
        graph=graph,
        documents=documents,
        file_tokens=file_tokens,
        symbol_tokens=symbol_tokens,
        token_to_files=dict(token_to_files),
        token_to_symbol_files=dict(token_to_symbol_files),
        import_edges={path: set(targets) for path, targets in import_edges.items()},
        reverse_import_edges={path: set(targets) for path, targets in reverse_import_edges.items()},
        test_links={path: set(targets) for path, targets in test_links.items()},
        file_neighbor_weights={path: dict(weights) for path, weights in file_neighbor_weights.items()},
        ast_index=ast_index_map,
        symbol_index=symbol_index_map,
    )


def add_file_neighbor(
    graph: RepoGraph,
    file_neighbor_weights: dict[str, dict[str, float]],
    source_path: str,
    target_path: str,
    kind: GraphEdgeKind,
    weight: float,
    provenance: EdgeProvenance = EdgeProvenance.EXTRACTED,
    confidence: float = DEFAULT_EDGE_CONFIDENCE,
) -> None:
    source_id = file_node_id(source_path)
    target_id = file_node_id(target_path)
    if source_id not in graph.nodes or target_id not in graph.nodes:
        return
    graph.add_edge(
        GraphEdge(
            source_id=source_id,
            target_id=target_id,
            kind=kind,
            weight=weight,
            provenance=provenance,
            confidence=clamp_confidence(confidence),
        )
    )
    existing = file_neighbor_weights.setdefault(source_path, {}).get(target_path, 0.0)
    file_neighbor_weights[source_path][target_path] = max(existing, weight)


def build_python_module_index(documents: dict[str, IndexedDocument]) -> dict[str, str]:
    index: dict[str, str] = {}
    for relative_path in documents:
        if not relative_path.endswith(".py"):
            continue
        module_name = relative_path[:-3].replace("/", ".")
        if module_name.endswith(".__init__"):
            module_name = module_name[: -len(".__init__")]
        index[module_name] = relative_path
    return index


def resolve_imported_files(
    current_path: str,
    text: str,
    module_index: dict[str, str],
) -> set[str]:
    imported: set[str] = set()
    if not current_path.endswith(".py"):
        return imported

    current_module = python_module_name_for_path(current_path)

    for module_name in extract_python_import_modules(text):
        resolved = resolve_module_name(current_module, module_name, module_index)
        if resolved is not None:
            imported.add(resolved)
    return imported


def python_module_name_for_path(relative_path: str) -> str:
    module_name = relative_path[:-3].replace("/", ".")
    if module_name.endswith(".__init__"):
        module_name = module_name[: -len(".__init__")]
    return module_name


def expand_relative_module_name(current_module: str, import_name: str) -> str:
    module_name = import_name
    if import_name.startswith("."):
        levels_up = len(import_name) - len(import_name.lstrip("."))
        remainder = import_name.lstrip(".")
        current_parts = current_module.split(".")
        anchor = current_parts[:-levels_up] if levels_up <= len(current_parts) else []
        if remainder:
            module_name = ".".join([*anchor, remainder])
        else:
            module_name = ".".join(anchor)
    return module_name


def resolve_module_name(
    current_module: str,
    import_name: str,
    module_index: dict[str, str],
) -> str | None:
    module_name = expand_relative_module_name(current_module, import_name)
    if module_name in module_index:
        return module_index[module_name]

    parts = module_name.split(".")
    while parts:
        candidate = ".".join(parts)
        if candidate in module_index:
            return module_index[candidate]
        parts.pop()
    return None


def extract_python_import_modules(text: str) -> list[str]:
    modules: list[str] = []
    for match in PYTHON_FROM_IMPORT_PATTERN.finditer(text):
        modules.append(match.group(1))
    for match in PYTHON_IMPORT_PATTERN.finditer(text):
        raw = match.group(1)
        for chunk in raw.split(","):
            module = chunk.strip().split(" as ", 1)[0].strip()
            if module:
                modules.append(module)
    return dedupe_preserve_order(modules)


def extract_symbol_names(relative_path: str, text: str) -> list[str]:
    """Extract symbol names (backwards-compatible wrapper)."""
    symbols, _ = extract_symbols_with_ast(relative_path, text)
    return dedupe_preserve_order(s.simple_name for s in symbols)


def infer_test_links(
    test_path: str,
    documents: dict[str, IndexedDocument],
    imported_files: set[str],
) -> dict[str, dict[str, float | EdgeProvenance]]:
    links: dict[str, dict[str, float | EdgeProvenance]] = {}

    for imported_path in imported_files:
        if imported_path == test_path or is_test_like_path(imported_path):
            continue
        weight = (
            TEST_GENERIC_SUPPORT_SOURCE_WEIGHT
            if is_generic_support_file(imported_path)
            else TEST_IMPORTED_SOURCE_WEIGHT
        )
        if imported_path not in links or links[imported_path]["weight"] < weight:
            links[imported_path] = {
                "weight": weight,
                "provenance": EdgeProvenance.EXTRACTED,
                "confidence": TEST_IMPORTED_SOURCE_CONFIDENCE,
            }

    test_tokens = overlap_tokens_for_test_link(test_path)
    for other_path in documents:
        if other_path == test_path or is_test_like_path(other_path):
            continue
        if is_generic_support_file(other_path):
            continue
        overlap = test_tokens & overlap_tokens_for_test_link(other_path)
        if not overlap:
            continue
        weight = TEST_PATH_OVERLAP_WEIGHT_BASE + (
            TEST_PATH_OVERLAP_WEIGHT_PER_TOKEN * len(overlap)
        )
        confidence = TEST_PATH_OVERLAP_CONFIDENCE_BASE + (
            TEST_PATH_OVERLAP_CONFIDENCE_PER_TOKEN * len(overlap)
        )
        if other_path not in links or links[other_path]["weight"] < weight:
            links[other_path] = {
                "weight": weight,
                "provenance": EdgeProvenance.INFERRED,
                "confidence": min(confidence, TEST_PATH_OVERLAP_CONFIDENCE_MAX),
            }
    return links


def file_node_id(relative_path: str) -> str:
    return f"file:{relative_path}"


def symbol_node_id(relative_path: str, symbol_name: str) -> str:
    return f"symbol:{relative_path}:{symbol_name}"


def tokens_for_path(relative_path: str) -> list[str]:
    tokens: list[str] = []
    for chunk in relative_path.replace("\\", "/").split("/"):
        stem = Path(chunk).stem.lower()
        if len(stem) >= 2:
            tokens.append(stem)
            tokens.extend(split_identifier(stem))
    return dedupe_preserve_order(
        token for token in tokens if token and token not in GENERIC_PATH_STOPWORDS
    )


def tokens_for_symbol(symbol_name: str) -> list[str]:
    base = symbol_name.lower()
    return dedupe_preserve_order([base, *split_identifier(base)])


def overlap_tokens_for_test_link(relative_path: str) -> set[str]:
    parts = relative_path.replace("\\", "/").split("/")
    tokens = tokens_for_path(relative_path)
    root_tokens = set()
    if parts:
        root_stem = Path(parts[0]).stem.lower()
        root_tokens.update({root_stem, *split_identifier(root_stem)})
    return set(tokens) - GENERIC_PATH_STOPWORDS - root_tokens


def extract_symbols_with_ast(
    relative_path: str,
    text: str,
) -> tuple[list[PythonSymbol], PythonAstIndex | None]:
    """Extract symbols using AST, with regex fallback on failure."""
    if not relative_path.endswith(".py"):
        return [], None

    ast_index = extract_python_ast(text, relative_path)

    if ast_index.symbols:
        return ast_index.symbols, ast_index

    regex_names = extract_symbol_names_regex(relative_path, text)
    fallback_symbols = [
        PythonSymbol(
            qualified_name=name,
            simple_name=name,
            kind="unknown",
            file_path=relative_path,
            start_line=0,
            end_line=0,
            parent_symbol=None,
            decorators=[],
            docstring=None,
        )
        for name in regex_names
    ]
    return fallback_symbols, None


def extract_symbol_names_regex(relative_path: str, text: str) -> list[str]:
    """Regex-based symbol extraction (fallback)."""
    if not relative_path.endswith(".py"):
        return []
    return dedupe_preserve_order(
        match.group(1)
        for match in PYTHON_SYMBOL_PATTERN.finditer(text)
    )


def add_call_edges_from_ast(
    graph: RepoGraph,
    relative_path: str,
    ast_index: PythonAstIndex,
    documents: dict[str, IndexedDocument],
    module_index: dict[str, str],
    ast_index_map: dict[str, PythonAstIndex],
) -> None:
    """Add CALLS edges based on AST call extraction.

    All CALLS edges are symbol-to-symbol. This does NOT update
    file_neighbor_weights (ranking-neutral for Batch 1).
    """
    symbols_by_simple: dict[str, list[PythonSymbol]] = {}
    symbols_by_qualified = {s.qualified_name: s for s in ast_index.symbols}
    for symbol in ast_index.symbols:
        symbols_by_simple.setdefault(symbol.simple_name, []).append(symbol)
    imported_symbols, module_imports = build_import_call_bindings(
        current_module=python_module_name_for_path(relative_path),
        imports=ast_index.imports,
        module_index=module_index,
    )

    for call in ast_index.calls:
        caller_qualified = call.caller_qualified
        caller_node = symbol_node_id(relative_path, caller_qualified)
        if caller_node not in graph.nodes:
            continue

        callee_qualified = resolve_same_file_call_target(
            call=call,
            symbols_by_simple=symbols_by_simple,
            symbols_by_qualified=symbols_by_qualified,
        )
        if callee_qualified is not None:
            confidence = (
                SAME_CLASS_SELF_CALL_CONFIDENCE
                if call.receiver in {"self", "cls"}
                else SAME_FILE_DIRECT_CALL_CONFIDENCE
            )
            callee_node = symbol_node_id(relative_path, callee_qualified)
            if callee_node in graph.nodes:
                graph.add_edge(
                    GraphEdge(
                        source_id=caller_node,
                        target_id=callee_node,
                        kind=GraphEdgeKind.CALLS,
                        weight=confidence,
                        provenance=EdgeProvenance.EXTRACTED,
                        confidence=confidence,
                    )
                )
            continue

        module_member_target = resolve_imported_module_member_call_target(
            call_receiver=call.receiver,
            callee_name=call.callee_name,
            shadowed_names=call.local_names,
            module_imports=module_imports,
            module_index=module_index,
            ast_index_map=ast_index_map,
        )
        if module_member_target is not None:
            target_path, callee_qualified = module_member_target
            if target_path != relative_path and target_path in documents:
                callee_node = symbol_node_id(target_path, callee_qualified)
                if callee_node in graph.nodes:
                    graph.add_edge(
                        GraphEdge(
                            source_id=caller_node,
                            target_id=callee_node,
                            kind=GraphEdgeKind.CALLS,
                            weight=MODULE_MEMBER_IMPORT_CALL_CONFIDENCE,
                            provenance=EdgeProvenance.EXTRACTED,
                            confidence=MODULE_MEMBER_IMPORT_CALL_CONFIDENCE,
                        )
                    )
            continue

        if (
            not call.is_method_call
            and call.callee_name in imported_symbols
            and call.callee_name not in call.local_names
        ):
            binding = imported_symbols[call.callee_name]
            target_path = binding.target_path
            if target_path != relative_path and target_path in documents:
                target_ast = ast_index_map.get(target_path)
                if target_ast:
                    callee_qualified = resolve_imported_call_target(
                        callee_name=binding.imported_name,
                        target_symbols=target_ast.symbols,
                    )
                    if callee_qualified is not None:
                        callee_node = symbol_node_id(target_path, callee_qualified)
                    else:
                        callee_node = ""
                    if callee_node and callee_node in graph.nodes:
                        graph.add_edge(
                            GraphEdge(
                                source_id=caller_node,
                                target_id=callee_node,
                                kind=GraphEdgeKind.CALLS,
                                weight=DIRECT_FROM_IMPORT_CALL_CONFIDENCE,
                                provenance=EdgeProvenance.EXTRACTED,
                                confidence=DIRECT_FROM_IMPORT_CALL_CONFIDENCE,
                            )
                        )


def build_import_call_bindings(
    current_module: str,
    imports: list[PythonImport],
    module_index: dict[str, str],
) -> tuple[dict[str, ImportedSymbolBinding], dict[str, ModuleImportBinding]]:
    imported_symbols: dict[str, ImportedSymbolBinding] = {}
    module_imports: dict[str, ModuleImportBinding] = {}

    for imp in imports:
        if imp.is_from_import:
            if not imp.name or imp.name == "*":
                continue

            local_name = imp.alias or imp.name
            target_path = resolve_module_name(current_module, imp.module, module_index)
            if target_path:
                imported_symbols[local_name] = ImportedSymbolBinding(
                    target_path=target_path,
                    imported_name=imp.name,
                )

            base_module = expand_relative_module_name(current_module, imp.module)
            imported_module = f"{base_module}.{imp.name}" if base_module else imp.name
            if imported_module in module_index:
                module_imports[local_name] = ModuleImportBinding(
                    module_name=imported_module
                )
            continue

        module_name = expand_relative_module_name(current_module, imp.module)
        if module_name not in module_index:
            continue
        local_name = imp.alias or module_name
        module_imports[local_name] = ModuleImportBinding(module_name=module_name)

    return imported_symbols, module_imports


def resolve_imported_module_member_call_target(
    call_receiver: str | None,
    callee_name: str,
    shadowed_names: set[str],
    module_imports: dict[str, ModuleImportBinding],
    module_index: dict[str, str],
    ast_index_map: dict[str, PythonAstIndex],
) -> tuple[str, str] | None:
    if not call_receiver:
        return None
    receiver_root = call_receiver.split(".", 1)[0]
    if receiver_root in shadowed_names:
        return None

    sorted_imports = sorted(
        module_imports.items(),
        key=lambda item: len(item[0]),
        reverse=True,
    )
    for alias, binding in sorted_imports:
        if call_receiver != alias and not call_receiver.startswith(f"{alias}."):
            continue

        suffix = call_receiver[len(alias):].lstrip(".")
        target_module = f"{binding.module_name}.{suffix}" if suffix else binding.module_name
        target_path = module_index.get(target_module)
        if target_path is None:
            continue
        target_ast = ast_index_map.get(target_path)
        if target_ast is None:
            continue
        callee_qualified = resolve_imported_call_target(
            callee_name=callee_name,
            target_symbols=target_ast.symbols,
        )
        if callee_qualified is not None:
            return target_path, callee_qualified

    return None


def resolve_same_file_call_target(
    call,
    symbols_by_simple: dict[str, list[PythonSymbol]],
    symbols_by_qualified: dict[str, PythonSymbol],
) -> str | None:
    if call.receiver in {"self", "cls"}:
        if "." not in call.caller_qualified:
            return None
        owner = call.caller_qualified.rsplit(".", 1)[0]
        candidate = f"{owner}.{call.callee_name}"
        return candidate if candidate in symbols_by_qualified else None
    if call.is_method_call:
        return None

    candidates = symbols_by_simple.get(call.callee_name, [])
    if not candidates:
        return None
    module_level = [symbol for symbol in candidates if symbol.parent_symbol is None]
    if len(module_level) == 1:
        return module_level[0].qualified_name
    if len(candidates) == 1:
        return candidates[0].qualified_name
    return None


def resolve_imported_call_target(
    callee_name: str,
    target_symbols: list[PythonSymbol],
) -> str | None:
    candidates = [symbol for symbol in target_symbols if symbol.simple_name == callee_name]
    if not candidates:
        return None
    module_level = [symbol for symbol in candidates if symbol.parent_symbol is None]
    if len(module_level) == 1:
        return module_level[0].qualified_name
    if len(candidates) == 1:
        return candidates[0].qualified_name
    return None


def is_generic_support_file(relative_path: str) -> bool:
    lowered = relative_path.lower()
    parts = lowered.split("/")
    name = parts[-1]
    if name == "__init__.py" and len(parts) <= 3:
        return True
    if name in {"exceptions.py", "warnings.py", "utils.py"}:
        return True
    if "utils" in parts[:-1]:
        return True
    return False
