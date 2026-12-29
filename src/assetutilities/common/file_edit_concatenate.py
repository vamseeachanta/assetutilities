# Standard library imports
import itertools
import os
import shutil
import tempfile
from pathlib import Path

# Reader imports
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

        Each label is a filename component. Only the empty string omits it.
        Validate every group before replacing any destination.
        """
        jobs = []
        destinations = set()
        if not isinstance(cfg["input"], (list, tuple)) or not cfg["input"]:
            raise ValueError("input requires at least one case definition")
        for input_set in cfg["input"]:
            input_file_labels = input_set.get("input_file_labels")
            input_files_2d = input_set.get("input_files")
            if not isinstance(input_files_2d, (list, tuple)) or not input_files_2d:
                raise ValueError("input_files requires at least one file group")
            if (
                not isinstance(input_file_labels, (list, tuple))
                or len(input_file_labels) != len(input_files_2d)
            ):
                raise ValueError("Each input dimension needs one label per file")
            for files, labels in zip(input_files_2d, input_file_labels):
                if not isinstance(files, (list, tuple)) or not files:
                    raise ValueError("input_files groups must be nonempty lists or tuples")
                if not isinstance(labels, (list, tuple)) or len(labels) != len(files):
                    raise ValueError("Each input dimension needs one label per file")
                for label in labels:
                    if (
                        not isinstance(label, str)
                        or (label != "" and not label.strip())
                        or any(c in label for c in ("/", "\\", "\0", "\r", "\n"))
                    ):
                        raise ValueError(
                            "input_file_labels must be text filename components"
                        )

            output_files = {"ext": [], "no_ext": []}
            output_dir = input_set.get("output_dir", None)
            if output_dir is None:
                output_dir = cfg["Analysis"]["analysis_root_folder"]
            else:
                output_dir = os.path.join(
                    cfg["Analysis"]["analysis_root_folder"], output_dir
                )
                os.makedirs(output_dir, exist_ok=True)

            file_extension = input_set.get("file_extension", "dat")

            for labels in itertools.product(*input_file_labels):
                name = input_set["output_basename"] + "".join(
                    "_" + label for label in labels if label != ""
                )
                path = os.path.join(output_dir, name + "." + file_extension)
                destination = Path(path).resolve()
                if destination in destinations:
                    raise ValueError(f"Duplicate case output: {path}")
                destinations.add(destination)
                output_files["ext"].append(path)
                output_files["no_ext"].append(os.path.join(output_dir, name))
            jobs.append((input_set, output_files))

        for input_set_idx, (input_set, output_files) in enumerate(jobs):
            groups = itertools.product(*input_set["input_files"])
            for files, path in zip(groups, output_files["ext"]):
                cfg = self.concatenate_one_set(cfg, files, path)

            batch_filename = self.prepare_custom_batch(
                cfg, input_set, input_set_idx, output_files
            )

        return cfg, batch_filename

    def prepare_custom_batch(self, cfg, input_set, idx, output_files):
        batch_cfg = input_set.get("batch", None)
        batch_filename = os.path.join(
            cfg["Analysis"]["analysis_root_folder"],
            cfg["Analysis"]["file_name"] + "_" + str(idx) + ".bat",
        )
        if batch_cfg is not None and batch_cfg["flag"]:
            with open(batch_filename, "w") as the_file:
                if batch_cfg["extension"]:
                    for output_file_name in output_files["ext"]:
                        the_file.write(
                            batch_cfg["content"] + " " + output_file_name + "\n"
                        )
                else:
                    for output_file_name in output_files["no_ext"]:
                        the_file.write(
                            batch_cfg["content"] + " " + output_file_name + "\n"
                        )

        return batch_filename
