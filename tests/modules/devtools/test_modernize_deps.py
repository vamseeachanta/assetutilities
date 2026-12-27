"""Exercise the full migration on synthetic repositories."""

import tomllib

import pytest

from assetutilities.devtools.modernize_deps import modernize_repository


def migrate(root):
    report = modernize_repository(root, backup=False)
    assert report["success"], report["errors"]
    return tomllib.loads((root / "pyproject.toml").read_text())["project"]


@pytest.mark.parametrize("path, data", [
    ("service/requirements-prod.txt", b"numpy\n# caf\xe9\n"),
    ("pyproject.toml", b"[project"),
    ("requirements.txt", b"-r base.txt\n"),
    ("setup.py", b"setup(install_requires=['not a requirement'])"),
    ("setup.py", b"setup(install_requires=packages)"),
])
def test_invalid_or_unsupported_sources_stop_before_writes(tmp_path, path, data):
    source = tmp_path / path
    source.parent.mkdir(exist_ok=True)
    source.write_bytes(data)
    (tmp_path / "base.txt").write_text("numpy\n")
    report = modernize_repository(tmp_path, backup=False)
    assert not report["success"] and report["errors"]
    assert source.read_bytes() == data
    assert (tmp_path / "base.txt").read_text() == "numpy\n"
    assert not (tmp_path / "uv.toml").exists()
    if path != "pyproject.toml":
        assert not (tmp_path / "pyproject.toml").exists()


def test_custom_setup_script_survives(tmp_path):
    script = tmp_path / "setup_uv_env.sh"
    script.write_text("echo custom\n")
    (tmp_path / "requirements.txt").write_text("numpy\n")
    migrate(tmp_path)
    assert script.read_text() == "echo custom\n"


def test_rerun_preserves_pins_and_other_extras(tmp_path):
    (tmp_path / "requirements.txt").write_text("numpy==2.1.0\n")
    (tmp_path / "requirements-dev.txt").write_text("pytest==8.3.4\n")
    migrate(tmp_path)
    path = tmp_path / "pyproject.toml"
    path.write_text(path.read_text() + '\n[tool.example]\nenabled = true\n')
    project = migrate(tmp_path)
    assert project["dependencies"] == ["numpy==2.1.0"]
    assert project["optional-dependencies"]["dev"] == ["pytest==8.3.4"]
    assert tomllib.loads(path.read_text())["tool"]["example"]["enabled"]


def test_existing_dependencies_are_merged(tmp_path):
    (tmp_path / "pyproject.toml").write_text(
        '[project]\ndependencies = ["numpy"]\n[project.optional-dependencies]\n'
        'dev = ["ruff"]\nplot = ["matplotlib"]\n'
    )
    (tmp_path / "requirements.txt").write_text("scipy\n")
    (tmp_path / "requirements-dev.txt").write_text("pytest\n")
    project = migrate(tmp_path)
    assert project["dependencies"] == ["numpy", "scipy"]
    assert project["optional-dependencies"]["dev"] == ["pytest", "ruff"]
    assert project["optional-dependencies"]["plot"] == ["matplotlib"]


@pytest.mark.parametrize("pin", ["3.12", "3.11"])
def test_interpreter_constraint(tmp_path, pin):
    project = tmp_path / "pyproject.toml"
    original = '[project]\nrequires-python = ">=3.12"\n'
    project.write_text(original)
    version = tmp_path / ".python-version"
    version.write_text(pin + "\n")
    if pin == "3.12":
        assert migrate(tmp_path)["requires-python"] == ">=3.12"
    else:
        assert not modernize_repository(tmp_path, backup=False)["success"]
        assert project.read_text() == original
    assert version.read_text() == pin + "\n"


def test_conditional_dependency_round_trips(tmp_path):
    marker = 'tomli; python_version < "3.11"'
    (tmp_path / "requirements.txt").write_text(marker + "\n")
    assert migrate(tmp_path)["dependencies"] == [marker]


def test_literal_setup_list_is_parsed_without_execution(tmp_path):
    (tmp_path / "setup.py").write_text(
        "raise RuntimeError()\nsetup(install_requires=['numpy', 'scipy'])"
    )
    assert migrate(tmp_path)["dependencies"] == ["numpy", "scipy"]


def test_compatibility_requirements_install_runtime_pin(tmp_path):
    requirements = tmp_path / "requirements.txt"
    requirements.write_text("numpy==2.1.0\n")
    migrate(tmp_path)
    assert "numpy==2.1.0" in requirements.read_text().splitlines()


def test_default_pin_never_overrides_a_newer_constraint(tmp_path):
    (tmp_path / "pyproject.toml").write_text('[project]\nrequires-python = ">=3.12"\n')
    assert migrate(tmp_path)["requires-python"] == ">=3.12"
    assert not (tmp_path / ".python-version").exists()


def test_backup_covers_nested_inputs_before_cleanup(tmp_path, monkeypatch):
    from assetutilities.devtools.modernize_deps import DependencyModernizer

    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    root = tmp_path / "example"
    source = root / "service" / "requirements-prod.txt"
    source.parent.mkdir(parents=True)
    source.write_text("numpy\n")
    migration = DependencyModernizer(root)
    assert migration.modernize()["success"]
    assert (migration.backup_dir / source.relative_to(root)).read_text() == "numpy\n"
