"""Extract symbols and calls from Python source using AST.

This module provides AST-based extraction of:
- Classes (with line spans)
- Functions (with line spans)
- Methods (within classes)
- Async functions
- Decorators
- Imports (regular and from)
- Same-file calls
- Dotted call qualifiers
"""
from __future__ import annotations

import ast
from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class PythonSymbol:
    """A symbol (class, function, method) extracted from Python source."""

    qualified_name: str
    simple_name: str
    kind: str  # "class" | "function" | "method" | "async_function"
    file_path: str
    start_line: int
    end_line: int
    parent_symbol: str | None = None
    decorators: list[str] = field(default_factory=list)
    docstring: str | None = None


@dataclass(slots=True)
class PythonImport:
    """An import statement extracted from Python source."""

    module: str
    name: str | None
    alias: str | None
    is_from_import: bool
    line: int


@dataclass(slots=True)
class PythonCall:
    """A function/method call extracted from Python source."""

    caller_qualified: str
    callee_name: str
    line: int
    is_method_call: bool
    receiver: str | None
    dotted_name: str | None = None
    local_names: set[str] = field(default_factory=set)


@dataclass(slots=True)
class PythonAstIndex:
    """Complete AST extraction results for a Python file."""

    file_path: str
    symbols: list[PythonSymbol] = field(default_factory=list)
    imports: list[PythonImport] = field(default_factory=list)
    calls: list[PythonCall] = field(default_factory=list)


class SymbolVisitor(ast.NodeVisitor):
    """First pass: extract all symbol definitions (classes, functions, methods)."""

    def __init__(self, file_path: str):
        self.file_path = file_path
        self.symbols: list[PythonSymbol] = []
        self.class_stack: list[str] = []

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        parent = self.class_stack[-1] if self.class_stack else None
        if parent:
            qualified = f"{parent}.{node.name}"
        else:
            qualified = node.name

        self.symbols.append(
            PythonSymbol(
                qualified_name=qualified,
                simple_name=node.name,
                kind="class",
                file_path=self.file_path,
                start_line=node.lineno,
                end_line=node.end_lineno or node.lineno,
                parent_symbol=parent,
                decorators=[self._decorator_name(d) for d in node.decorator_list],
                docstring=self._get_docstring(node),
            )
        )

        self.class_stack.append(qualified)
        self.generic_visit(node)
        self.class_stack.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_function(node, is_async=False)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_function(node, is_async=True)

    def _visit_function(
        self, node: ast.FunctionDef | ast.AsyncFunctionDef, is_async: bool
    ) -> None:
        parent = self.class_stack[-1] if self.class_stack else None

        if parent:
            qualified = f"{parent}.{node.name}"
            kind = "method"
        else:
            qualified = node.name
            kind = "async_function" if is_async else "function"

        self.symbols.append(
            PythonSymbol(
                qualified_name=qualified,
                simple_name=node.name,
                kind=kind,
                file_path=self.file_path,
                start_line=node.lineno,
                end_line=node.end_lineno or node.lineno,
                parent_symbol=parent,
                decorators=[self._decorator_name(d) for d in node.decorator_list],
                docstring=self._get_docstring(node),
            )
        )

        self.generic_visit(node)

    def _decorator_name(self, node: ast.expr) -> str:
        if isinstance(node, ast.Name):
            return node.id
        elif isinstance(node, ast.Attribute):
            parts = []
            current: ast.expr = node
            while isinstance(current, ast.Attribute):
                parts.append(current.attr)
                current = current.value
            if isinstance(current, ast.Name):
                parts.append(current.id)
            return ".".join(reversed(parts))
        elif isinstance(node, ast.Call):
            return self._decorator_name(node.func)
        return "<unknown>"

    def _get_docstring(self, node: ast.AST) -> str | None:
        try:
            docstring = ast.get_docstring(node)
            if docstring:
                first_line = docstring.split("\n")[0].strip()
                return first_line[:200] if len(first_line) > 200 else first_line
            return None
        except Exception:
            return None


class ImportVisitor(ast.NodeVisitor):
    """Extract import statements."""

    def __init__(self):
        self.imports: list[PythonImport] = []

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            self.imports.append(
                PythonImport(
                    module=alias.name,
                    name=None,
                    alias=alias.asname,
                    is_from_import=False,
                    line=node.lineno,
                )
            )

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        module = node.module or ""
        for alias in node.names:
            self.imports.append(
                PythonImport(
                    module=module,
                    name=alias.name,
                    alias=alias.asname,
                    is_from_import=True,
                    line=node.lineno,
                )
            )


class CallVisitor(ast.NodeVisitor):
    """Second pass: extract function calls within function bodies."""

    def __init__(self, symbol_names: set[str]):
        self.symbol_names = symbol_names
        self.function_stack: list[str] = []
        self.class_stack: list[str] = []
        self.local_names_stack: list[set[str]] = []
        self.calls: list[PythonCall] = []

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        parent = self.class_stack[-1] if self.class_stack else None
        qualified = f"{parent}.{node.name}" if parent else node.name
        self.class_stack.append(qualified)
        self.generic_visit(node)
        self.class_stack.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_function_body(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_function_body(node)

    def _visit_function_body(
        self, node: ast.FunctionDef | ast.AsyncFunctionDef
    ) -> None:
        if self.class_stack:
            qualified = f"{self.class_stack[-1]}.{node.name}"
        else:
            qualified = node.name
        local_names = self._collect_function_local_names(node)
        self.function_stack.append(qualified)
        self.local_names_stack.append(local_names)
        self.generic_visit(node)
        self.local_names_stack.pop()
        self.function_stack.pop()

    def visit_Call(self, node: ast.Call) -> None:
        if not self.function_stack:
            self.generic_visit(node)
            return

        callee_name, is_method, receiver, dotted_name = self._get_call_info(node.func)

        if callee_name:
            self.calls.append(
                PythonCall(
                    caller_qualified=self.function_stack[-1],
                    callee_name=callee_name,
                    line=node.lineno,
                    is_method_call=is_method,
                    receiver=receiver,
                    dotted_name=dotted_name,
                    local_names=(
                        set(self.local_names_stack[-1])
                        if self.local_names_stack
                        else set()
                    ),
                )
            )

        self.generic_visit(node)

    def _get_call_info(
        self, node: ast.expr
    ) -> tuple[str | None, bool, str | None, str | None]:
        if isinstance(node, ast.Name):
            return node.id, False, None, node.id
        elif isinstance(node, ast.Attribute):
            receiver = self._get_dotted_name(node.value)
            dotted_name = self._get_dotted_name(node)
            return node.attr, True, receiver, dotted_name
        return None, False, None, None

    def _get_dotted_name(self, node: ast.expr) -> str | None:
        if isinstance(node, ast.Name):
            return node.id
        elif isinstance(node, ast.Attribute):
            receiver = self._get_dotted_name(node.value)
            if receiver is None:
                return None
            return f"{receiver}.{node.attr}"
        return None

    def _collect_function_local_names(
        self, node: ast.FunctionDef | ast.AsyncFunctionDef
    ) -> set[str]:
        names: set[str] = set()

        def collect_target(target: ast.expr) -> None:
            if isinstance(target, ast.Name):
                names.add(target.id)
            elif isinstance(target, ast.Starred):
                collect_target(target.value)
            elif isinstance(target, (ast.Tuple, ast.List)):
                for elt in target.elts:
                    collect_target(elt)

        for arg in [
            *node.args.posonlyargs,
            *node.args.args,
            *node.args.kwonlyargs,
        ]:
            names.add(arg.arg)
        if node.args.vararg:
            names.add(node.args.vararg.arg)
        if node.args.kwarg:
            names.add(node.args.kwarg.arg)

        class LocalBindingVisitor(ast.NodeVisitor):
            def __init__(self) -> None:
                self.global_names: set[str] = set()
                self.nonlocal_names: set[str] = set()

            def visit_Assign(self, assign_node: ast.Assign) -> None:
                for target in assign_node.targets:
                    collect_target(target)
                self.visit(assign_node.value)

            def visit_AnnAssign(self, assign_node: ast.AnnAssign) -> None:
                collect_target(assign_node.target)
                if assign_node.value:
                    self.visit(assign_node.value)

            def visit_AugAssign(self, assign_node: ast.AugAssign) -> None:
                collect_target(assign_node.target)
                self.visit(assign_node.value)

            def visit_For(self, for_node: ast.For) -> None:
                collect_target(for_node.target)
                self.visit(for_node.iter)
                for child in [*for_node.body, *for_node.orelse]:
                    self.visit(child)

            def visit_AsyncFor(self, for_node: ast.AsyncFor) -> None:
                collect_target(for_node.target)
                self.visit(for_node.iter)
                for child in [*for_node.body, *for_node.orelse]:
                    self.visit(child)

            def visit_With(self, with_node: ast.With) -> None:
                for item in with_node.items:
                    self.visit(item.context_expr)
                    if item.optional_vars:
                        collect_target(item.optional_vars)
                for child in with_node.body:
                    self.visit(child)

            def visit_AsyncWith(self, with_node: ast.AsyncWith) -> None:
                for item in with_node.items:
                    self.visit(item.context_expr)
                    if item.optional_vars:
                        collect_target(item.optional_vars)
                for child in with_node.body:
                    self.visit(child)

            def visit_ExceptHandler(self, handler_node: ast.ExceptHandler) -> None:
                if handler_node.name:
                    names.add(handler_node.name)
                for child in handler_node.body:
                    self.visit(child)

            def visit_NamedExpr(self, expr_node: ast.NamedExpr) -> None:
                collect_target(expr_node.target)
                self.visit(expr_node.value)

            def visit_FunctionDef(self, function_node: ast.FunctionDef) -> None:
                names.add(function_node.name)

            def visit_AsyncFunctionDef(self, function_node: ast.AsyncFunctionDef) -> None:
                names.add(function_node.name)

            def visit_ClassDef(self, class_node: ast.ClassDef) -> None:
                names.add(class_node.name)

            def visit_Lambda(self, lambda_node: ast.Lambda) -> None:
                return

            def visit_ListComp(self, comp_node: ast.ListComp) -> None:
                return

            def visit_SetComp(self, comp_node: ast.SetComp) -> None:
                return

            def visit_DictComp(self, comp_node: ast.DictComp) -> None:
                return

            def visit_GeneratorExp(self, comp_node: ast.GeneratorExp) -> None:
                return

            def visit_Global(self, global_node: ast.Global) -> None:
                self.global_names.update(global_node.names)

            def visit_Nonlocal(self, nonlocal_node: ast.Nonlocal) -> None:
                self.nonlocal_names.update(nonlocal_node.names)

        visitor = LocalBindingVisitor()
        for statement in node.body:
            visitor.visit(statement)
        return names - visitor.global_names - visitor.nonlocal_names


def extract_python_ast(source_code: str, file_path: str) -> PythonAstIndex:
    """Extract symbols, imports, and calls from Python source.

    Args:
        source_code: The Python source code to parse.
        file_path: The relative path of the file (for metadata).

    Returns:
        PythonAstIndex with extracted symbols, imports, and calls.
        Returns empty index on syntax errors (graceful fallback).
    """
    try:
        tree = ast.parse(source_code)
    except SyntaxError:
        return PythonAstIndex(file_path=file_path)

    symbol_visitor = SymbolVisitor(file_path)
    symbol_visitor.visit(tree)

    import_visitor = ImportVisitor()
    import_visitor.visit(tree)

    symbol_names = {s.simple_name for s in symbol_visitor.symbols}
    call_visitor = CallVisitor(symbol_names)
    call_visitor.visit(tree)

    return PythonAstIndex(
        file_path=file_path,
        symbols=symbol_visitor.symbols,
        imports=import_visitor.imports,
        calls=call_visitor.calls,
    )


def extract_symbol_names_from_ast(source_code: str, file_path: str) -> list[str]:
    """Extract just the simple symbol names (for backwards compatibility).

    This can be used as a replacement for the regex-based extraction.
    Falls back to empty list on syntax errors.
    """
    index = extract_python_ast(source_code, file_path)
    return [s.simple_name for s in index.symbols]
