"""An architecture fitness function: a test that fails when module boundaries are broken.

Folder names and underscores are only conventions, and conventions erode. Under deadline
pressure someone writes ``from shop.billing._invoices import Invoice`` "just this once", and
a year later the modules are a tangle. This checker reads every file's imports (with the
standard library's ``ast`` module, without running the code) and enforces two rules:

1. **Allowed dependencies.** Each module may only import from the modules it's declared to
   depend on. The declared graph must have no cycles.
2. **Public surface only.** Across modules, only ``<module>.api`` and ``<module>.events``
   may be imported. Anything else (``_store``, ``_orders``, ...) is private.

Real projects often use the ``import-linter`` package for this; it works the same way.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Violation:
    file: str
    line: int
    imported: str
    reason: str

    def __str__(self) -> str:
        return f"{self.file}:{self.line} imports {self.imported}: {self.reason}"


@dataclass(frozen=True)
class Rules:
    root: str
    depends_on: Mapping[str, frozenset[str]]
    public: frozenset[str] = field(default_factory=lambda: frozenset({"api", "events"}))

    def cycles(self) -> list[list[str]]:
        """Every dependency cycle in the declared graph (should always be empty)."""
        found: list[list[str]] = []

        def visit(node: str, path: list[str]) -> None:
            for nxt in sorted(self.depends_on.get(node, ())):
                if nxt in path:
                    cycle = path[path.index(nxt):] + [nxt]
                    if sorted(cycle[:-1]) not in [sorted(c[:-1]) for c in found]:
                        found.append(cycle)
                else:
                    visit(nxt, [*path, nxt])

        for module in sorted(self.depends_on):
            visit(module, [module])
        return found


SHOP_RULES = Rules(
    root="shop",
    depends_on={
        "shared": frozenset(),
        "catalog": frozenset({"shared"}),
        "ordering": frozenset({"shared", "catalog"}),
        "billing": frozenset({"shared", "ordering"}),
    },
)


def check(package_dir: Path, rules: Rules = SHOP_RULES) -> list[Violation]:
    violations: list[Violation] = []
    for path in sorted(package_dir.rglob("*.py")):
        relative = path.relative_to(package_dir)
        source_module = relative.parts[0] if len(relative.parts) > 1 else None
        package = ".".join([rules.root, *relative.parts[:-1]])
        tree = ast.parse(path.read_text(), filename=str(path))
        for line, target in _imports(tree, package):
            problem = _judge(source_module, target, rules)
            if problem:
                violations.append(Violation(str(relative), line, target, problem))
    return violations


def _imports(tree: ast.AST, package: str) -> Iterator[tuple[int, str]]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield node.lineno, alias.name
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:  # relative import: resolve against the current package
                parent = package.split(".")[: len(package.split(".")) - node.level + 1]
                base = ".".join([*parent, base]) if base else ".".join(parent)
            for alias in node.names:
                yield node.lineno, f"{base}.{alias.name}"


def _judge(source: str | None, target: str, rules: Rules) -> str | None:
    parts = target.split(".")
    if parts[0] != rules.root or len(parts) < 2:
        return None  # standard library or third-party
    target_module = parts[1]
    if source is None or target_module == source:
        return None  # the composition root may wire anything; a module may use itself
    if source not in rules.depends_on:
        return f"'{source}' is not a declared module"
    if target_module not in rules.depends_on[source]:
        return f"'{source}' may not depend on '{target_module}'"
    if len(parts) < 3 or parts[2] not in rules.public:
        allowed = " or ".join(f"{target_module}.{p}" for p in sorted(rules.public))
        return f"reaches into '{target_module}' internals; use {allowed}"
    return None
