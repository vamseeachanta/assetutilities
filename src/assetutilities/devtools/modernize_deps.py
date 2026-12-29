"""
Modernize Dependencies Module - Consolidate and modernize dependency management
"""

import ast
import re
import shutil
from pathlib import Path
from typing import List, Dict, Tuple
import tempfile
import logging

import tomli_w
from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.utils import InvalidName, canonicalize_name
from packaging.version import Version

from ._validation import _blank

try:
    import tomllib
except ImportError:  # Python 3.9 and 3.10
    import tomli as tomllib

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(message)s')
logger = logging.getLogger(__name__)

DEFAULT_PYTHON = "3.11"


def _pin_matches(pin: str, constraint: SpecifierSet) -> bool:
    """A major.minor request lets uv choose any compatible patch release."""
    version = Version(pin)
    if version in constraint:
        return True
    if not re.fullmatch(r"\d+\.\d+", pin):
        return False

    # Between constraint boundaries all final patches have the same result.
    # Test zero, each boundary and its successor (strict bounds and exclusions).
    patches = {0}
    for spec in constraint:
        boundary = Version(spec.version.removesuffix(".*"))
        if boundary.release[:2] == version.release:
            patches.update((boundary.micro, boundary.micro + 1))
    return any(Version(f"{pin}.{patch}") in constraint for patch in patches)


class DependencyModernizer:
    """Modernize dependency management across repositories."""
    
    def __init__(self, repo_path: Path, backup: bool = True):
        self.repo_path = Path(repo_path)
        self.backup = backup
        self.backup_dir = None
        self.use_default_pin = True
        self.dependencies = set()
        self.dev_dependencies = set()
        self.report = {
            "repo": repo_path.name,
            "files_processed": 0,
            "dependencies_found": 0,
            "files_created": [],
            "files_removed": [],
            "errors": []
        }
    
    def create_backup(self):
        """Create backup of important files."""
        if not self.backup:
            return
        
        self.backup_dir = Path(tempfile.mkdtemp(prefix=f"{self.repo_path.name}_backup_"))
        files = self.find_requirements_files()
        files.extend(self.repo_path / name for name in ("pyproject.toml", "uv.toml", ".python-version"))
        for path in files:
            if path.exists():
                target = self.backup_dir / path.relative_to(self.repo_path)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, target)

    def find_requirements_files(self) -> List[Path]:
        """Find all requirements files in the repository."""
        patterns = [
            "requirements*.txt",
            "**/requirements*.txt",
            "reqs*.txt",
            "**/reqs*.txt"
        ]
        
        req_files = []
        for pattern in patterns:
            req_files.extend(self.repo_path.glob(pattern))
        
        # Also check for setup.py
        setup_py = self.repo_path / "setup.py"
        if setup_py.exists():
            req_files.append(setup_py)
        
        return list(set(req_files))
    
    def parse_requirements_file(self, file_path: Path) -> Tuple[set, set]:
        """Read a UTF-8 Path with one requirement per line or a single setup call.

        Only a top-level setup() or setuptools.setup() with explicit keywords
        and literal install_requires is supported. Never execute project code.
        """
        if not isinstance(file_path, Path) or _blank(file_path.name):
            raise ValueError("file_path must be a nonblank file Path")
        deps = set()
        dev_deps = set()

        try:
            content = file_path.read_text(encoding="utf-8")
            if file_path.name == "setup.py":
                tree = ast.parse(content)
                calls = [
                    node for node in ast.walk(tree)
                    if isinstance(node, ast.Call)
                    and ast.unparse(node.func) in ("setup", "setuptools.setup")
                ]
                if len(calls) != 1 or not any(
                    isinstance(stmt, ast.Expr) and stmt.value is calls[0] for stmt in tree.body
                ):
                    raise ValueError("Expected one unconditional top-level setup() call")
                call = calls[0]
                keywords = {kw.arg: kw.value for kw in call.keywords}
                if call.args or None in keywords or len(keywords) != len(call.keywords):
                    raise ValueError("Use unique, explicit setup() keywords without **kwargs")
                for key in ("python_requires", "extras_require"):
                    if key in keywords:
                        raise ValueError(f"Cannot migrate setup() {key} safely")
                if "install_requires" in keywords:
                    items = ast.literal_eval(keywords["install_requires"])
                    if not isinstance(items, (list, tuple)):
                        raise ValueError("install_requires must be a literal list or tuple")
                    for item in items:
                        Requirement(item)
                        deps.add(item)
            else:
                # pip joins continued lines before it strips comments. A URL
                # and its suffix can each pass Requirement() independently.
                lines = content.splitlines()
                if any(line.rstrip().endswith("\\") for line in lines):
                    raise ValueError("Unsupported pip line continuation")
                target = dev_deps if re.search("dev|test", file_path.name, re.I) else deps
                for line in lines:
                    # Keep URL fragments. Refuse pip directives (including -r)
                    # and other lines that cannot be represented as project dependencies.
                    line = re.sub(r"(^|\s+)#.*", "", line).strip()
                    if line:
                        Requirement(line)
                        target.add(line)
        except (OSError, SyntaxError, TypeError, ValueError) as exc:
            self.report["errors"].append(f"Error parsing {file_path}: {exc}")
        return deps, dev_deps

    def collect_all_dependencies(self):
        """Collect all dependencies from various files."""
        req_files = self.find_requirements_files()
        self.report["files_processed"] = len(req_files)
        
        for req_file in req_files:
            logger.info(f"  📄 Processing: {req_file.relative_to(self.repo_path)}")
            deps, dev_deps = self.parse_requirements_file(req_file)
            self.dependencies.update(deps)
            self.dev_dependencies.update(dev_deps)
        
        self.report["dependencies_found"] = len(self.dependencies) + len(self.dev_dependencies)
    
    def create_pyproject_toml(self):
        """Merge static arrays of requirement strings into a UTF-8 project.

        Extra names must be valid and unique under PEP 685 normalization.
        Keep the original TOML key when adding development requirements.
        """
        if self.report["errors"]:
            raise ValueError(self.report["errors"][0])

        path = self.repo_path / "pyproject.toml"
        config = tomllib.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        config.setdefault("build-system", {
            "requires": ["setuptools>=61.0", "wheel"],
            "build-backend": "setuptools.build_meta",
        })
        project = config.setdefault("project", {
            "name": self.repo_path.name,
            "version": "0.1.0",
            "description": f"Modernized {self.repo_path.name}",
            "readme": "README.md",
            "license": {"text": "MIT"},
            "requires-python": ">=3.9",
            "optional-dependencies": {
                "test": ["pytest>=7.0", "pytest-cov>=4.0"],
                "docs": ["sphinx>=6.0"],
            },
        })
        if {"dependencies", "optional-dependencies"} & set(project.get("dynamic", [])):
            raise ValueError("Cannot replace dynamic project dependencies")

        constraint = SpecifierSet(project.get("requires-python", ""))
        version_file = self.repo_path / ".python-version"
        if version_file.exists():
            pin = version_file.read_text(encoding="utf-8").strip()
            if not _pin_matches(pin, constraint):
                raise ValueError(f".python-version {pin} conflicts with requires-python {constraint}")
        else:
            # Leave interpreter selection to uv and the project's requires-python.
            self.use_default_pin = Version(DEFAULT_PYTHON) in constraint

        extras = project.setdefault("optional-dependencies", {})
        if not isinstance(extras, dict):
            raise ValueError("Project optional-dependencies must be a table of extras")
        extra_names = {}
        for name in extras:
            # Some packaging versions accept Unicode case equivalents or a final newline.
            if not name.isascii() or name != name.strip():
                raise ValueError(f"Invalid extra name {name!r}")
            try:
                normalized = canonicalize_name(name, validate=True)
            except InvalidName as exc:
                raise ValueError(f"Invalid extra name {name!r}") from exc
            if normalized in extra_names:
                raise ValueError(f"Conflicting extras {extra_names[normalized]!r} and {name!r}")
            extra_names[normalized] = name

        dev_key = extra_names.get("dev", "dev")
        runtime = project.get("dependencies", [])
        for items in [runtime, *extras.values()]:
            if not isinstance(items, list):
                raise ValueError("Project dependencies must be arrays")
            for item in items:
                if _blank(item):
                    raise ValueError("Project dependencies must be nonblank requirement strings")
                Requirement(item)
        self.dependencies.update(runtime)
        self.dev_dependencies.update(extras.get(dev_key, []))
        self.report["dependencies_found"] = len(self.dependencies) + len(self.dev_dependencies)
        project["dependencies"] = sorted(self.dependencies)
        if self.dev_dependencies:
            extras[dev_key] = sorted(self.dev_dependencies)
        elif not path.exists():
            extras[dev_key] = ["pytest>=7.0", "ruff", "black>=23.0"]

        content = tomli_w.dumps(config)
        if tomllib.loads(content) != config:
            raise ValueError("Generated TOML did not preserve the project configuration")
        path.write_text(content, encoding="utf-8")
        self.report["files_created"].append("pyproject.toml")
        logger.info("  ✅ Created/Updated pyproject.toml")

    @property
    def _uv_config_path(self) -> Path:
        """Locate uv settings without shadowing a project's [tool.uv] table."""
        standalone = self.repo_path / "uv.toml"
        project = self.repo_path / "pyproject.toml"
        if not standalone.exists() and project.exists():
            config = tomllib.loads(project.read_text(encoding="utf-8"))
            if "uv" in config.get("tool", {}):
                return project
        return standalone

    def create_uv_config(self):
        """Supply defaults only when neither uv configuration exists."""
        path = self._uv_config_path
        if not path.exists():
            path.write_text("compile-bytecode = true\n", encoding="utf-8")
            self.report["files_created"].append("uv.toml")

    def create_python_version(self):
        """Keep a supplied pin and only install a compatible default."""
        version_file = self.repo_path / ".python-version"
        if self.use_default_pin and not version_file.exists():
            version_file.write_text(DEFAULT_PYTHON + "\n", encoding="utf-8")
            self.report["files_created"].append(".python-version")

    def create_setup_script(self):
        """Create setup_uv_env.sh script."""
        script_path = self.repo_path / "setup_uv_env.sh"
        if script_path.exists():
            return
        
        content = '''#!/bin/bash
# Setup script for {name} with uv package manager

echo "Setting up {name} environment with uv..."

# Check if uv is installed
if ! command -v uv &> /dev/null; then
    echo "Installing uv..."
    curl -LsSf https://astral.sh/uv/install.sh | sh
    export PATH="$HOME/.cargo/bin:$PATH"
fi

# Create virtual environment with uv
echo "Creating virtual environment..."
uv venv

# Activate virtual environment
source .venv/bin/activate

# Install dependencies from pyproject.toml
echo "Installing dependencies..."
uv pip install -e .

# Install development dependencies
echo "Installing development dependencies..."
uv pip install -e ".[dev]"

# Verify installation
echo "Verifying installation..."
python -c "print('Environment setup complete!')"

echo "Setup complete! Activate the environment with: source .venv/bin/activate"
'''.format(name=self.repo_path.name)
        
        script_path.write_text(content)
        script_path.chmod(0o755)
        self.report["files_created"].append("setup_uv_env.sh")
        logger.info("  ✅ Created setup_uv_env.sh")
    
    def update_requirements_txt(self):
        """Keep pip install -r requirements.txt effective for runtime dependencies."""
        req_file = self.repo_path / "requirements.txt"
        content = "".join(f"{dep}\n" for dep in sorted(self.dependencies))
        req_file.write_text(content, encoding="utf-8")

    def cleanup_redundant_files(self):
        """Remove redundant requirements files."""
        patterns_to_remove = [
            "**/requirements*.txt",
            "reqs*.txt",
            "**/reqs*.txt"
        ]
        
        # Keep only the root requirements.txt
        root_req = self.repo_path / "requirements.txt"
        
        for pattern in patterns_to_remove:
            for file_path in self.repo_path.glob(pattern):
                if file_path != root_req and file_path.exists():
                    try:
                        file_path.unlink()
                        self.report["files_removed"].append(str(file_path.relative_to(self.repo_path)))
                        logger.info(f"  🗑️  Removed {file_path.relative_to(self.repo_path)}")
                    except Exception as e:
                        self.report["errors"].append(f"Could not remove {file_path}: {e}")
    
    def validate_installation(self) -> bool:
        """Validate that the modernization was successful."""
        required_files = ["pyproject.toml", "setup_uv_env.sh"]
        if self._uv_config_path.name == "uv.toml":
            required_files.append("uv.toml")
        if self.use_default_pin:
            required_files.append(".python-version")
        
        for file_name in required_files:
            if not (self.repo_path / file_name).exists():
                self.report["errors"].append(f"Missing required file: {file_name}")
                return False
        
        return True
    
    def modernize(self) -> Dict:
        """Execute the complete modernization process."""
        logger.info(f"\n🔄 Processing: {self.repo_path.name}")
        
        try:
            # Collect first so unreadable inputs stop the migration before any writes.
            self.collect_all_dependencies()
            if self.report["errors"]:
                self.report["success"] = False
                return self.report
            self.create_backup()
            
            # Validate and merge existing configuration before cleanup.
            self.create_pyproject_toml()
            
            # Step 4: Create uv configuration
            self.create_uv_config()
            
            # Step 5: Create .python-version
            self.create_python_version()
            
            # Step 6: Create setup script
            self.create_setup_script()
            
            # Step 7: Update requirements.txt
            self.update_requirements_txt()
            
            # Step 8: Cleanup redundant files
            self.cleanup_redundant_files()
            
            # Step 9: Validate
            success = not self.report["errors"] and self.validate_installation()
            self.report["success"] = success
            
            if success:
                logger.info(f"  ✅ Successfully modernized {self.repo_path.name}")
                logger.info(f"  📊 Dependencies: {self.report['dependencies_found']} consolidated")
            else:
                logger.error(f"  ❌ Modernization incomplete for {self.repo_path.name}")
            
        except Exception as e:
            self.report["errors"].append(str(e))
            self.report["success"] = False
            logger.error(f"  ❌ Error modernizing {self.repo_path.name}: {e}")
        
        return self.report


def find_python_repositories(base_dir: Path) -> List[Path]:
    """Find all Python repositories in the given directory."""
    repos = []
    
    for item in base_dir.iterdir():
        if item.is_dir() and not item.name.startswith('.'):
            # Check if it's a Python repository
            indicators = [
                item / "setup.py",
                item / "pyproject.toml",
                item / "requirements.txt",
                item / "setup.cfg"
            ]
            
            # Also check for Python files
            has_py_files = len(list(item.glob("*.py"))) > 0 or len(list(item.glob("**/*.py"))) > 0
            
            if any(indicator.exists() for indicator in indicators) or has_py_files:
                repos.append(item)
    
    return sorted(repos)


def modernize_repository(repo_path: Path, backup: bool = True) -> Dict:
    """Modernize a single repository."""
    modernizer = DependencyModernizer(repo_path, backup)
    return modernizer.modernize()