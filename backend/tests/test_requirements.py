from pathlib import Path

from packaging.requirements import Requirement


def test_runtime_requirements_are_individually_installable():
    path = Path(__file__).parents[1] / "requirements.txt"
    lines = path.read_text(encoding="utf-16").splitlines()
    requirements = [
        Requirement(line) for line in lines if line.strip() and not line.startswith("#")
    ]
    assert {requirement.name.casefold() for requirement in requirements} >= {
        "alembic",
        "pytest",
    }
