"""The package's layers (rfc/048), read off its own sources - every import counts, inside a function or under
TYPE_CHECKING too. A leaf imports only leaves; a unit imports only what it declares and uses all of it; nothing
imports a shell; no module imports itself back; a name is imported from the module that defines it; every module
path spelled in this area, or named by a consumer outside it, exists. Each rule is also shown failing on a planted
edge: a rule that cannot fail proves nothing."""

from __future__ import annotations

import ast
import re
import sys
import tomllib
from pathlib import Path
from typing import NamedTuple

from daylex_server.composition import venv

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "daylex_server"
PKG = PACKAGE.name
AREA = ("contract", "deploy", "evals", "daylex_server", "scripts", "tests")
SKIPPED = {"__pycache__", "out", "fixtures"}

LEAF, SLICE, SHELL = "leaf", "slice", "shell"


class Unit(NamedTuple):
    kind: str
    units: frozenset[str] = frozenset()
    packages: frozenset[str] = frozenset()


UNITS: dict[str, Unit] = {
    "__init__": Unit(LEAF),
    "access": Unit(LEAF),
    "docsim": Unit(LEAF, frozenset({"tools"})),
    "tools": Unit(LEAF),
    "composition": Unit(LEAF),
    "fingerprint": Unit(LEAF),
    "watchdog": Unit(LEAF, frozenset({"composition"})),
    "protocol": Unit(LEAF, frozenset({"kit"}), frozenset({"pydantic"})),
    "operations_contract": Unit(LEAF, frozenset({"access"})),
    "kit": Unit(LEAF, frozenset({"protocol"}), frozenset({"httpx"})),
    "legal": Unit(SLICE, frozenset({"kit"}), frozenset({"pydantic"})),
    "casefile": Unit(SLICE, frozenset({"docsim", "kit", "legal"}), frozenset({"doc_extract", "httpx", "pypdfium2"})),
    "agent": Unit(SLICE, frozenset({"casefile", "docsim", "kit", "legal", "protocol", "tools"}),
                  frozenset({"agent_providers", "bounded_planner", "httpx"})),
    "goals": Unit(SLICE, frozenset({"agent"})),
    "operations": Unit(SLICE, frozenset({"access", "goals", "operations_contract", "protocol", "watchdog"}),
                       frozenset({"fastapi", "pydantic"})),
    "app": Unit(SHELL, frozenset({"__init__", "access", "agent", "casefile", "fingerprint", "kit", "legal",
                                  "operations", "operations_contract", "protocol", "tools"}),
                frozenset({"fastapi", "pydantic", "starlette"})),
    "backup": Unit(SHELL, frozenset({"kit"})),
    "client": Unit(SHELL, frozenset({"kit", "protocol"}), frozenset({"httpx"})),
    "language": Unit(SHELL, frozenset({"agent", "kit", "tools"}), frozenset({"gguf"})),
    "ocr_worker": Unit(SHELL, frozenset({"casefile"}), frozenset({"fastapi", "page_ocr"})),
    "retrieval_runtime": Unit(SHELL, frozenset({"kit", "legal"}), frozenset({"numpy", "onnxruntime", "tokenizers"})),
}
PUBLIC = ("app.app", "app.SOURCE_SHA", "ocr_worker.app", "watchdog", "retrieval_runtime", "backup", "access",
          "language", "legal.build", "legal.verify", "legal.pipeline", "legal.jobs", "legal.library", "client",
          "docsim", "goals", "protocol", "tools", "operations_contract", "composition")


def _modules() -> dict[str, Path]:
    found = {}
    for path in sorted(PACKAGE.rglob("*.py")):
        rel = path.relative_to(PACKAGE).with_suffix("")
        found[".".join(rel.parts[:-1] if rel.name == "__init__" else rel.parts)] = path
    return found


MODULES = _modules()


def _imports(path: Path) -> list[tuple[str, str | None, int]]:
    """(module, name taken from it or None, line) of every first-party import in a file, wherever it stands."""
    package = list(path.relative_to(PACKAGE).parts[:-1]) if path.is_relative_to(PACKAGE) else None
    found = []
    for node in ast.walk(ast.parse(path.read_bytes())):
        if isinstance(node, ast.Import):
            found += [(a.name[len(PKG) + 1:], None, node.lineno) for a in node.names if a.name.startswith(PKG + ".")]
            continue
        if not isinstance(node, ast.ImportFrom):
            continue
        if node.level:
            if package is None:
                continue
            source = ".".join(package[:len(package) - node.level + 1] + ([node.module] if node.module else []))
        elif node.module == PKG or (node.module or "").startswith(PKG + "."):
            source = node.module[len(PKG) + 1:]
        else:
            continue
        for alias in node.names:
            submodule = f"{source}.{alias.name}" if source else alias.name
            found.append((submodule, None, node.lineno) if submodule in MODULES else (source, alias.name, node.lineno))
    return found


def _packages(path: Path) -> list[tuple[str, int]]:
    """(import name, line) of every third-party import in a file, wherever it stands."""
    found = []
    for node in ast.walk(ast.parse(path.read_bytes())):
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and not node.level:
            names = [node.module]
        else:
            continue
        found += [(top, node.lineno) for top in (n.split(".")[0] for n in names)
                  if top not in sys.stdlib_module_names and top not in ("__future__", PKG)]
    return found


def _unit(module: str) -> str:
    return module.split(".")[0] if module else "__init__"


EDGES = [(module, target, line) for module, path in MODULES.items()
         for target, _, line in _imports(path) if target != module]
PACKAGES = [(module, package, line) for module, path in MODULES.items() for package, line in _packages(path)]


def undeclared(edges: list[tuple[str, str, int]]) -> list[str]:
    return [f"{src}:{line} imports {dst}" for src, dst, line in edges
            if _unit(src) != _unit(dst) and _unit(dst) not in UNITS[_unit(src)].units]


def unused(edges: list[tuple[str, str, int]]) -> list[str]:
    used = {(_unit(src), _unit(dst)) for src, dst, _ in edges}
    return [f"{name} declares {dep}" for name, unit in UNITS.items() for dep in sorted(unit.units)
            if (name, dep) not in used]


def undeclared_packages(packages: list[tuple[str, str, int]]) -> list[str]:
    return [f"{module}:{line} imports {package}" for module, package, line in packages
            if package not in UNITS[_unit(module)].packages]


def unused_packages(packages: list[tuple[str, str, int]]) -> list[str]:
    used = {(_unit(module), package) for module, package, _ in packages}
    return [f"{name} declares {package}" for name, unit in UNITS.items() for package in sorted(unit.packages)
            if (name, package) not in used]


def leaf_breaches(edges: list[tuple[str, str, int]]) -> list[str]:
    return [f"{src}:{line} imports {dst}" for src, dst, line in edges
            if UNITS[_unit(src)].kind == LEAF and UNITS[_unit(dst)].kind != LEAF]


def shell_imports(edges: list[tuple[str, str, int]]) -> list[str]:
    return [f"{src}:{line} imports {dst}" for src, dst, line in edges
            if UNITS[_unit(dst)].kind == SHELL and _unit(src) != _unit(dst)]


def reached(start: str, edges: list[tuple[str, str, int]]) -> set[str]:
    """Every module `start` can import, directly or through others, at load or later in a function."""
    graph: dict[str, set[str]] = {}
    for src, dst, _ in edges:
        graph.setdefault(src, set()).add(dst)
    seen, todo = set(), [start]
    while todo:
        if (module := todo.pop()) not in seen:
            seen.add(module)
            todo += graph.get(module, ())
    return seen


def cycles(edges: list[tuple[str, str, int]]) -> list[list[str]]:
    """The strongly connected components of more than one module (Tarjan)."""
    graph: dict[str, set[str]] = {}
    for src, dst, _ in edges:
        graph.setdefault(src, set()).add(dst)
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    found = []

    def visit(node: str) -> None:
        index[node] = low[node] = len(index)
        stack.append(node)
        for nxt in sorted(graph.get(node, ())):
            if nxt not in index:
                visit(nxt)
                low[node] = min(low[node], low[nxt])
            elif nxt in stack:
                low[node] = min(low[node], index[nxt])
        if low[node] == index[node]:
            component = []
            while (top := stack.pop()) != node:
                component.append(top)
            if component:
                found.append(sorted([node, *component]))

    for node in sorted(graph):
        if node not in index:
            visit(node)
    return found


def _bound_by_import(path: Path) -> set[str]:
    names = set()
    for node in ast.parse(path.read_bytes()).body:
        for sub in [node, *(node.body if isinstance(node, (ast.If, ast.Try)) else [])]:
            if isinstance(sub, (ast.Import, ast.ImportFrom)):
                names |= {(a.asname or a.name).split(".")[0] for a in sub.names}
    return names


IMPORTED = {module: _bound_by_import(path) for module, path in MODULES.items()}


def _area_files() -> list[Path]:
    files = [p for p in ROOT.iterdir() if p.is_file()]
    for folder in AREA:
        files += [p for p in (ROOT / folder).rglob("*") if p.is_file() and not SKIPPED & set(p.relative_to(ROOT).parts)]
    return sorted(files)


AREA_FILES = _area_files()


def reexports(imports: list[tuple[str, str, str | None, int]]) -> list[str]:
    """`from X import n` where X does not define n but imports it: a name has one home, and is read from there."""
    return [f"{where}:{line} takes {name} from {module or PKG}, which imports it"
            for where, module, name, line in imports if name is not None and name in IMPORTED.get(module, ())]


DOTTED = re.compile(r"(?<![\w/\\$.-])" + PKG + r"((?:\.\w+)+)")
SLASHED = re.compile(r"(?<![\w.-])" + PKG + r"/((?:\w+/)*\w+)\.py\b")


def _top_names(module: str) -> set[str]:
    names = set(IMPORTED[module])
    for node in ast.parse(MODULES[module].read_bytes()).body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            for target in (node.targets if isinstance(node, ast.Assign) else [node.target]):
                names |= {n.id for n in ast.walk(target) if isinstance(n, ast.Name)}
    return names


def resolves(dotted: str) -> bool:
    """A module path, or a module and one of its top-level names (`app.SOURCE_SHA`, `ocr_worker:app`)."""
    parts = dotted.replace(":", ".").split(".")
    for k in range(len(parts), 0, -1):
        module = ".".join(parts[:k])
        if module in MODULES:
            return k == len(parts) or (k == len(parts) - 1 and parts[k] in _top_names(module))
    return False


def unresolved(lines: list[tuple[str, str]]) -> list[str]:
    """Every `daylex_server.<path>` or `daylex_server/<path>.py` in (where, line) that names nothing."""
    bad = []
    for where, line in lines:
        bad += [f"{where}: {PKG}{m[1]}" for m in DOTTED.finditer(line) if not resolves(m[1][1:])]
        bad += [f"{where}: {PKG}/{m[1]}.py" for m in SLASHED.finditer(line) if not resolves(m[1].replace("/", "."))]
    return bad


def _area_lines() -> list[tuple[str, str]]:
    lines = []
    for path in AREA_FILES:
        try:
            text = path.read_bytes().decode("utf-8")
        except UnicodeDecodeError:
            continue
        where = path.relative_to(ROOT).as_posix()
        lines += [(f"{where}:{n}", line) for n, line in enumerate(text.splitlines(), 1) if PKG in line]
    return lines


def test_every_module_belongs_to_a_declared_unit() -> None:
    assert sorted({_unit(m) for m in MODULES} - set(UNITS)) == []
    assert sorted(set(UNITS) - {_unit(m) for m in MODULES}) == []


def test_a_unit_imports_only_what_it_declares_and_uses_all_of_it() -> None:
    assert undeclared(EDGES) == []
    assert unused(EDGES) == []
    planted = ("legal.router", "agent.runs", 0)
    assert undeclared([*EDGES, planted]) == ["legal.router:0 imports agent.runs"]
    without = [edge for edge in EDGES if (_unit(edge[0]), _unit(edge[1])) != ("casefile", "legal")]
    assert unused(without) == ["casefile declares legal"]


def test_a_unit_imports_only_the_packages_it_declares_and_uses_all_of_them() -> None:
    assert undeclared_packages(PACKAGES) == []
    assert unused_packages(PACKAGES) == []
    assert undeclared_packages([*PACKAGES, ("kit.dates", "numpy", 0)]) == ["kit.dates:0 imports numpy"]
    assert unused_packages([p for p in PACKAGES if p[:2] != ("ocr_worker", "fastapi")]) == ["ocr_worker declares fastapi"]


def test_the_retrieval_runtime_reaches_only_what_its_venv_installs() -> None:
    requirements = (ROOT / "deploy" / "retrieval-requirements.txt").read_text(encoding="utf-8").splitlines()
    installed = {re.split(r"[=<>~!;\[ ]", line)[0].lower().replace("-", "_") for line in requirements if line.strip()}

    def missing(edges: list[tuple[str, str, int]]) -> list[str]:
        modules = reached("retrieval_runtime", edges)
        return sorted({package for module, package, _ in PACKAGES if module in modules} - installed)

    assert missing(EDGES) == []
    assert missing([*EDGES, ("kit.retrieval", "kit.config", 0)]) == ["pydantic"]


def test_the_ocr_worker_reaches_only_what_its_venv_installs() -> None:
    """daylex-ocr runs in its own CPython 3.13 environment: deploy/ocr-requirements.lock and modules/page_ocr."""
    requirements = (ROOT / "deploy" / "ocr-requirements.lock").read_text(encoding="utf-8").splitlines()
    installed = {re.split(r"[=<>~!;\[ ]", line)[0].lower().replace("-", "_") for line in requirements
                 if line[:1].isalnum()} | set(venv("ocr").modules)

    def missing(edges: list[tuple[str, str, int]]) -> list[str]:
        modules = reached("ocr_worker", edges)
        return sorted({package for module, package, _ in PACKAGES if module in modules} - installed)

    assert missing(EDGES) == []
    assert "doc_extract" in missing([*EDGES, ("casefile.ocr", "casefile.fascicolo", 0)])


def test_the_ocr_lock_installs_the_engine_page_ocr_names() -> None:
    """install.sh puts page_ocr over the lock with --no-deps: the SDK it was measured with is only there if the lock
    pins it (rfc/070 moved both to minicpm-ocr 1.0.6, the first with PP-DocLayoutV4)."""
    lock = (ROOT / "deploy" / "ocr-requirements.lock").read_text(encoding="utf-8")
    manifest = tomllib.loads((ROOT.parents[1] / "modules" / "page_ocr" / "pyproject.toml").read_text(encoding="utf-8"))
    for pin in manifest["project"]["optional-dependencies"]["engine"]:
        name, version = re.fullmatch(r"([\w.-]+)(?:\[[^\]]*\])?==(\S+)", pin).groups()
        assert re.search(rf"^{re.escape(name)}=={re.escape(version)} ", lock, re.MULTILINE), pin


def test_the_uv_lock_holds_each_module_at_the_version_it_declares() -> None:
    """uv.lock records the version of a module it installs from its folder: a module raised without `uv lock` makes
    `uv sync --locked` refuse the development environment (doc_extract 0.7.0 and 0.8.0 did, 08-12)."""
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    for package in lock["package"]:
        if folder := package["source"].get("editable") or package["source"].get("directory"):
            manifest = tomllib.loads((ROOT / folder / "pyproject.toml").read_text(encoding="utf-8"))
            assert package["version"] == manifest["project"]["version"], f"{package['name']}: run `uv lock`"


def test_the_host_installs_the_modules_the_resolution_holds() -> None:
    """install.sh installs the API venv's modules from the composition, --no-deps over requirements.lock, which is
    exported from uv.lock (rfc/076, rfc/077): a module the manifest resolves but the host does not install, or the
    reverse, reaches production without its dependencies or without its code."""
    manifest = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    sources = {Path(source["path"]).name for source in manifest["tool"]["uv"]["sources"].values() if "path" in source}
    listed = list(venv("api").modules)
    assert module_drift(listed, sources) == []
    assert module_drift([*listed, "page_ocr"], sources) == ["page_ocr: installed, not resolved"]
    assert module_drift(listed[1:], sources) == [f"{listed[0]}: resolved, not installed"]


def module_drift(listed: list[str], sources: set[str]) -> list[str]:
    return sorted([f"{name}: installed, not resolved" for name in set(listed) - sources]
                  + [f"{name}: resolved, not installed" for name in sources - set(listed)])


def declared_surface(package: str, submodule: str | None = None) -> set[str] | None:
    """A reusable module's `__all__`, read off its source (rfc/078): the package's names its public names and its
    public submodules, a public submodule's names what it exposes. None when the file declares none."""
    folder = MODULE_ROOT / package / package
    path = folder / ("__init__.py" if submodule is None else f"{submodule}.py")
    if not path.is_file():
        return None
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "__all__" for t in node.targets):
            return set(ast.literal_eval(node.value))
    return None


def _module_imports(path: Path) -> list[tuple[str, int]]:
    """Each name of a reusable module a file imports, dotted from the package, and its line."""
    found = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module.split(".")[0] in REUSABLE:
            found += [(f"{node.module}.{alias.name}", node.lineno) for alias in node.names]
        elif isinstance(node, ast.Import):
            found += [(alias.name, node.lineno) for alias in node.names if alias.name.split(".")[0] in REUSABLE]
    return found


def surface_breaches(imports: list[tuple[str, str, int]]) -> list[str]:
    breaches = []
    for where, dotted, line in imports:
        package, *path = dotted.split(".")
        public = path[0] in (declared_surface(package) or set()) if path else True
        if public and len(path) == 2:
            public = path[1] in (declared_surface(package, path[0]) or set())
        if not public or len(path) > 2:
            breaches.append(f"{where}:{line} reaches {dotted}, outside the surface {package} declares")
    return breaches


MODULE_ROOT = ROOT.parents[1] / "modules"
REUSABLE = {p.parent.name for p in MODULE_ROOT.glob("*/pyproject.toml")}
MODULE_IMPORTS = [(path.relative_to(ROOT).as_posix(), dotted, line) for path in AREA_FILES if path.suffix == ".py"
                  for dotted, line in _module_imports(path)]


def test_a_module_is_reached_only_through_the_surface_it_declares() -> None:
    """A reusable module is used as any other consumer would use it: through its `__all__` and the submodules it
    names there. A name reached past it is a detail the module may change in a patch release."""
    assert {"doc_extract", "agent_providers", "bounded_planner", "page_ocr"} <= REUSABLE
    assert {dotted.split(".")[0] for _, dotted, _ in MODULE_IMPORTS} == REUSABLE
    assert surface_breaches(MODULE_IMPORTS) == []
    planted = [("x.py", "doc_extract.formats.read", 1), ("x.py", "doc_extract.guard.Budget", 2),
               ("x.py", "bounded_planner._ask", 3), ("x.py", "doc_extract.identifiers.cf_check.x", 4)]
    assert surface_breaches(planted) == [f"x.py:{line} reaches {dotted}, outside the surface {dotted.split('.')[0]} "
                                         "declares" for _, dotted, line in planted]


def test_a_leaf_imports_only_leaves() -> None:
    assert leaf_breaches(EDGES) == []
    assert leaf_breaches([*EDGES, ("kit.dates", "casefile.analysis", 0)]) == ["kit.dates:0 imports casefile.analysis"]


def test_nothing_imports_a_shell() -> None:
    assert shell_imports(EDGES) == []
    assert shell_imports([*EDGES, ("agent.runs", "app", 0)]) == ["agent.runs:0 imports app"]


def test_no_module_imports_itself_back() -> None:
    assert cycles(EDGES) == []
    assert cycles([*EDGES, ("kit.limits", "protocol", 0)]) == [["kit.limits", "protocol"]]


def test_a_name_is_imported_from_the_module_that_defines_it() -> None:
    imports = [(p.relative_to(ROOT).as_posix(), module, name, line)
               for p in AREA_FILES if p.suffix == ".py" for module, name, line in _imports(p)]
    assert reexports(imports) == []
    assert reexports([*imports, ("planted.py", "agent.runs", "Plan", 1)]) == [
        "planted.py:1 takes Plan from agent.runs, which imports it"]


def test_every_module_path_spelled_here_or_named_outside_exists() -> None:
    assert [p for p in PUBLIC if not resolves(p)] == []
    assert unresolved(_area_lines()) == []
    assert unresolved([("planted", f"{PKG}.runs.RunManager and {PKG}/config.py, {PKG}.app:SOURCE_SHA")]) == [
        f"planted: {PKG}.runs.RunManager", f"planted: {PKG}/config.py"]
