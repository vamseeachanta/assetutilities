from __future__ import annotations

from collections import Counter
from typing import Any
import os
import re
from os.path import basename
from pathlib import Path
from zipfile import ZipFile
from concurrent.futures import ProcessPoolExecutor, as_completed
from multiprocessing import cpu_count
import traceback

from loguru import logger

# Reader imports
from assetutilities.common._atomic import atomic_open
from assetutilities.common.utilities import is_dir_valid_func
from assetutilities.modules.zip_utilities.zip_files_to_dataframe import ZipFilestoDf

zip_files_to_df = ZipFilestoDf()

# ProcessPoolExecutor rejects more than 61 workers on Windows (Python docs,
# concurrent.futures).
MAX_PROCESS_WORKERS = 61


def _stem_pattern(stem: str) -> re.Pattern[str]:
    """Match ``stem`` in a file name without cutting a number in two.

    Text around the stem is allowed, so ``run_1`` matches ``run_1_part2.csv``.
    A digit next to a digit is not, so ``run_1`` does not match ``run_10.csv``.
    """
    before = r"(?<!\d)" if stem[:1].isdigit() else ""
    after = r"(?!\d)" if stem[-1:].isdigit() else ""
    return re.compile(before + re.escape(stem) + after)


def _group_files_by_stem(
    stems: list[str], directory: str, extensions: list[str]
) -> dict[str, list[str]]:
    """Assign each file once. Stable sorting breaks ties in marker order."""
    groups: dict[str, list[str]] = {stem: [] for stem in stems}
    patterns = [
        (stem, _stem_pattern(stem)) for stem in sorted(groups, key=len, reverse=True)
    ]
    # Strip the complete extension before comparing stems (e.g. .csv.gz).
    suffixes = sorted(
        ("." + ext.lstrip(".") for ext in extensions), key=len, reverse=True
    )
    with os.scandir(directory) as entries:
        for entry in entries:
            suffix = next((s for s in suffixes if entry.name.endswith(s)), None)
            if suffix is None or not entry.is_file():
                continue
            file_stem = entry.name.removesuffix(suffix)
            for stem, pattern in patterns:
                if pattern.search(file_stem):
                    groups[stem].append(entry.path)
                    break
    return groups


class ZipUtilities:
    def __init__(self) -> None:
        pass

    def router(self, cfg: dict[str, Any]) -> Any:
        if (
            cfg["analysis_settings"]["flag"]
            and cfg["analysis_settings"]["by"] == "stem"
        ):
            self.zip_files_by_stem(cfg)
        elif (
            "zip_utilities" in cfg
            and cfg["zip_utilities"]["technique"] == "zip_files_to_df"
        ):
            zip_files_to_df.router(cfg)

        return cfg

    def zip_files_by_stem(self, cfg: dict[str, Any]) -> None:
        """Group files across all configured marker extensions."""
        self._zip_by_extensions(cfg, cfg["file_management"]["filename"]["extension"])

    def zip_files_by_file_extension(self, cfg: dict[str, Any], file_extension: str) -> None:
        self._zip_by_extensions(cfg, [file_extension])

    def _zip_by_extensions(self, cfg: dict[str, Any], extensions: list[str]) -> None:
        markers = cfg["file_management"]["input_files"]
        stems = [file.stem for ext in extensions for file in markers[ext]]
        cfg[cfg["basename"]] = []
        if not stems:
            return

        found, directory = is_dir_valid_func(
            cfg["analysis"]["input_directory"], cfg["Analysis"]["analysis_root_folder"]
        )
        if not found:
            return
        # Accepted: a non-empty list or tuple of text extensions such as "csv"
        # or ".csv.gz". An empty list, a blank or dot-only entry, or one with
        # spaces or path separators selects nothing, and writing would replace
        # an existing archive with an empty one.
        inputs = cfg["analysis"]["filename"]["extension"]
        if (
            not isinstance(inputs, (list, tuple))
            or not inputs
            or not all(
                isinstance(ext, str)
                and ext.lstrip(".")
                and not re.search(r"[\s/\\]", ext)
                for ext in inputs
            )
        ):
            logger.error("Expected a non-empty list of input file extensions")
            return
        try:
            groups = _group_files_by_stem(stems, directory, inputs)
        except OSError as exc:
            logger.error(f"Cannot list files in {directory}: {exc}")
            return

        # All archives share the same folder and suffix. Keep file ownership
        # intact even when a conflicting group cannot be written.
        counts = Counter(os.path.normcase(stem) for stem in groups)
        for stem in list(groups):
            if counts[os.path.normcase(stem)] > 1:
                logger.error(f"Conflicting ZIP output: {stem}.zip")
                del groups[stem]
        if not groups:
            return

        # Check if parallel processing should be used
        parallel = cfg.get("parallel_processing", {})
        use_parallel = len(groups) > 1 and parallel.get("enabled", True)
        max_workers = parallel.get("max_workers", "auto")
        
        if max_workers == "auto":
            max_workers = min(cpu_count(), MAX_PROCESS_WORKERS, len(groups))
        elif isinstance(max_workers, int) and max_workers > 0:
            # Allow configured worker count but cap at reasonable maximum
            max_workers = min(max_workers, MAX_PROCESS_WORKERS, len(groups))
        else:
            # Fallback to auto-detection for invalid values
            max_workers = min(cpu_count(), MAX_PROCESS_WORKERS, len(groups))
            logger.warning(f"Invalid max_workers value, auto-detecting: {max_workers}")
        
        if use_parallel:
            logger.info(f"Processing {len(groups)} stems in parallel with {max_workers} workers")
            results = self._process_stems_parallel(cfg, groups, max_workers)
        else:
            logger.info(f"Processing {len(groups)} stems sequentially")
            results = self._process_stems_sequential(cfg, groups)
        
        # Aggregate results
        cfg[cfg["basename"]] = results

    def _process_stems_parallel(
        self,
        cfg: dict[str, Any],
        groups: dict[str, list[str]],
        max_workers: int,
    ) -> list[dict[str, Any]]:
        """Process stems in parallel using ProcessPoolExecutor"""
        results = []
        failed_stems = []
        
        with ProcessPoolExecutor(max_workers=max_workers) as executor:
            # Submit all stems for processing
            future_to_stem = {
                executor.submit(self._process_single_stem, cfg, stem, files): stem
                for stem, files in groups.items()
            }
            
            # Collect results as they complete
            for future in as_completed(future_to_stem):
                stem = future_to_stem[future]
                try:
                    result = future.result()
                    if result.get("error"):
                        failed_stems.append({"stem": stem, "error": result["error"]})
                        logger.error(f"Failed to process stem {stem}: {result['error']}")
                    else:
                        results.append(result)
                        logger.info(f"Successfully processed stem: {stem}")
                except Exception as exc:
                    error_msg = f"Exception during processing: {str(exc)}\n{traceback.format_exc()}"
                    failed_stems.append({"stem": stem, "error": error_msg})
                    logger.error(f"Stem {stem} generated an exception: {exc}")
        
        if failed_stems:
            logger.warning(f"Failed to process {len(failed_stems)} stems out of {len(groups)}")
        
        return results

    def _process_stems_sequential(
        self,
        cfg: dict[str, Any],
        groups: dict[str, list[str]],
    ) -> list[dict[str, Any]]:
        """Process stems sequentially (fallback method)"""
        results = []
        
        for stem, files in groups.items():
            try:
                result = self._process_single_stem(cfg, stem, files)
                if result.get("error"):
                    logger.error(f"Failed to process stem {stem}: {result['error']}")
                else:
                    results.append(result)
                    logger.info(f"Successfully processed stem: {stem}")
            except Exception as exc:
                f"Exception during processing: {str(exc)}\n{traceback.format_exc()}"
                logger.error(f"Stem {stem} generated an exception: {exc}")
        
        return results

    @staticmethod
    def _process_single_stem(
        cfg: dict[str, Any],
        stem: str,
        files: list[str],
    ) -> dict[str, Any]:
        """Write only the files assigned to this stem before workers started."""
        try:
            zip_file_path = ZipUtilities().zip_files(cfg, files, stem)
            return {
                "stem": stem,
                "zip_file_path": zip_file_path,
                "files": files,
                "error": None
            }
        except Exception as exc:
            return {
                "stem": stem,
                "zip_file_path": None,
                "files": [],
                "error": f"Exception: {str(exc)}\n{traceback.format_exc()}"
            }

    def zip_files(self, cfg: dict[str, Any], files: list[str], zip_stem_name: str) -> str:
        zip_name = f"{zip_stem_name}.zip"
        result_folder = cfg["Analysis"]["result_folder"]
        zip_file_path = os.path.join(result_folder, zip_name)
        target = Path(zip_file_path).resolve()
        members = {}
        for file in files:
            if Path(file).resolve() == target:
                raise ValueError("ZIP destination cannot be an input file")
            name = basename(file)
            if name.casefold() in members:
                raise ValueError(f"Duplicate archive name: {name}")
            members[name.casefold()] = file

        with atomic_open(target, "wb") as stream:
            with ZipFile(stream, "w") as archive:
                for file in members.values():
                    archive.write(file, basename(file))

        logger.info(f"Zip file: {zip_name} ... SUCCESS")

        return zip_file_path

    def unzip_files(self, zip_name: str, destination: str) -> None:
        with ZipFile(zip_name, "r") as zip:
            zip.extractall(destination)
