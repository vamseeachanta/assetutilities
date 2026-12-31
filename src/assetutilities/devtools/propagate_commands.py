"""
Propagate Commands Module - Distribute slash commands across repositories
"""

import json
import os
import shutil
import stat
from contextlib import ExitStack, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp
from typing import List, Dict, Optional
import logging
from datetime import datetime

from ._validation import _blank

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(message)s')
logger = logging.getLogger(__name__)
_NO_ROLLBACK = object()


@contextmanager
def _installation_lock(repo_path: Path):
    """Keep a stable lock file across registry replacements and process exits."""
    directory = repo_path / ".agent-os"
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / ".propagate.lock").open("a+b") as lock:
        lock.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def _move_new_command(source: Path, target: Path):
    """Move a private command to an unused file path on the same filesystem."""
    for path in (source, target):
        if not isinstance(path, Path) or _blank(path.name) or "\0" in str(path):
            raise ValueError("expected a command file path")
    if os.name == "nt":
        # Windows rename refuses an occupied destination, even for read-only files.
        source.rename(target)
    else:
        os.link(source, target, follow_symlinks=False)
        source.unlink()


def _remove_new_command(path: Path, installed: os.stat_result, contents: bytes):
    """Undo a new file given its nonblank Path, original stat_result and bytes.

    Restore independent saves. Keep the file recoverable if the filesystem
    cannot exclude writers during verification and deletion.
    """
    if not isinstance(path, Path) or _blank(path.name) or "\0" in str(path):
        raise ValueError("expected a command file path")
    if not isinstance(installed, os.stat_result) or not isinstance(contents, bytes):
        raise TypeError("expected the installed command's stat and bytes")
    try:
        if not os.path.samestat(path.lstat(), installed):
            return
    except FileNotFoundError:
        return

    # Take the directory entry atomically. Never unlink the public name, even
    # if an editor replaces it between the initial identity check and rename.
    directory = Path(mkdtemp(dir=path.parent, prefix=".rollback-"))
    candidate = directory / path.name
    retained = False
    try:
        try:
            path.rename(candidate)
        except FileNotFoundError:
            return
        for step in ("unlink", "chmod", "retry"):
            current = candidate.lstat()
            if (
                not os.path.samestat(current, installed)
                or current.st_size != installed.st_size
                or current.st_mtime_ns != installed.st_mtime_ns
            ):
                return
            if step == "chmod":
                if candidate.read_bytes() != contents:
                    return
                candidate.chmod(current.st_mode | stat.S_IWRITE)
                continue

            # Rename isolates the name, but open writers follow the file.
            # Exclude them through unlink, reacquiring after any chmod.
            with ExitStack() as guard:
                try:
                    if os.name == "nt":
                        import _winapi

                        # Share reads and deletion, never writes.
                        handle = _winapi.CreateFile(
                            str(candidate), _winapi.GENERIC_READ, 0x01 | 0x04,
                            0, _winapi.OPEN_EXISTING, 0, 0,
                        )
                        guard.callback(_winapi.CloseHandle, handle)
                    else:
                        import fcntl
                        import signal

                        if not hasattr(fcntl, "F_SETLEASE") or not hasattr(fcntl, "F_SETSIG"):
                            raise OSError("file leases unavailable")
                        fd = guard.enter_context(candidate.open("rb")).fileno()
                        # A competing open must not terminate us with SIGIO.
                        fcntl.fcntl(fd, fcntl.F_SETSIG, signal.SIGURG)
                        fcntl.fcntl(fd, fcntl.F_SETLEASE, fcntl.F_RDLCK)
                except OSError as exc:
                    retained = True
                    logger.warning(
                        "Could not exclude writers (%s), saved file at %s", exc, candidate
                    )
                    return
                if candidate.read_bytes() != contents:
                    return
                try:
                    candidate.unlink()
                    return
                except PermissionError:
                    if step == "retry" or current.st_mode & stat.S_IWRITE:
                        raise
    finally:
        # Never recursively clean this directory. If another save occupies
        # the public path, preserve both files and report the recovery path.
        if not retained and (candidate.exists() or candidate.is_symlink()):
            try:
                _move_new_command(candidate, path)
            except OSError as exc:
                message = f"Could not restore {path}, saved file at {candidate}"
                logger.error(message)
                raise OSError(message) from exc
        if not retained:
            directory.rmdir()


class CommandPropagator:
    """Propagate slash commands across multiple repositories."""
    
    # Standard locations to look for custom commands
    COMMAND_LOCATIONS = [
        ".agent-os/commands",
        ".git-commands",
        "scripts/slash_commands",
        ".claude/commands",
        "slash_commands"
    ]
    
    def __init__(self, source_repo: Path, target_dir: Path, force: bool = False):
        self.source_repo = Path(source_repo)
        self.target_dir = Path(target_dir)
        self.force = force
        self.commands_found = {}
        self.command_registry = {}
        
    def discover_commands(self) -> Dict[str, Dict]:
        """Read UTF-8 Python commands and the optional UTF-8 source registry."""
        commands = {}
        
        for location in self.COMMAND_LOCATIONS:
            cmd_path = self.source_repo / location
            if cmd_path.exists():
                if cmd_path.is_dir():
                    # Look for Python files in the directory
                    for py_file in cmd_path.glob("*.py"):
                        if py_file.name != "__init__.py":
                            command_name = self._extract_command_name(py_file)
                            if command_name:
                                commands[command_name] = {
                                    "file": py_file,
                                    "location": location,
                                    "type": "python",
                                    "description": self._extract_description(py_file)
                                }
                elif cmd_path.suffix == ".py":
                    # Single Python file
                    command_name = self._extract_command_name(cmd_path)
                    if command_name:
                        commands[command_name] = {
                            "file": cmd_path,
                            "location": str(cmd_path.parent.relative_to(self.source_repo)),
                            "type": "python",
                            "description": self._extract_description(cmd_path)
                        }
        
        # Look for command registry file
        registry_file = self.source_repo / ".command-registry.json"
        if registry_file.exists():
            with open(registry_file, "r", encoding="utf-8") as f:
                self.command_registry = json.load(f)
        
        self.commands_found = commands
        return commands
    
    def _extract_command_name(self, file_path: Path) -> Optional[str]:
        """Extract the command name from a UTF-8 Python file or its filename."""
        try:
            content = file_path.read_text(encoding="utf-8")
            
            # Look for command name in docstring or comments
            import re
            
            # Pattern 1: /command-name in docstring
            pattern1 = r'"""\s*/([a-z-]+)'
            match = re.search(pattern1, content)
            if match:
                return f"/{match.group(1)}"
            
            # Pattern 2: Command name in first line comment
            pattern2 = r'^#\s*/([a-z-]+)'
            match = re.search(pattern2, content, re.MULTILINE)
            if match:
                return f"/{match.group(1)}"
            
            # Fallback to filename
            name = file_path.stem.replace('_', '-')
            if name and not name.startswith('.'):
                return f"/{name}"
                
        except Exception as e:
            logger.debug(f"Could not extract command name from {file_path}: {e}")
        
        return None
    
    def _extract_description(self, file_path: Path) -> str:
        """Extract the description from a UTF-8 Python file's docstring."""
        try:
            content = file_path.read_text(encoding="utf-8")
            
            # Extract docstring
            import ast
            tree = ast.parse(content)
            docstring = ast.get_docstring(tree)
            
            if docstring:
                # Get first non-empty line after command name
                lines = docstring.split('\n')
                for line in lines:
                    line = line.strip()
                    if line and not line.startswith('/'):
                        return line[:100]  # Limit description length
            
        except Exception as e:
            logger.debug(f"Could not extract description from {file_path}: {e}")
        
        return "Custom slash command"
    
    def create_command_structure(self, repo_path: Path) -> bool:
        """Create UTF-8 command files under a repository directory path."""
        try:
            # Create .agent-os/commands directory
            commands_dir = repo_path / ".agent-os" / "commands"
            commands_dir.mkdir(parents=True, exist_ok=True)
            
            # Create __init__.py
            init_file = commands_dir / "__init__.py"
            if not init_file.exists():
                init_file.write_text('"""Agent OS Custom Commands"""\n', encoding="utf-8")
            
            # Create command wrapper
            wrapper_file = repo_path / "slash_commands.py"
            if not wrapper_file.exists() or self.force:
                wrapper_content = self._generate_command_wrapper()
                wrapper_file.write_text(wrapper_content, encoding="utf-8")
                wrapper_file.chmod(0o755)
            
            return True
            
        except Exception as e:
            logger.error(f"Failed to create command structure: {e}")
            return False
    
    def _generate_command_wrapper(self) -> str:
        """Generate the command wrapper script."""
        return '''#!/usr/bin/env python
"""
Slash Command Wrapper - Auto-generated by AssetUtilities DevTools
This file provides a unified interface for all custom slash commands.
"""

import sys
import os
from pathlib import Path
import importlib.util

# Add command directory to path
COMMAND_DIR = Path(__file__).parent / ".agent-os/commands"
sys.path.insert(0, str(COMMAND_DIR))

def load_command(command_name: str):
    """Dynamically load a command module."""
    # Remove leading slash and convert to module name
    module_name = command_name.lstrip('/').replace('-', '_')
    module_path = COMMAND_DIR / f"{module_name}.py"
    
    if not module_path.exists():
        print(f"❌ Command {command_name} not found!")
        return None
    
    # Load the module
    spec = importlib.util.spec_from_file_location(module_name, module_path)
    if spec and spec.loader:
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)
        return module
    
    return None

def list_available_commands():
    """List all available commands."""
    print("📋 Available Slash Commands:")
    print("=" * 40)
    
    # Load command registry if exists
    registry_file = Path(__file__).parent / ".command-registry.json"
    if registry_file.exists():
        import json
        with open(registry_file, "r", encoding="utf-8") as f:
            registry = json.load(f)
            for cmd, info in registry.get("commands", {}).items():
                print(f"  {cmd:<20} - {info.get('description', 'No description')}")
    
    print()
    print("Usage: ./slash_commands.py <command> [args...]")

def main():
    """Main entry point for slash commands."""
    if len(sys.argv) < 2 or sys.argv[1] in ["--list", "-l", "list"]:
        list_available_commands()
        sys.exit(0)
    
    command = sys.argv[1]
    
    # Load and execute command
    module = load_command(command)
    if module and hasattr(module, 'main'):
        sys.argv = [command] + sys.argv[2:]
        sys.exit(module.main())
    else:
        print(f"❌ Unknown command: {command}")
        sys.exit(1)

if __name__ == "__main__":
    main()
'''
    
    def copy_command_files(
        self, repo_path: Path, *, rollback=_NO_ROLLBACK
    ) -> List[str]:
        """Copy discovered commands into a prepared repository directory.

        Pass a directory Path and omit rollback or supply an ExitStack to
        undo new files if a later step fails. Existing files replaced under
        --force are never removed.
        """
        if not isinstance(repo_path, Path) or any(
            _blank(part) or "\0" in part for part in repo_path.parts
        ):
            raise ValueError("expected a repository directory path")
        if rollback is not _NO_ROLLBACK and not isinstance(rollback, ExitStack):
            raise TypeError("rollback must be an ExitStack")
        copied_files = []
        
        commands_dir = repo_path / ".agent-os" / "commands"
        
        # Check every destination before copying any file, so a refused
        # command cannot leave the others installed but unregistered.
        targets = {}
        for cmd_name, cmd_info in self.commands_found.items():
            target_name = cmd_name.lstrip('/').replace('-', '_') + ".py"
            target_file = commands_dir / target_name
            if target_file.is_dir():
                logger.error("    Command path is a directory: %s", target_file)
                return []
            if not self.force and (target_file.exists() or target_file.is_symlink()):
                logger.error("    Refusing to overwrite %s without --force", target_file)
                return []
            targets[cmd_name] = (cmd_info["file"], target_file)

        with ExitStack() as cleanup:
            for cmd_name, (source_file, target_file) in targets.items():
                try:
                    if not self.force or not (target_file.exists() or target_file.is_symlink()):
                        # Snapshot the completed copy before editors can see it.
                        with TemporaryDirectory(dir=commands_dir) as directory:
                            staged = Path(directory) / target_file.name
                            shutil.copy2(source_file, staged)
                            installed = staged.lstat()
                            contents = staged.read_bytes()
                            _move_new_command(staged, target_file)
                            cleanup.callback(_remove_new_command, target_file, installed, contents)
                    else:
                        shutil.copy2(source_file, target_file)
                except Exception as e:
                    logger.error(f"    Failed to copy {cmd_name}: {e}")
                    return []
                copied_files.append(cmd_name)
                logger.debug(f"    Copied {cmd_name}")

            undo = cleanup.pop_all()
            if rollback is not _NO_ROLLBACK:
                rollback.callback(undo.close)

        return copied_files
    
    def create_command_registry(self, repo_path: Path, commands: List[str]):
        """Register discovered command names in a directory's JSON registry.

        Pass a list of discovered names. An existing UTF-8 registry must be
        a JSON object with an optional commands object.
        """
        if not isinstance(commands, list) or any(
            _blank(name) or name not in self.commands_found for name in commands
        ):
            raise ValueError("Expected a list of discovered command names")
        registry_file = repo_path / ".command-registry.json"
        
        # Load existing registry if exists
        existing_registry = {}
        if registry_file.exists():
            with open(registry_file, "r", encoding="utf-8") as f:
                existing_registry = json.load(f)
            if not isinstance(existing_registry, dict) or not isinstance(
                existing_registry.get("commands", {}), dict
            ):
                raise ValueError("Expected a JSON object with a commands mapping")
        
        # Build new registry
        registry = {
            "version": "1.0.0",
            "last_updated": datetime.now().isoformat(),
            "source": str(self.source_repo),
            "commands": existing_registry.get("commands", {})
        }
        
        # Update with new commands
        for cmd_name in commands:
            cmd_info = self.commands_found[cmd_name]
            registry["commands"][cmd_name] = {
                "description": cmd_info["description"],
                "source": f".agent-os/commands/{cmd_name.lstrip('/').replace('-', '_')}.py",
                "type": cmd_info["type"],
                "last_updated": datetime.now().isoformat()
            }

        # Write registry
        with open(registry_file, "w", encoding="utf-8") as f:
            json.dump(registry, f, indent=2)
        
        return True
    
    def create_commands_documentation(self, repo_path: Path, commands: List[str]):
        """Write UTF-8 COMMANDS.md in a directory for a list of discovered names."""
        if not isinstance(commands, list) or any(
            _blank(name) or name not in self.commands_found for name in commands
        ):
            raise ValueError("Expected a list of discovered command names")
        doc_file = repo_path / "COMMANDS.md"
        if not self.force and (doc_file.exists() or doc_file.is_symlink()):
            return True
        
        content = [
            "# Custom Slash Commands",
            "",
            f"Last updated: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
            f"Propagated from: {self.source_repo.name}",
            "",
            "## Available Commands",
            ""
        ]
        
        for cmd_name in sorted(commands):
            cmd_info = self.commands_found[cmd_name]
            content.append(f"### `{cmd_name}`")
            content.append(f"{cmd_info['description']}")
            content.append("")

        content.extend([
            "## Usage",
            "",
            "```bash",
            "# List all available commands",
            "./slash_commands.py --list",
            "",
            "# Execute a specific command",
            "./slash_commands.py /modernize-deps",
            "```",
            ""
        ])
        
        doc_file.write_text('\n'.join(content), encoding="utf-8")
        return True
    
    def propagate_to_repository(self, repo_path: Path) -> Dict:
        """Install discovered commands in one target repository directory.

        Skip the source directory. A malformed registry or an incomplete
        installation fails the target. Rollback removes unchanged new copies
        when writers can be excluded. If verification or restoration is
        blocked, the log identifies the private recovery path.
        """
        if not isinstance(repo_path, Path) or any(
            _blank(part) or "\0" in part for part in repo_path.parts
        ):
            raise ValueError("expected a repository directory path")
        result = {
            "repo": repo_path.name,
            "success": False,
            "commands_installed": [],
            "errors": []
        }
        
        try:
            # Skip source repository
            if repo_path.resolve() == self.source_repo.resolve():
                result["success"] = True
                result["skipped"] = True
                return result
            
            registry = repo_path / ".command-registry.json"
            with _installation_lock(repo_path), TemporaryDirectory(dir=repo_path) as directory, ExitStack() as rollback:
                if not self.create_command_structure(repo_path):
                    result["errors"].append("Failed to create command structure")
                    return result

                # Stage on the same filesystem so publication is one atomic replace.
                staged = Path(directory) / registry.name
                if registry.exists():
                    shutil.copy(registry, staged)
                self.create_command_registry(staged.parent, list(self.commands_found))

                copied_commands = self.copy_command_files(repo_path, rollback=rollback)
                missing = self.commands_found.keys() - set(copied_commands)
                if missing:
                    result["errors"].append("Not installed: " + ", ".join(sorted(missing)))
                    return result

                self.create_commands_documentation(repo_path, copied_commands)
                staged.replace(registry)
                rollback.pop_all()
                result["commands_installed"] = copied_commands

            result["success"] = True
            
        except Exception as e:
            result["errors"].append(str(e))
        
        return result


def find_repositories(base_dir: Path, include_non_git: bool = False) -> List[Path]:
    """Find all repositories in the given directory."""
    repos = []
    
    for item in base_dir.iterdir():
        if item.is_dir() and not item.name.startswith('.'):
            # Check if it's a git repository
            if (item / ".git").exists():
                repos.append(item)
            elif include_non_git:
                # Include non-git directories that look like projects
                if any((item / indicator).exists() for indicator in 
                       ["setup.py", "pyproject.toml", "package.json", "Makefile"]):
                    repos.append(item)
    
    return sorted(repos)