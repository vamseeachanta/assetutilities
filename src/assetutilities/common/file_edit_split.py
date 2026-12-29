from numbers import Integral
from pathlib import Path

from assetutilities.calculations._checks import require_finite, require_positive
from assetutilities.common.data import ReadData, SaveData

rd = ReadData()
save_data = SaveData()


class FileSplit:
    def __init__(self) -> None:
        pass

    def router(self, cfg):
        self.process_all_files(cfg)

    def process_all_files(self, cfg):
        """Split existing files using nonblank filename suffixes and unique outputs."""
        file_extensions = cfg.file_management["files"]["files_in_current_directory"][
            "file_extensions"
        ]
        inputs = [
            path
            for ext in file_extensions
            for path in cfg["file_management"]["input_files"][ext]
        ]
        sources = {Path(path).resolve() for path in inputs}
        # Hard links have distinct paths but share the file being truncated.
        identities = set()
        for source in sources:
            info = source.stat()
            identities.add((info.st_dev, info.st_ino))
        destinations = set()
        for path in inputs:
            for setting in cfg["split_settings"]:
                suffix = setting.get("file_suffix")
                if not isinstance(suffix, str) or not suffix.strip() or any(
                    c in suffix for c in ("/", "\\", "\0", "\r", "\n")
                ):
                    raise ValueError("file_suffix must be a nonblank filename component")
                output = self._output_path(path, suffix, cfg).resolve()
                info = output.stat() if output.exists() else None
                if output in sources or (info and (info.st_dev, info.st_ino) in identities):
                    raise ValueError(f"Split output would overwrite an input: {output}")
                if output in destinations:
                    raise ValueError(f"Duplicate split output: {output}")
                destinations.add(output)
        for path in inputs:
            self.process_split_settings(path, cfg)

    def process_split_settings(self, input_file, cfg):
        split_settings = cfg["split_settings"]

        for split_setting_item in split_settings:
            data = self.get_data_for_split_item(input_file, cfg, split_setting_item)
            self.save_data(data, input_file, split_setting_item["file_suffix"], cfg)

    def get_data_for_split_item(self, input_file, cfg, split_setting_item):
        """Read an inclusive range of one-based lines within the input file."""
        start_line = self.get_line_number_by_settings(
            split_setting_item["start"], input_file
        )
        end_line = self.get_line_number_by_settings(split_setting_item["end"], input_file)
        data = self.get_data({"io": input_file})
        if not 1 <= start_line <= end_line <= len(data):
            raise ValueError(
                f"Invalid split range {start_line} to {end_line} for {len(data)} lines"
            )
        return data[start_line - 1 : end_line]

    @staticmethod
    def _output_path(input_file, file_suffix, cfg):
        directory = Path(cfg["Analysis"]["file_management_output_directory"])
        return directory / (Path(input_file).stem + "_" + file_suffix)

    def save_data(self, data, input_file, file_suffix, cfg):
        file_name = self._output_path(input_file, file_suffix, cfg)
        save_data.save_ascii_file_from_array(data, str(file_name))

    def get_line_number_by_settings(self, line_number_cfg, input_file):
        """Resolve a positive whole line number or the first keyword match.

        A missing or null line_number requires nonblank keywords. Scale and
        shift must be finite real numbers and yield a whole line number.
        """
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

        require_positive("line_number", line_number)
        if line_number != int(line_number):
            raise ValueError("line_number must be a whole number")
        return int(line_number)

    def get_data(self, cfg_data_format):
        data = rd.from_ascii_file_get_lines_as_string_arrays(cfg_data_format)
        return data
