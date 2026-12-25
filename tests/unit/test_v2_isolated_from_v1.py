"""R6-03: the v2 chat path must not import the v1 pipeline, so v1 can be deleted safely."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
V2_ENTRYPOINTS = (
    "app.application.chat_turns",
    "app.interface.api.routes.v2.turns",
    "app.interface.api.routes.v2.channels",
    "app.interface.api.routes.v2.images",
    "app.interface.api.routes.v2.threads",
    "app.interface.api.routes.v2.preferences",
    "app.interface.api.routes.v2.memory",
    "app.domain.services.agent_runtime",
    "app.domain.services.knowledge.composer",
)
# The composition root wires v1 lazily until R6-06b; it is the only allowed bridge.
BOUNDARY = "app.application.dependencies"
V1_PREFIXES = (
    "app.domain.services.rag.pipeline",
    "app.domain.services.chat_engine",
    "app.domain.services.chat_pipeline",
    "app.interface.api.routes.chat",
)


def _is_v1(module: str) -> bool:
    return any(module == p or module.startswith(p + ".") for p in V1_PREFIXES)


def _module_path(name: str) -> Path | None:
    base = ROOT.joinpath(*name.split("."))
    if base.with_suffix(".py").is_file():
        return base.with_suffix(".py")
    init = base / "__init__.py"
    return init if init.is_file() else None


def _imports(name: str) -> set[str]:
    path = _module_path(name)
    if path is None:
        return set()
    package = name if path.name == "__init__.py" else name.rpartition(".")[0]
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                parts = package.split(".")
                head = parts[: len(parts) - node.level + 1]
                module = ".".join(head + ([node.module] if node.module else []))
            else:
                module = node.module or ""
            found.add(module)
            found.update(f"{module}.{alias.name}" for alias in node.names)
    return {item for item in found if item.startswith("app.")}


def _closure(entry: str) -> dict[str, str]:
    """Return every reachable app module mapped to the module that first imported it."""
    seen: dict[str, str] = {entry: ""}
    stack = [entry]
    while stack:
        current = stack.pop()
        if current == BOUNDARY:
            continue
        parent = current.rpartition(".")[0]
        targets = _imports(current)
        if parent.startswith("app."):
            targets.add(parent)
        for target in targets:
            if target not in seen and _module_path(target) is not None:
                seen[target] = current
                stack.append(target)
    return seen


@pytest.mark.parametrize("entry", V2_ENTRYPOINTS)
def test_v2_entrypoint_never_reaches_v1(entry: str) -> None:
    reached = _closure(entry)
    offenders = {m: via for m, via in reached.items() if _is_v1(m)}
    assert not offenders, f"{entry} reaches v1 code: {offenders}"


def test_worker_resolves_v1_chat_engine_only_when_a_summary_runs(monkeypatch) -> None:
    from types import SimpleNamespace

    from app import worker

    class Container:
        @property
        def chat_engine(self):
            raise AssertionError("chat engine built at worker start")

    monkeypatch.setattr(worker, "container", Container())
    assert worker._v1_private_summary_handler(SimpleNamespace()) is not None


def test_entity_warm_up_is_skipped_when_v1_routes_are_not_mounted(monkeypatch) -> None:
    from app import main

    def fail() -> None:
        raise AssertionError("entity sync ran without v1 routes")

    monkeypatch.setattr(main, "V1_CHAT_ROUTES_MOUNTED", False)
    monkeypatch.setattr("app.domain.services.rag.entity_sync.sync_entities_dictionary", fail)
    main._warm_up_v1_entity_graph()
