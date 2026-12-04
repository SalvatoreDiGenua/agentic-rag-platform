# I test confrontano le dipendenze pip e uv per rilevare divergenze tra installazioni di
# produzione e di sviluppo.

import tomllib
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name


def _pip_requirements(filename: str, *, encoding: str) -> list[Requirement]:
    path = Path(__file__).parents[1] / filename
    lines = path.read_text(encoding=encoding).splitlines()
    return [
        Requirement(line)
        for line in lines
        if line.strip() and not line.lstrip().startswith("#")
    ]


def test_pip_requirements_separate_runtime_and_development_dependencies():
    runtime = {
        canonicalize_name(requirement.name)
        for requirement in _pip_requirements("requirements.txt", encoding="utf-16")
    }
    development = {
        canonicalize_name(requirement.name)
        for requirement in _pip_requirements("requirements-dev.txt", encoding="utf-8")
    }

    assert {"alembic", "oxrdflib", "pyoxigraph", "uvicorn"} <= runtime
    assert {"pytest", "pre-commit", "ruff"}.isdisjoint(runtime)
    assert {"pytest", "pre-commit", "ruff"} <= development


def test_uv_manifest_preserves_pip_requirements():
    path = Path(__file__).parents[1] / "pyproject.toml"
    manifest = tomllib.loads(path.read_text(encoding="utf-8"))
    runtime = [Requirement(line) for line in manifest["project"]["dependencies"]]
    groups = manifest["dependency-groups"]
    development = [
        Requirement(line)
        for group in groups["dev"]
        for line in groups[group["include-group"]]
    ]
    pip_runtime = _pip_requirements("requirements.txt", encoding="utf-16")

    assert {str(req).split(";", 1)[0] for req in runtime} == {
        str(req) for req in pip_runtime
    }
    assert set(development) == set(
        _pip_requirements("requirements-dev.txt", encoding="utf-8")
    )
    assert {canonicalize_name(req.name) for req in runtime if req.marker} == {
        "pywin32",
        "win32-setctime",
    }
    for requirement in runtime:
        if requirement.marker:
            assert requirement.marker.evaluate({"sys_platform": "win32"})
            assert not requirement.marker.evaluate({"sys_platform": "linux"})
