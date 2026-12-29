"""Exercise the full migration on synthetic repositories."""

import tomllib

import pytest

from assetutilities.devtools.modernize_deps import DependencyModernizer, modernize_repository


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


def test_migration_reuses_existing_dev_extra_on_rerun(tmp_path):
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo"\nversion = "1"\n'
        '[project.optional-dependencies]\nDev = ["pytest"]\n'
    )
    (tmp_path / "requirements-dev.txt").write_text("ruff\n")
    for _ in range(2):
        assert migrate(tmp_path)["optional-dependencies"] == {"Dev": ["pytest", "ruff"]}


@pytest.mark.parametrize("extras", [
    'Dev = ["pytest"]\ndev = ["black"]',
    'Test__Tools = ["pytest"]\n"test.-tools" = ["black"]',
    '"bad name" = ["pytest"]',
    '"Dev\\n" = ["pytest"]',
    '"K" = ["pytest"]',
])
def test_invalid_extra_names_stop_before_writes(tmp_path, extras):
    project = tmp_path / "pyproject.toml"
    original = f"[project.optional-dependencies]\n{extras}\n".encode()
    project.write_bytes(original)
    requirements = tmp_path / "requirements-dev.txt"
    requirements.write_bytes(b"ruff\n")

    report = modernize_repository(tmp_path, backup=False)

    assert not report["success"]
    assert "extra" in report["errors"][0].lower()
    assert set(tmp_path.iterdir()) == {project, requirements}
    assert project.read_bytes() == original
    assert requirements.read_bytes() == b"ruff\n"


@pytest.mark.parametrize("value, message", [
    ('[]', "table of extras"),
    ('{Dev = [nan, nan, nan]}', "requirement strings"),
    ('{Dev = ["pytest", false]}', "requirement strings"),
])
def test_invalid_extra_values_are_rejected_at_source(tmp_path, value, message):
    path = tmp_path / "pyproject.toml"
    original = f"[project]\noptional-dependencies = {value}\n"
    path.write_text(original)
    with pytest.raises(ValueError, match=message):
        DependencyModernizer(tmp_path).create_pyproject_toml()
    assert path.read_text() == original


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


@pytest.mark.parametrize("constraint", [">=3.12.4", ">3.12.4,!=3.12.5,<3.12.7", "==3.12.15"])
def test_minor_pin_allows_compatible_patch(tmp_path, constraint):
    (tmp_path / "pyproject.toml").write_text(f'[project]\nrequires-python = "{constraint}"\n')
    pin = tmp_path / ".python-version"
    pin.write_text("3.12\n")
    assert migrate(tmp_path)["requires-python"] == constraint
    assert pin.read_text() == "3.12\n"


@pytest.mark.parametrize("pin, constraint", [
    ("3.12.0", ">=3.12.4"), ("3.12", "!=3.12.*"), ("3.12", ">3.12.4,<3.12.5"),
    ("3.12", "===3.11.1"),
])
def test_incompatible_python_pin_stops_before_writes(tmp_path, pin, constraint):
    project = tmp_path / "pyproject.toml"
    original = f'[project]\nrequires-python = "{constraint}"\n'
    project.write_text(original)
    (tmp_path / ".python-version").write_text(pin)
    report = modernize_repository(tmp_path, backup=False)
    assert not report["success"] and "conflicts" in report["errors"][0]
    assert project.read_text() == original


def test_mixed_dependency_group_survives_rerun(tmp_path):
    path = tmp_path / "pyproject.toml"
    path.write_text(
        '[project]\nname = "demo"\nversion = "1"\n[dependency-groups]\n'
        't = ["pytest"]\ndev = ["ruff", {include-group = "t"}, "black"]\n'
    )
    groups = tomllib.loads(path.read_text())["dependency-groups"]
    (tmp_path / "requirements.txt").write_text("numpy\n")
    for _ in range(2):
        assert migrate(tmp_path)["dependencies"] == ["numpy"]
        assert tomllib.loads(path.read_text())["dependency-groups"] == groups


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
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    root = tmp_path / "example"
    source = root / "service" / "requirements-prod.txt"
    source.parent.mkdir(parents=True)
    source.write_text("numpy\n")
    migration = DependencyModernizer(root)
    assert migration.modernize()["success"]
    assert (migration.backup_dir / source.relative_to(root)).read_text() == "numpy\n"


@pytest.mark.parametrize("setup", [
    pytest.param(
        'install_requires = ["numpy==2.1.0"]\n'
        'kwargs = {"install_requires": install_requires}\n'
        'setup(name="demo", version="1", **kwargs)',
        id="expanded-keywords",
    ),
    pytest.param(
        'import sys\nif sys.platform == "win32":\n'
        '    setup(install_requires=["pywin32"])\n'
        'else:\n    setup(install_requires=["uvloop"])',
        id="platform-branches",
    ),
    pytest.param(
        'setup(install_requires=["numpy"], install_requires=["scipy"])',
        id="duplicate-keyword",
    ),
    pytest.param('if enabled:\n    setup(install_requires=["numpy"])', id="conditional"),
    pytest.param('configure(install_requires=["numpy"])', id="unrelated-call"),
    pytest.param(
        'setup(name="demo", version="1", python_requires=">=3.12", '
        'install_requires=["numpy"], extras_require={"plot": ["matplotlib"]})',
        id="python-and-extras",
    ),
    pytest.param('setup(python_requires=">=3.12")', id="python-only"),
    pytest.param('setup(extras_require={"plot": ["matplotlib"]})', id="extras-only"),
])
def test_unsupported_setup_stops_before_writes(tmp_path, setup):
    source = tmp_path / "setup.py"
    original = "from setuptools import setup\n" + setup + "\n"
    source.write_text(original)
    report = modernize_repository(tmp_path, backup=False)
    assert not report["success"]
    assert "setup.py" in report["errors"][0]
    assert list(tmp_path.iterdir()) == [source]
    assert source.read_text() == original


def test_pip_url_continuation_preserves_nested_input(tmp_path):
    source = tmp_path / "service" / "requirements-prod.txt"
    source.parent.mkdir()
    original = b"demo @ https://example.org/archives/\\\nDemo-1.0.tar.gz\n"
    source.write_bytes(original)
    report = modernize_repository(tmp_path, backup=False)
    assert not report["success"]
    assert "continuation" in report["errors"][0]
    assert source.read_bytes() == original
    assert list(tmp_path.iterdir()) == [source.parent]


def test_project_uv_settings_remain_effective(tmp_path):
    path = tmp_path / "pyproject.toml"
    path.write_text('[project]\nname = "demo"\nversion = "1"\n[tool.uv]\nno-index = true\n')
    for _ in range(2):
        migrate(tmp_path)
        assert not (tmp_path / "uv.toml").exists()
        assert tomllib.loads(path.read_text())["tool"]["uv"] == {"no-index": True}


def test_direct_uv_config_creation_respects_project(tmp_path):
    (tmp_path / "pyproject.toml").write_text("[tool.uv]\nno-index = true\n")
    modernizer = DependencyModernizer(tmp_path)
    modernizer.create_uv_config()
    assert not (tmp_path / "uv.toml").exists()


@pytest.mark.parametrize("value", [None, True, float("nan"), 3j, ""])
def test_parser_refuses_non_paths(tmp_path, value):
    modernizer = DependencyModernizer(tmp_path)
    with pytest.raises(ValueError, match="file_path"):
        modernizer.parse_requirements_file(value)


def test_only_the_setup_call_supplies_runtime_dependencies(tmp_path):
    (tmp_path / "setup.py").write_text(
        'import setuptools\n'
        'other(install_requires=["unrelated"])\n'
        'setuptools.setup(install_requires=("numpy==2.1.0",))\n'
    )
    assert migrate(tmp_path)["dependencies"] == ["numpy==2.1.0"]
    assert (tmp_path / "requirements.txt").read_text() == "numpy==2.1.0\n"
