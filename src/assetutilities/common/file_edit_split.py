import os
from numbers import Integral
from pathlib import Path

from assetutilities.calculations._checks import require_finite, require_positive
from assetutilities.common._validation import _blank
from assetutilities.common.data import ReadData, SaveData

rd = ReadData()
save_data = SaveData()


class FileSplit:
    def __init__(self) -> None:
        pass

    def router(self, cfg):
        self.process_all_files(cfg)

    def process_all_files(self, cfg):
        """Split existing files into distinct outputs with nonblank text suffixes.

        Input files and output directory must be nonblank text paths or
        PathLike objects. Suffixes cannot end in a space or period. Each
        range uses inclusive positive whole lines.
        """
        file_extensions = cfg.file_management["files"]["files_in_current_directory"][
            "file_extensions"
        ]
        inputs = [
            path
            for ext in file_extensions
            for path in cfg["file_management"]["input_files"][ext]
        ]
        if not inputs:
            return
        directory = cfg["Analysis"]["file_management_output_directory"]
        for field, paths in (
            ("input_files", inputs),
            ("file_management_output_directory", [directory]),
        ):
            for path in paths:
                text = os.fspath(path) if isinstance(path, os.PathLike) else path
                if _blank(text) or "\0" in text:
                    raise ValueError(f"{field} requires nonblank paths")

        # Writes truncate existing files through any name, including hard links.
        sources = set()
        for path in inputs:
            info = Path(path).stat()
            sources.add((info.st_dev, info.st_ino))
        destinations = set()
        for path in inputs:
            for setting in cfg["split_settings"]:
                suffix = setting.get("file_suffix")
                if _blank(suffix) or suffix.endswith((" ", ".")) or any(
                    c in suffix for c in ("/", "\\", "\0", "\r", "\n")
                ):
                    raise ValueError("file_suffix must be a nonblank filename component")
                output = self._output_path(path, suffix, cfg).resolve()
                info = output.stat() if output.exists() else None
                key = (info.st_dev, info.st_ino) if info else output
                if key in sources:
                    raise ValueError(f"Split output would overwrite an input: {output}")
                if key in destinations:
                    raise ValueError(f"Duplicate split output: {output}")
                destinations.add(key)
        for path in inputs:
            self.process_split_settings(path, cfg)

    def process_split_settings(self, input_file, cfg):
        """Write only nonempty ranges from a file path with validated split settings."""
        for split_setting_item in cfg["split_settings"]:
            data = self.get_data_for_split_item(input_file, cfg, split_setting_item)
            if not data:
                raise ValueError("Cannot write an empty split")
            self.save_data(data, input_file, split_setting_item["file_suffix"], cfg)

    def get_data_for_split_item(self, input_file, cfg, split_setting_item):
        """Read inclusive one-based bounds from a text path or PathLike file.

        Each bound is a line number or keyword setting. A keyword end before
        the first record selects no lines, as in the shared ASCII reader.
        """
        bounds = {}
        for side in ("start", "end"):
            try:
                bounds[side] = self.get_line_number_by_settings(
                    split_setting_item[side], input_file
                )
            except ValueError as exc:
                raise ValueError(f"Invalid split {side}: {exc}") from exc
        start, end = bounds["start"], bounds["end"]
        require_positive("start line_number", start)
        data = self.get_data({"io": input_file, "start_line": start, "end_line": end})
        if end >= 1 and (start > end or len(data) != end - start + 1):
            raise ValueError(f"Invalid split range {start} to {end}")
        return data

    @staticmethod
    def _output_path(input_file, file_suffix, cfg):
        directory = Path(cfg["Analysis"]["file_management_output_directory"])
        return directory / (Path(input_file).stem + "_" + file_suffix)

    def save_data(self, data, input_file, file_suffix, cfg):
        file_name = self._output_path(input_file, file_suffix, cfg)
        save_data.save_ascii_file_from_array(data, str(file_name))

    def get_line_number_by_settings(self, line_number_cfg, input_file):
        """Resolve a positive whole line number or the first keyword match.

        The input must be a text path or PathLike. A missing or null line_number
        requires nonblank keywords. Finite real scale and shift must give a
        whole result, which may precede the file for a transformed end.
        """
        text = os.fspath(input_file) if isinstance(input_file, os.PathLike) else input_file
        if _blank(text) or "\0" in text:
            raise ValueError("input_file requires a nonblank path")
        line_number = line_number_cfg.get("line_number")
        if line_number is None:
            keywords = line_number_cfg.get("key_words")
            if not isinstance(keywords, (list, tuple)) or not keywords or any(
                not isinstance(word, str) or not word.strip() for word in keywords
            ):
                raise ValueError("line_number or nonblank key_words required")
            settings = {"key_words": keywords}
            if "transform" in line_number_cfg:
                transform = line_number_cfg["transform"]
                if not isinstance(transform, dict):
                    raise ValueError("transform requires scale and shift")
                settings["transform"] = {}
                for key in ("scale", "shift"):
                    value = transform.get(key)
                    number = require_finite(key, value)
                    # Keep integer arithmetic exact and avoid NumPy overflow.
                    settings["transform"][key] = (
                        int(value) if isinstance(value, Integral) else number
                    )
            matches = rd.from_ascii_file_get_line_number_containing_keywords(
                {"io": input_file, "line": settings}
            )
            if not matches:
                raise ValueError("No matching line for split keyword")
            line_number = matches[0]
            require_finite("line_number", line_number)
        else:
            require_positive("line_number", line_number)
        if line_number != int(line_number):
            raise ValueError("line_number must be a whole number")
        return int(line_number)

    def get_data(self, cfg_data_format):
        data = rd.from_ascii_file_get_lines_as_string_arrays(cfg_data_format)
        return data
