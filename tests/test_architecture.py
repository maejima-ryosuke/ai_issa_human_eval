"""Check package boundaries without importing SDKs or running experiments."""

import ast
import sys
import unittest
from graphlib import TopologicalSorter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ALLOWED = {
    "domain": {"domain"},
    "application": {"domain", "application"},
    "adapters": {"domain", "application", "adapters"},
    "experiments": {"domain", "application", "adapters", "experiments"},
    "legacy": {"domain", "application", "adapters", "legacy"},
}


def imports(path):
    for node in ast.walk(ast.parse(path.read_text(encoding="utf8"))):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                raise AssertionError(f"Use absolute imports in {path}")
            for alias in node.names:
                yield f"{node.module}.{alias.name}"


class ArchitectureTest(unittest.TestCase):
    def test_dependency_direction_and_cycles(self):
        graph = TopologicalSorter()
        for path in (ROOT / "issa").rglob("*.py"):
            module = ".".join(path.relative_to(ROOT).with_suffix("").parts)
            layer = path.parent.name
            for target in imports(path):
                package, *parts = target.split(".")
                message = f"{module} imports {target}"
                self.assertNotIn(package, {"worker", "tools", "app", "llm", "services"}, message)
                if package == "issa":
                    self.assertIn(parts[0], ALLOWED[layer], message)
                    graph.add(module, ".".join([package, *parts[:2]]))
                elif layer in {"domain", "application"}:
                    extras = {"jinja2"} if layer == "application" else set()
                    self.assertIn(package, sys.stdlib_module_names | extras, message)
                    self.assertNotIn(package, {"sqlite3", "http", "socket"}, message)
        graph.prepare()
