"""Tests for Python AST extraction module."""
from __future__ import annotations

import unittest

from repo_graph_pack.graph.python_ast import (
    PythonAstIndex,
    PythonCall,
    PythonImport,
    PythonSymbol,
    extract_python_ast,
    extract_symbol_names_from_ast,
)


class TestClassExtraction(unittest.TestCase):
    """Test class extraction with correct line spans."""

    def test_simple_class(self) -> None:
        code = """
class MyClass:
    pass
"""
        index = extract_python_ast(code, "test.py")
        self.assertEqual(len(index.symbols), 1)
        symbol = index.symbols[0]
        self.assertEqual(symbol.simple_name, "MyClass")
        self.assertEqual(symbol.qualified_name, "MyClass")
        self.assertEqual(symbol.kind, "class")
        self.assertEqual(symbol.start_line, 2)
        self.assertEqual(symbol.end_line, 3)
        self.assertIsNone(symbol.parent_symbol)

    def test_class_with_methods(self) -> None:
        code = """
class MyClass:
    def method_one(self):
        pass

    def method_two(self):
        pass
"""
        index = extract_python_ast(code, "test.py")
        self.assertEqual(len(index.symbols), 3)

        class_symbol = next(s for s in index.symbols if s.kind == "class")
        self.assertEqual(class_symbol.simple_name, "MyClass")
        self.assertEqual(class_symbol.start_line, 2)

        methods = [s for s in index.symbols if s.kind == "method"]
        self.assertEqual(len(methods), 2)

        method_one = next(m for m in methods if m.simple_name == "method_one")
        self.assertEqual(method_one.qualified_name, "MyClass.method_one")
        self.assertEqual(method_one.parent_symbol, "MyClass")


class TestFunctionExtraction(unittest.TestCase):
    """Test function extraction with correct line spans."""

    def test_simple_function(self) -> None:
        code = """
def my_function():
    return 42
"""
        index = extract_python_ast(code, "test.py")
        self.assertEqual(len(index.symbols), 1)
        symbol = index.symbols[0]
        self.assertEqual(symbol.simple_name, "my_function")
        self.assertEqual(symbol.qualified_name, "my_function")
        self.assertEqual(symbol.kind, "function")
        self.assertEqual(symbol.start_line, 2)
        self.assertEqual(symbol.end_line, 3)

    def test_multiline_function(self) -> None:
        code = """
def complex_function(a, b, c):
    x = a + b
    y = b + c
    z = x * y
    return z
"""
        index = extract_python_ast(code, "test.py")
        self.assertEqual(len(index.symbols), 1)
        symbol = index.symbols[0]
        self.assertEqual(symbol.start_line, 2)
        self.assertEqual(symbol.end_line, 6)


class TestMethodExtraction(unittest.TestCase):
    """Test method extraction within classes."""

    def test_method_has_parent(self) -> None:
        code = """
class Parent:
    def child_method(self):
        pass
"""
        index = extract_python_ast(code, "test.py")
        method = next(s for s in index.symbols if s.kind == "method")
        self.assertEqual(method.parent_symbol, "Parent")
        self.assertEqual(method.qualified_name, "Parent.child_method")

    def test_nested_class_methods(self) -> None:
        code = """
class Outer:
    class Inner:
        def inner_method(self):
            pass
"""
        index = extract_python_ast(code, "test.py")

        outer = next(s for s in index.symbols if s.simple_name == "Outer")
        inner = next(s for s in index.symbols if s.simple_name == "Inner")
        method = next(s for s in index.symbols if s.kind == "method")

        self.assertEqual(inner.qualified_name, "Outer.Inner")
        self.assertEqual(inner.parent_symbol, "Outer")
        self.assertEqual(method.qualified_name, "Outer.Inner.inner_method")
        self.assertEqual(method.parent_symbol, "Outer.Inner")


class TestAsyncFunctionExtraction(unittest.TestCase):
    """Test async function extraction."""

    def test_async_function(self) -> None:
        code = """
async def fetch_data():
    return await get_data()
"""
        index = extract_python_ast(code, "test.py")
        self.assertEqual(len(index.symbols), 1)
        symbol = index.symbols[0]
        self.assertEqual(symbol.simple_name, "fetch_data")
        self.assertEqual(symbol.kind, "async_function")

    def test_async_method(self) -> None:
        code = """
class Client:
    async def request(self):
        pass
"""
        index = extract_python_ast(code, "test.py")
        method = next(s for s in index.symbols if s.simple_name == "request")
        self.assertEqual(method.kind, "method")


class TestDecoratorExtraction(unittest.TestCase):
    """Test decorator extraction."""

    def test_simple_decorator(self) -> None:
        code = """
@staticmethod
def my_func():
    pass
"""
        index = extract_python_ast(code, "test.py")
        self.assertEqual(len(index.symbols), 1)
        self.assertEqual(index.symbols[0].decorators, ["staticmethod"])

    def test_multiple_decorators(self) -> None:
        code = """
@decorator_one
@decorator_two
@decorator_three
def decorated():
    pass
"""
        index = extract_python_ast(code, "test.py")
        self.assertEqual(len(index.symbols[0].decorators), 3)
        self.assertIn("decorator_one", index.symbols[0].decorators)
        self.assertIn("decorator_two", index.symbols[0].decorators)
        self.assertIn("decorator_three", index.symbols[0].decorators)

    def test_dotted_decorator(self) -> None:
        code = """
@app.route("/")
def index():
    pass
"""
        index = extract_python_ast(code, "test.py")
        self.assertIn("app.route", index.symbols[0].decorators)

    def test_class_decorator(self) -> None:
        code = """
@dataclass
class Data:
    value: int
"""
        index = extract_python_ast(code, "test.py")
        self.assertEqual(index.symbols[0].decorators, ["dataclass"])


class TestSameFileDirectCalls(unittest.TestCase):
    """Test same-file direct call extraction."""

    def test_direct_function_call(self) -> None:
        code = """
def helper():
    pass

def main():
    helper()
"""
        index = extract_python_ast(code, "test.py")
        calls = [c for c in index.calls if c.callee_name == "helper"]
        self.assertEqual(len(calls), 1)
        call = calls[0]
        self.assertEqual(call.caller_qualified, "main")
        self.assertEqual(call.callee_name, "helper")
        self.assertFalse(call.is_method_call)
        self.assertIsNone(call.receiver)

    def test_multiple_calls(self) -> None:
        code = """
def a(): pass
def b(): pass
def c():
    a()
    b()
    a()
"""
        index = extract_python_ast(code, "test.py")
        calls_from_c = [c for c in index.calls if c.caller_qualified == "c"]
        self.assertEqual(len(calls_from_c), 3)


class TestSelfMethodCalls(unittest.TestCase):
    """Test self.method() call extraction within same class."""

    def test_self_method_call(self) -> None:
        code = """
class MyClass:
    def helper(self):
        pass

    def main(self):
        self.helper()
"""
        index = extract_python_ast(code, "test.py")
        self_calls = [c for c in index.calls if c.receiver == "self"]
        self.assertEqual(len(self_calls), 1)
        call = self_calls[0]
        self.assertEqual(call.callee_name, "helper")
        self.assertTrue(call.is_method_call)
        self.assertEqual(call.receiver, "self")

    def test_cls_method_call(self) -> None:
        code = """
class MyClass:
    @classmethod
    def create(cls):
        return cls._internal()

    @classmethod
    def _internal(cls):
        pass
"""
        index = extract_python_ast(code, "test.py")
        cls_calls = [c for c in index.calls if c.receiver == "cls"]
        self.assertEqual(len(cls_calls), 1)


class TestDottedCallExtraction(unittest.TestCase):
    """Test dotted call extraction preserves the full qualifier."""

    def test_module_qualified_call_preserves_receiver_and_dotted_name(self) -> None:
        code = """
import pkg.a

def caller():
    pkg.a.top_helper()
"""
        index = extract_python_ast(code, "test.py")
        call = next(c for c in index.calls if c.callee_name == "top_helper")
        self.assertTrue(call.is_method_call)
        self.assertEqual(call.receiver, "pkg.a")
        self.assertEqual(call.dotted_name, "pkg.a.top_helper")

    def test_alias_qualified_call_preserves_receiver_and_dotted_name(self) -> None:
        code = """
import pkg.a as a

def caller():
    a.top_helper()
"""
        index = extract_python_ast(code, "test.py")
        call = next(c for c in index.calls if c.callee_name == "top_helper")
        self.assertTrue(call.is_method_call)
        self.assertEqual(call.receiver, "a")
        self.assertEqual(call.dotted_name, "a.top_helper")

    def test_alias_submodule_call_preserves_receiver_and_dotted_name(self) -> None:
        code = """
import pkg as p

def caller():
    p.a.top_helper()
"""
        index = extract_python_ast(code, "test.py")
        call = next(c for c in index.calls if c.callee_name == "top_helper")
        self.assertTrue(call.is_method_call)
        self.assertEqual(call.receiver, "p.a")
        self.assertEqual(call.dotted_name, "p.a.top_helper")


class TestSyntaxErrorFallback(unittest.TestCase):
    """Test that syntax errors return empty, don't crash."""

    def test_syntax_error_returns_empty(self) -> None:
        code = """
def broken(
    # Missing closing paren and body
"""
        index = extract_python_ast(code, "test.py")
        self.assertEqual(index.file_path, "test.py")
        self.assertEqual(len(index.symbols), 0)
        self.assertEqual(len(index.imports), 0)
        self.assertEqual(len(index.calls), 0)

    def test_invalid_python_returns_empty(self) -> None:
        code = "this is not valid python code !!!"
        index = extract_python_ast(code, "test.py")
        self.assertEqual(len(index.symbols), 0)


class TestImportExtraction(unittest.TestCase):
    """Test import extraction (regular and from imports)."""

    def test_regular_import(self) -> None:
        code = """
import os
import sys
"""
        index = extract_python_ast(code, "test.py")
        self.assertEqual(len(index.imports), 2)

        os_import = next(i for i in index.imports if i.module == "os")
        self.assertFalse(os_import.is_from_import)
        self.assertIsNone(os_import.name)

    def test_from_import(self) -> None:
        code = """
from os.path import join, exists
"""
        index = extract_python_ast(code, "test.py")
        self.assertEqual(len(index.imports), 2)

        join_import = next(i for i in index.imports if i.name == "join")
        self.assertTrue(join_import.is_from_import)
        self.assertEqual(join_import.module, "os.path")

    def test_aliased_import(self) -> None:
        code = """
import numpy as np
from pandas import DataFrame as DF
"""
        index = extract_python_ast(code, "test.py")

        np_import = next(i for i in index.imports if i.module == "numpy")
        self.assertEqual(np_import.alias, "np")

        df_import = next(i for i in index.imports if i.name == "DataFrame")
        self.assertEqual(df_import.alias, "DF")


class TestBackwardsCompatibility(unittest.TestCase):
    """Test backwards-compatible extract_symbol_names_from_ast."""

    def test_returns_simple_names(self) -> None:
        code = """
class MyClass:
    def my_method(self):
        pass

def my_function():
    pass
"""
        names = extract_symbol_names_from_ast(code, "test.py")
        self.assertIn("MyClass", names)
        self.assertIn("my_method", names)
        self.assertIn("my_function", names)


class TestNonPythonFiles(unittest.TestCase):
    """Test handling of non-Python files."""

    def test_non_python_returns_empty(self) -> None:
        code = "function hello() { return 'world'; }"
        index = extract_python_ast(code, "test.js")
        self.assertEqual(len(index.symbols), 0)


class TestDocstringExtraction(unittest.TestCase):
    """Test docstring extraction."""

    def test_function_docstring(self) -> None:
        code = '''
def documented():
    """This is a docstring."""
    pass
'''
        index = extract_python_ast(code, "test.py")
        self.assertEqual(index.symbols[0].docstring, "This is a docstring.")

    def test_class_docstring(self) -> None:
        code = '''
class Documented:
    """Class docstring."""
    pass
'''
        index = extract_python_ast(code, "test.py")
        self.assertEqual(index.symbols[0].docstring, "Class docstring.")

    def test_no_docstring(self) -> None:
        code = """
def no_docs():
    pass
"""
        index = extract_python_ast(code, "test.py")
        self.assertIsNone(index.symbols[0].docstring)


class TestQualifiedCallerNames(unittest.TestCase):
    """Test that caller names are fully qualified."""

    def test_method_caller_is_qualified(self) -> None:
        code = """
class MyClass:
    def caller_method(self):
        helper()

def helper():
    pass
"""
        index = extract_python_ast(code, "test.py")
        call = next(c for c in index.calls if c.callee_name == "helper")
        self.assertEqual(call.caller_qualified, "MyClass.caller_method")

    def test_nested_class_method_caller_is_qualified(self) -> None:
        code = """
class Outer:
    class Inner:
        def nested_caller(self):
            target()

def target():
    pass
"""
        index = extract_python_ast(code, "test.py")
        call = next(c for c in index.calls if c.callee_name == "target")
        self.assertEqual(call.caller_qualified, "Outer.Inner.nested_caller")

    def test_toplevel_function_caller_is_simple(self) -> None:
        code = """
def caller():
    callee()

def callee():
    pass
"""
        index = extract_python_ast(code, "test.py")
        call = next(c for c in index.calls if c.callee_name == "callee")
        self.assertEqual(call.caller_qualified, "caller")


if __name__ == "__main__":
    unittest.main()
