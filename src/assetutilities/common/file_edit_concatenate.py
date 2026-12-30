# Standard library imports
import itertools
import os
import shutil
import tempfile
from collections.abc import Mapping
from pathlib import Path, PureWindowsPath

# Reader imports
from assetutilities.calculations._checks import require_non_negative
from assetutilities.common._validation import _blank
from assetutilities.common.utilities import is_file_valid_func


class FileConcatenate:
    def __init__(self) -> None:
        pass

    def router(self, cfg):
        if cfg["edit_type"] == "concatenate":
            self.concatenate_files(cfg)

    def concatenate_files(self, cfg):
        if cfg["concatenate_type"] == "array":
            cfg, batch_filename = self.concatenate_files_array(cfg)
        elif cfg["concatenate_type"] == "2d_array":
            cfg, batch_filename = self.concatenate_files_2d_array(cfg)

        return cfg, batch_filename

    def concatenate_files_array(self, cfg):
        output_filename_array = []
        batch_filename_array = []
        for idx in range(0, len(cfg["input"])):
            input_set = cfg["input"][idx]
            output_files = {"ext": [], "no_ext": []}
            input_file_groups = input_set["input_files"]
            input_idx_output_filename_array = []
            for input_file_group_indx in range(0, len(input_file_groups)):
                input_file_group = input_file_groups[input_file_group_indx]
                output_filename = (
                    input_set["output_basename"]
                    + "_"
                    + input_set["input_file_labels"][input_file_group_indx]
                )
                input_idx_output_filename_array.append(output_filename)

                output_dir = input_set.get("output_dir", None)
                if output_dir is None:
                    output_dir = cfg["Analysis"]["analysis_root_folder"]
                else:
                    output_dir = os.path.join(
                        cfg["Analysis"]["analysis_root_folder"], output_dir
                    )
                output_filename_path = os.path.join(output_dir, output_filename)

                file_extension = input_set.get("file_extension", "dat")
                output_filename_path = os.path.join(
                    output_dir, output_filename + "." + file_extension
                )
                output_filename_path_no_ext = os.path.join(output_dir, output_filename)
                output_files["ext"].append(output_filename_path)
                output_files["no_ext"].append(output_filename_path_no_ext)

                cfg = self.concatenate_one_set(
                    cfg, input_file_group, output_filename_path
                )

            output_filename_array.append(input_idx_output_filename_array)
            batch_filename = self.prepare_custom_batch(
                cfg, input_set, idx, output_files
            )

        batch_filename_array.append(batch_filename)

        cfg[cfg["basename"]] = {
            "output_filename": output_filename_array,
            "batch_filename": batch_filename_array,
        }

        return cfg, batch_filename

    def concatenate_one_set(self, cfg, input_files, output_filename_path):
        """Replace a destination path from a nonempty list or tuple of file paths."""
        if not isinstance(input_files, (list, tuple)) or not input_files:
            raise ValueError("input_files requires at least one file")
        analysis_root_folder = cfg["Analysis"]["analysis_root_folder"]
        for field, paths in (
            ("analysis_root_folder", [analysis_root_folder]),
            ("output_filename_path", [output_filename_path]),
            ("input_files", input_files),
        ):
            if any(
                not isinstance(path, (str, os.PathLike))
                or not str(path).strip()
                or "\0" in str(path)
                for path in paths
            ):
                raise ValueError(f"{field} requires nonblank paths")
        # Keep inputs readable even when the destination is one of them.
        destination = Path(output_filename_path)
        # A private staging directory lets new files inherit the normal umask.
        with tempfile.TemporaryDirectory(dir=destination.parent) as staging:
            temporary = Path(staging) / "output"
            with temporary.open("wb") as wfd:
                for f in input_files:
                    _, valid_file = is_file_valid_func(f, analysis_root_folder)
                    with open(valid_file, "rb") as fd:
                        shutil.copyfileobj(fd, wfd)
            if destination.is_file():
                temporary.chmod(destination.stat().st_mode & 0o777)
            os.replace(temporary, destination)

        return cfg

    def concatenate_files_2d_array(self, cfg):
        """Combine nonempty groups of file paths with one text label per file.

        Root, output directory and existing inputs require nonblank text paths
        or PathLike objects. Names, extension and labels are text components.
        Only an empty label is omitted. A case may replace its own input only
        if no other case reads it. Directory names and extensions cannot end
        in a space or period. Configuration and case definitions are mappings.
        An optional batch uses a boolean flag. Enabled batches require a
        boolean extension switch and a nonblank, single-line command.
        """
        jobs = []
        batches = []
        destinations = set()
        protected_inputs = set()
        if not isinstance(cfg, Mapping) or not isinstance(cfg.get("Analysis"), Mapping):
            raise ValueError("Case configuration requires an Analysis mapping")
        root = cfg["Analysis"].get("analysis_root_folder")
        if not isinstance(cfg.get("input"), (list, tuple)) or not cfg["input"]:
            raise ValueError("input requires at least one case definition")
        for idx, input_set in enumerate(cfg["input"]):
            if not isinstance(input_set, Mapping):
                raise ValueError("Each case definition must be a mapping")
            input_file_labels = input_set.get("input_file_labels")
            input_files_2d = input_set.get("input_files")
            if not isinstance(input_files_2d, (list, tuple)) or not input_files_2d:
                raise ValueError("input_files requires at least one file group")
            if (
                not isinstance(input_file_labels, (list, tuple))
                or len(input_file_labels) != len(input_files_2d)
            ):
                raise ValueError("Each input dimension needs one label per file")
            output_dir = input_set.get("output_dir", ".")
            for field, value in (("analysis_root_folder", root), ("output_dir", output_dir)):
                text = os.fspath(value) if isinstance(value, os.PathLike) else value
                if _blank(text) or "\0" in text:
                    raise ValueError(f"{field} requires a nonblank path")
                # Windows strips these suffixes even on directories that do
                # not exist yet. Check components before resolving or writing.
                if any(
                    part != ".." and part.endswith((" ", "."))
                    for part in PureWindowsPath(text).parts
                ):
                    raise ValueError(f"{field} directory names cannot end in a space or period")
            output_dir = Path(root) / output_dir
            file_extension = input_set.get("file_extension", "dat")
            for field, value in (
                ("output_basename", input_set["output_basename"]),
                ("file_extension", file_extension),
            ):
                if _blank(value) or any(c in value for c in "/\\\0\r\n"):
                    raise ValueError(f"{field} must be a nonblank filename component")

            if file_extension.endswith((" ", ".")):
                raise ValueError("file_extension cannot end in a space or period")

            groups = []
            for files, labels in zip(input_files_2d, input_file_labels):
                if not isinstance(files, (list, tuple)) or not files:
                    raise ValueError("input_files groups must be nonempty lists or tuples")
                if not isinstance(labels, (list, tuple)) or len(labels) != len(files):
                    raise ValueError("Each input dimension needs one label per file")
                group = []
                for path, label in zip(files, labels):
                    if not isinstance(label, str) or (label and _blank(label)) or any(
                        c in label for c in "/\\\0\r\n"
                    ):
                        raise ValueError("input_file_labels must be text filename components")
                    text = os.fspath(path) if isinstance(path, os.PathLike) else path
                    if _blank(text) or "\0" in text:
                        raise ValueError("input_files requires nonblank paths")
                    found, source = is_file_valid_func(path, root)
                    if not found:
                        raise FileNotFoundError(path)
                    group.append((Path(source).resolve(), label))
                groups.append(group)

            cases = []
            output_files = {"ext": [], "no_ext": []}
            for case in itertools.product(*groups):
                files, labels = zip(*case)
                name = input_set["output_basename"] + "".join(
                    "_" + label for label in labels if label
                )
                base = os.path.join(output_dir, name)
                path = base + "." + file_extension
                destination = Path(path).resolve()
                protected_inputs.update(source for source in files if source != destination)
                if destination in destinations:
                    raise ValueError(f"Duplicate case output: {path}")
                destinations.add(destination)
                cases.append((files, path))
                output_files["ext"].append(path)
                output_files["no_ext"].append(base)

            batch_filename = self.prepare_custom_batch(
                cfg, input_set, idx, output_files, write=False
            )
            if input_set.get("batch", {}).get("flag"):
                batches.append(Path(batch_filename).resolve())
            jobs.append((input_set, output_dir, cases, output_files))

        conflicts = destinations & protected_inputs
        if conflicts:
            raise ValueError(f"Case output would overwrite another case's input: {min(conflicts)}")
        # Batch writes truncate through links. The union includes even a
        # case's own input, which only that case is allowed to replace.
        if batches:
            occupied = destinations | protected_inputs
            for batch_path in batches:
                if batch_path in occupied or (
                    batch_path.exists()
                    and batch_path.stat().st_nlink > 1
                    and any(path.exists() and batch_path.samefile(path) for path in occupied)
                ):
                    raise ValueError(f"Conflicting batch output: {batch_path}")
                occupied.add(batch_path)

        for input_set_idx, (input_set, output_dir, cases, output_files) in enumerate(jobs):
            output_dir.mkdir(parents=True, exist_ok=True)
            for files, path in cases:
                cfg = self.concatenate_one_set(cfg, files, path)

            batch_filename = self.prepare_custom_batch(
                cfg, input_set, input_set_idx, output_files
            )

        return cfg, batch_filename

    def prepare_custom_batch(self, cfg, input_set, idx, output_files, *, write=True):
        """Validate a batch and return its filename, writing only when enabled.

        Use a nonblank analysis root path and filename component, a nonnegative
        whole group index and boolean switches. Enabled batches require a
        one-line command and a list or tuple of nonblank text target paths.
        """
        analysis = cfg["Analysis"]
        root = analysis["analysis_root_folder"]
        name = analysis["file_name"]
        root_text = os.fspath(root) if isinstance(root, os.PathLike) else root
        if _blank(root_text) or "\0" in root_text:
            raise ValueError("analysis_root_folder requires a nonblank path")
        if _blank(name) or any(c in name for c in "/\\\0\r\n"):
            raise ValueError("file_name must be a nonblank filename component")
        require_non_negative("batch index", idx)
        if idx != int(idx):
            raise ValueError("batch index must be a whole number")
        batch_filename = os.path.join(root, f"{name}_{int(idx)}.bat")
        batch = input_set.get("batch", {"flag": False})
        if not isinstance(batch, dict) or not isinstance(batch.get("flag"), bool):
            raise ValueError("batch requires a boolean flag")
        if not isinstance(write, bool):
            raise ValueError("batch write must be boolean")
        if not batch["flag"]:
            return batch_filename
        if not isinstance(batch.get("extension"), bool):
            raise ValueError("batch extension must be boolean")
        command = batch.get("content")
        if _blank(command) or any(c in command for c in "\0\r\n"):
            raise ValueError("batch content requires a nonblank command")
        targets = output_files.get("ext" if batch["extension"] else "no_ext")
        if not isinstance(targets, (list, tuple)) or not targets or any(
            _blank(path) or any(c in path for c in "\0\r\n") for path in targets
        ):
            raise ValueError("batch requires nonblank output paths")
        if write:
            with open(batch_filename, "w") as stream:
                for target in targets:
                    stream.write(f"{command} {target}\n")
        return batch_filename
