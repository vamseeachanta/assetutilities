#!/usr/bin/env python3
"""
Universal Slash Command Runner for AssetUtilities

This script allows you to run AssetUtilities slash commands from any directory.
Copy this file anywhere and run it to execute commands.

Usage:
    python run_slash_command.py /modernize-deps --target-dir .
    python run_slash_command.py /propagate-commands --target-dir /path/to/repos
"""

import sys
import os
from pathlib import Path
import subprocess

# Configuration - Update this path if AssetUtilities is in a different location
ASSETUTILITIES_PATH = "../assetutilities"

def run_command_in_directory(directory, command, args):
    """Run a slash command in a specific directory."""
    original_dir = os.getcwd()
    
    try:
        # Change to the target directory
        os.chdir(directory)
        
        # Build the command
        cmd = [sys.executable, "./slash_commands.py", command] + args
        
        sys.stdout.write(f"Running in: {directory}\n")
        sys.stdout.write(f"Command: {' '.join(cmd)}\n")
        sys.stdout.write("\n")
        
        # Run the command
        result = subprocess.run(cmd, capture_output=False, text=True)
        return result.returncode
        
    finally:
        # Always return to original directory
        os.chdir(original_dir)

def main():
    """Main entry point."""
    if len(sys.argv) < 2:
        sys.stdout.write("Universal Slash Command Runner for AssetUtilities\n")
        sys.stdout.write("=" * 50 + "\n")
        sys.stdout.write("\nUsage:\n")
        sys.stdout.write("  python run_slash_command.py <command> [options]\n")
        sys.stdout.write("\nAvailable commands:\n")
        sys.stdout.write("  /modernize-deps      - Modernize dependency management\n")
        sys.stdout.write("  /propagate-commands  - Distribute commands to other repos\n")
        sys.stdout.write("\nExamples:\n")
        sys.stdout.write("  python run_slash_command.py /modernize-deps --target-dir .\n")
        sys.stdout.write("  python run_slash_command.py /propagate-commands --dry-run\n")
        sys.stdout.write(f"\nAssetUtilities location: {ASSETUTILITIES_PATH}\n")
        return 1
    
    # Get command and arguments
    command = sys.argv[1]
    args = sys.argv[2:] if len(sys.argv) > 2 else []
    
    # Check if AssetUtilities exists
    assetutils_path = Path(ASSETUTILITIES_PATH)
    if not assetutils_path.exists():
        sys.stderr.write(f"AssetUtilities not found at: {ASSETUTILITIES_PATH}\n")
        sys.stderr.write("   Please update ASSETUTILITIES_PATH in this script\n")
        return 1
    
    # Check if slash_commands.py exists
    slash_cmd_path = assetutils_path / "slash_commands.py"
    if not slash_cmd_path.exists():
        sys.stderr.write("slash_commands.py not found in AssetUtilities\n")
        return 1
    
    # Resolve explicit targets while still in the caller's directory.
    has_target = False
    for i, arg in enumerate(args):
        if arg == "--target-dir":
            if i + 1 == len(args) or args[i + 1].startswith("--") or not args[i + 1]:
                sys.stderr.write("--target-dir requires a directory\n")
                return 1
            args[i + 1] = os.path.abspath(args[i + 1])
            has_target = True
        elif arg.startswith("--target-dir="):
            target = arg.split("=", 1)[1]
            if not target:
                sys.stderr.write("--target-dir requires a directory\n")
                return 1
            args[i] = "--target-dir=" + os.path.abspath(target)
            has_target = True

    if not has_target:
        if command == "/modernize-deps":
            args.extend(["--target-dir", os.getcwd()])
        elif command == "/propagate-commands":
            args.extend(["--target-dir", ".."])

    # Run the command
    sys.stdout.write("Running AssetUtilities Slash Command\n")
    sys.stdout.write("=" * 50 + "\n")
    
    return run_command_in_directory(str(assetutils_path), command, args)

if __name__ == "__main__":
    sys.stdout.reconfigure(errors="backslashreplace")
    sys.exit(main())