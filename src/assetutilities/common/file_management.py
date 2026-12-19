from __future__ import annotations

# cfg uses AttributeDict attribute access; typed Any by design
import os
import pathlib
import re
from typing import Any

from assetutilities.common.utilities import is_dir_valid_func


class FileManagement:
    def __init__(self) -> None:
        pass

    def router(self, cfg: Any) -> Any:
        if "file_management" in cfg and cfg.file_management["flag"]:
            process_flag = True
        else:
            process_flag = False

        if process_flag:
            cfg = self.get_files_in_directory(cfg)

        return cfg

    def get_files_in_directory(self, cfg: Any) -> Any:
        file_management_input_directory = self.get_file_management_input_directory(cfg)
        file_management_output_directory = self.get_file_management_output_directory(
            cfg
        )

        cfg["Analysis"].update(
            {"file_management_input_directory": file_management_input_directory}
        )
        cfg["Analysis"].update(
            {"file_management_output_directory": file_management_output_directory}
        )

        filename_cfg = cfg.file_management["filename"].copy()

        file_extensions = cfg.file_management["filename"].get("extension", [])
        input_files = {}

        for file_ext in file_extensions:
            filename_pattern = filename_cfg.get("pattern", None)
            if filename_pattern is None:
                glob_search = f"*.{file_ext}"
            else:
                glob_search = f"*{filename_pattern}*.{file_ext}"

            raw_input_files_for_ext = list(
                file_management_input_directory.glob(glob_search)
            )

            filtered_files = raw_input_files_for_ext.copy()
            if "filters" in filename_cfg:
                cfg_filter = filename_cfg["filters"]
                filtered_files = self.get_filtered_files(
                    raw_input_files_for_ext, cfg_filter
                )

            input_files.update({file_ext: filtered_files})

        cfg.file_management.update({"input_files": input_files})

        return cfg

    def get_filtered_files(self, files: list[Any], cfg_filter: dict[str, Any]) -> list[Any]:
        # TODO Test for multiple filter values
        # Only singleton array for cfg_filter['contains'] and cfg_filter['not_contains'] tested

        # Helper to check if a filter key is None or empty.
        def apply_filter(filter_key: str) -> bool:
            filter_value = cfg_filter.get(filter_key)
            return (
                filter_value is not None
                and filter_value != "NULL"
                and (not isinstance(filter_value, list) or len(filter_value) > 0)
            )

        # Build the result by KEEPING files that pass, rather than removing by
        # value from a copy. The previous `filtered_files.remove(file)` removed
        # the first element equal to `file`, so duplicate entries (possible from
        # glob) dropped the wrong item (review 2026-05-23).
        def as_list(filter_key: str) -> list[str]:
            # ``contains: abc`` in YAML is a string; iterating it would test each
            # character separately and match any anagram.
            filter_value = cfg_filter[filter_key]
            return [filter_value] if isinstance(filter_value, str) else filter_value

        filtered_files = []
        for file in files:
            file_path = pathlib.Path(file)
            file_stem = file_path.stem
            conditions = []

            # 1. CONTAINS (must include ALL specified substrings)
            if apply_filter("contains"):
                conditions.append(
                    all(item in file_stem for item in as_list("contains"))
                )

            # 2. NOT_CONTAINS (must exclude ALL specified substrings)
            if apply_filter("not_contains"):
                conditions.append(
                    all(item not in file_stem for item in as_list("not_contains"))
                )

            # 3. FILE SIZE (min/max KB check). Only a size filter reads the disk.
            if apply_filter("min_size_kb") or apply_filter("max_size_kb"):
                file_size_kb = file_path.stat().st_size / 1024
                if apply_filter("min_size_kb"):
                    conditions.append(file_size_kb >= cfg_filter["min_size_kb"])
                if apply_filter("max_size_kb"):
                    conditions.append(file_size_kb <= cfg_filter["max_size_kb"])

            # 4. REGEX (pattern matching)
            if apply_filter("regex"):
                try:
                    conditions.append(bool(re.search(cfg_filter["regex"], file_stem)))
                except re.error:  # Invalid regex → treat as no match
                    conditions.append(False)

            # Apply AND logic: keep the file unless an applicable filter fails.
            # A file with no applicable filters is kept (matches prior behaviour
            # where removal only happened when `conditions` was non-empty).
            if not conditions or all(conditions):
                filtered_files.append(file)

        return filtered_files

    def get_basenames(self, files: list[Any]) -> list[str]:
        basenames = []
        for file in files:
            basenames.append(os.path.basename(file))
        return basenames

    def get_filename_without_extension(self, filename: str) -> dict[str, str]:
        basename = os.path.splitext(os.path.basename(filename))[0]
        filename_path = pathlib.Path(filename).parent
        filename_with_path = os.path.join(filename_path, basename)

        filename_without_extension = {
            "without_path": basename,
            "with_path": filename_with_path,
        }

        return filename_without_extension

    def get_file_management_input_directory(self, cfg: Any) -> pathlib.Path:
        file_management_input_directory = cfg.file_management["input_directory"]
        if file_management_input_directory is None:
            file_management_input_directory = cfg.Analysis["analysis_root_folder"]

        analysis_root_folder = cfg["Analysis"]["analysis_root_folder"]
        dir_is_valid, file_management_input_directory = is_dir_valid_func(
            file_management_input_directory, analysis_root_folder
        )

        if not dir_is_valid:
            raise ValueError(
                f"Directory {file_management_input_directory} is not valid"
            )
        else:
            file_management_input_directory = pathlib.Path(
                file_management_input_directory
            )

        return file_management_input_directory

    def get_file_management_output_directory(self, cfg: Any) -> pathlib.Path:
        output_directory = cfg.file_management.get("output_directory", None)

        # Use analysis root folder if output directory is not provided
        file_management_output_directory = output_directory
        dir_is_valid = False
        if file_management_output_directory is None:
            file_management_output_directory = cfg["Analysis"]["result_folder"]
            dir_is_valid = True

        # Check if user-provided-directory is valid
        if not dir_is_valid:
            analysis_root_folder = cfg["Analysis"]["analysis_root_folder"]
            dir_is_valid, file_management_output_directory = is_dir_valid_func(
                file_management_output_directory, analysis_root_folder
            )

        # Create user-provided-directory if not exists
        if not dir_is_valid:
            # Relative directories belong to the analysis root (where
            # configure_result_folder also puts them), not to the caller's cwd.
            # Joining keeps an absolute directory unchanged.
            analysis_root_folder = cfg["Analysis"]["analysis_root_folder"]
            file_management_output_directory = (
                pathlib.Path(analysis_root_folder) / file_management_output_directory
            )
            file_management_output_directory.mkdir(parents=True, exist_ok=True)

            dir_is_valid, file_management_output_directory = is_dir_valid_func(
                file_management_output_directory, analysis_root_folder
            )

        if not dir_is_valid:
            raise ValueError(
                f"Directory {file_management_output_directory} is not valid"
            )
        else:
            file_management_output_directory = pathlib.Path(
                file_management_output_directory
            )

        return file_management_output_directory
