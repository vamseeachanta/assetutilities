from __future__ import annotations

import importlib.util
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any, Optional, Union

from webcolors import rgb_to_hex
from loguru import logger

from assetutilities.common.data import SaveData

save_data = SaveData()


def get_module_path(module: Optional[str] = None) -> str:
    """Return the directory of a package, or the source file of a plain module."""
    # The deprecated `imp` module was removed in Python 3.12; use importlib
    # (review 2026-05-23). `imp.find_module` returned the package directory for
    # packages and the source file for plain modules; reproduce that here.
    if module is None:
        module_path = __name__
        module = module_path.split(".")[0]
    spec = importlib.util.find_spec(module)
    if spec is None:
        raise ImportError(f"Module '{module}' not found")
    if spec.submodule_search_locations:
        # Package: return its directory (matches imp.find_module behaviour).
        return list(spec.submodule_search_locations)[0]
    if spec.origin:
        # Plain module: return the source file path.
        return spec.origin
    raise ImportError(f"Could not resolve path for module '{module}'")


def _find_path(
    path: Any,
    analysis_root_folder: Optional[str],
    exists: Callable[[Any], bool],
    kind: str,
) -> tuple[bool, Any]:
    """Look up a path that may be relative to the analysis root.

    A relative path is tried in ``analysis_root_folder`` first, so that paths in
    a configuration win over the current directory. Returns whether it was found,
    and the path: resolved when found, as given when not.
    """
    if not isinstance(path, (str, bytes, os.PathLike)):
        return False, path

    in_root = None
    if analysis_root_folder is not None and not os.path.isabs(path):
        in_root = os.path.join(analysis_root_folder, path)
        if exists(in_root):
            return True, in_root

    if exists(path):
        return True, os.path.abspath(path)

    if in_root is None:
        logger.error(f"{kind} not found: {path}")
    else:
        in_cwd = os.path.join(os.getcwd(), path)
        logger.error(
            f"{kind} not found: {path} "
            f"(checked analysis_root: {in_root} and cwd: {in_cwd})"
        )
    return False, path


def is_dir_valid_func(
    dir: Any, analysis_root_folder: Optional[str] = None
) -> tuple[bool, Any]:
    """Return ``(found, directory)``; see :func:`_find_path` for the order."""
    return _find_path(dir, analysis_root_folder, os.path.isdir, "Directory")


def is_file_valid_func(
    file_name: Any, analysis_root_folder: Optional[str] = None
) -> tuple[bool, Any]:
    """Return ``(found, file)``; see :func:`_find_path` for the order."""
    return _find_path(file_name, analysis_root_folder, os.path.isfile, "File")


def _library_directory(library_name: str) -> Path:
    lib_spec = importlib.util.find_spec(library_name)
    if lib_spec is None or lib_spec.origin is None:
        raise ImportError(f"Library '{library_name}' not found")
    return Path(lib_spec.origin).parent


def get_repository_filename(cfg: dict[str, Any]) -> tuple[bool, str]:
    file_is_valid = True
    filename_with_repo_path = cfg["filename"]
    library_name = cfg["library_name"]
    repository_path = cfg.get("repository_path")

    lib_path = _library_directory(library_name)

    if repository_path is not None:
        repo_path = repository_path
    else:
        repo_path = os.path.join(lib_path, "..", "..")
    if not os.path.isdir(repo_path):
        raise FileNotFoundError("Directory Not Found")
    filename_with_repo_path = os.path.join(repo_path, cfg["filename"])
    if not os.path.isfile(filename_with_repo_path):
        raise FileNotFoundError(f"File not found: {filename_with_repo_path}")

    return file_is_valid, filename_with_repo_path


def get_repository_filepath(cfg: dict[str, Any]) -> tuple[bool, str]:
    """Locate the directory ``filepath`` inside a repository.

    The repository is ``repository_path`` when given, otherwise the checkout that
    holds ``library_name``. This matches :func:`get_repository_filename`.
    """
    dir_is_valid = True
    repo_filepath = cfg["filepath"]
    library_name = cfg["library_name"]
    repository_path = cfg.get("repository_path")

    lib_path = _library_directory(library_name)

    if repository_path is None:
        repository_path = os.path.join(lib_path, "..", "..")
    repo_full_filepath = os.path.join(repository_path, repo_filepath)
    if not os.path.isdir(repo_full_filepath):
        raise FileNotFoundError("Directory Not Found")

    return dir_is_valid, repo_full_filepath


def add_cwd_to_filename(file_name: str, cwd: Optional[str] = None) -> str:
    """Join a relative file name to ``cwd`` (default: the current directory)."""
    if cwd is None:
        cwd = os.getcwd()
    if not file_name.startswith(os.path.sep):
        file_name = os.path.join(cwd, file_name)

    return file_name


def get_common_name_from_2_filenames(filename1: str, filename2: str) -> str:
    """Return the first stem plus the part of the second stem that differs."""
    stem1 = Path(filename1).stem
    stem2 = Path(filename2).stem
    commonprefix = os.path.commonprefix([stem1, stem2])
    uniquebasename = stem1 + "_" + stem2[len(commonprefix) :]

    return uniquebasename


def get_colors(
    set: str = "single", n: int = 15
) -> Union[list[str], dict[str, list[str]]]:
    """Return ``n``-dependent hex colours: one list, or three shades per colour.

    https://help.tableau.com/current/pro/desktop/en-us/formatting_create_custom_colors.htm
    """

    if set == "single":
        if n <= 10:
            colors = [
                "#17becf",
                "#bcbd22",
                "#7f7f7f",
                "#e377c2",
                "#8c564b",
                "#9467bd",
                "#d62728",
                "#2ca02c",
                "#ff7f0e",
                "#1f77b4",
            ]
        else:
            rgb_colors = [
                (31, 119, 180),
                (174, 199, 232),
                (255, 127, 14),
                (255, 187, 120),
                (44, 160, 44),
                (152, 223, 138),
                (214, 39, 40),
                (255, 152, 150),
                (148, 103, 189),
                (197, 176, 213),
                (140, 86, 75),
                (196, 156, 148),
                (227, 119, 194),
                (247, 182, 210),
                (127, 127, 127),
                (199, 199, 199),
                (188, 189, 34),
                (219, 219, 141),
                (23, 190, 207),
                (158, 218, 229),
            ]
            colors = [rgb_to_hex(color) for color in rgb_colors]
    elif set == "multi":
        if n <= 8:
            color_1 = ["#0F6BE9", "#043F8F", "#001E45"]
            color_2 = ["#D1350A", "#B23000", "#2F1202"]
            color_3 = ["#A06900", "#5D4101", "#2C1B07"]
            color_4 = ["#05B25D", "#044B32", "#012B1A"]
            color_5 = ["#A37BFA", "#492D99", "#190A52"]
            color_6 = ["#017C9D", "#D1485B", "#062530"]
            color_7 = ["#D2186D", "#880C3E", "#3A0116"]
            color_8 = ["#DC1830", "#830A12", "#340301"]

            set1 = [
                color_1[0],
                color_2[0],
                color_3[0],
                color_4[0],
                color_5[0],
                color_6[0],
                color_7[0],
                color_8[0],
            ]
            set2 = [
                color_1[1],
                color_2[1],
                color_3[1],
                color_4[1],
                color_5[1],
                color_6[1],
                color_7[1],
                color_8[1],
            ]
            set3 = [
                color_1[2],
                color_2[2],
                color_3[2],
                color_4[2],
                color_5[2],
                color_6[2],
                color_7[2],
                color_8[2],
            ]
            return {"set1": set1, "set2": set2, "set3": set3}
        else:
            raise ValueError("Number of colors must be less than 9")
    else:
        raise ValueError(f"Unknown color set {set!r}; use 'single' or 'multi'")

    return colors


def save_application_cfg(cfg_base: Any) -> None:
    """Write the configuration as YAML into its result folder."""
    output_dir = cfg_base.Analysis["result_folder"]

    filename = cfg_base.Analysis["file_name"]
    filename_path = os.path.join(output_dir, filename)

    save_data.saveDataYaml(cfg_base, filename_path, default_flow_style=False)
