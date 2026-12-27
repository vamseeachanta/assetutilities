import os
from pathlib import Path

from assetutilities.common.data import ReadData, SaveData

rd = ReadData()
save_data = SaveData()


class FileSplit:
    def __init__(self) -> None:
        pass

    def router(self, cfg):
        self.process_all_files(cfg)

    def process_all_files(self, cfg):
        file_extensions = cfg.file_management["files"]["files_in_current_directory"][
            "file_extensions"
        ]
        inputs = [
            path
            for ext in file_extensions
            for path in cfg["file_management"]["input_files"][ext]
        ]
        destinations = set()
        for path in inputs:
            for setting in cfg["split_settings"]:
                output = self._output_path(path, setting["file_suffix"], cfg).resolve()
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
        line_number_cfg = split_setting_item["start"]
        start_line = self.get_line_number_by_settings(line_number_cfg, input_file)
        line_number_cfg = split_setting_item["end"]
        end_line = self.get_line_number_by_settings(line_number_cfg, input_file)

        data = self.get_data({"io": input_file})
        if (
            type(start_line) is not int
            or type(end_line) is not int
            or not 1 <= start_line <= end_line <= len(data)
        ):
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
        line_number = line_number_cfg.get("line_number", None)
        if line_number is None:
            cfg_file = {"io": input_file, "basename": os.path.basename(input_file)}
            cfg_keyword_lines = {"io": cfg_file["io"], "line": line_number_cfg}

            matches = rd.from_ascii_file_get_line_number_containing_keywords(
                cfg_keyword_lines
            )
            if not matches:
                raise ValueError("No matching line for split keyword")
            line_number = matches[0]

        return line_number

    def get_data(self, cfg_data_format):
        data = rd.from_ascii_file_get_lines_as_string_arrays(cfg_data_format)
        return data
