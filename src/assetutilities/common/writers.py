# ABOUTME: Data persistence utilities for JSON, YAML, CSV, Excel, and ASCII formats.
# ABOUTME: Extracted from common/data.py SaveData class.
from __future__ import annotations

import os
import re
import shutil
from collections.abc import Iterable, Mapping
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Optional

import numpy as np
import pandas as pd
import yaml
from loguru import logger


class _NoAliasDumper(yaml.SafeDumper):
    """Writes repeated objects in full instead of as YAML anchors/aliases."""

    def ignore_aliases(self, data: Any) -> bool:
        return True


class SaveData:
    def saveDataJson(self, data: Any, fileName: str) -> None:
        import json

        payload = json.dumps(data)
        with open(fileName + ".json", "w") as f:
            f.write(payload)

    def saveDataYaml(
        self,
        data: Any,
        fileName: str,
        default_flow_style: Any = False,
        sort_keys: bool = False,
    ) -> None:
        if default_flow_style is None:
            with open(fileName + ".yml", "w") as f:
                yaml.dump(data, f)

        elif default_flow_style == "NonAlias":
            with open(fileName + ".yml", "w") as f:
                yaml.dump(data, f, Dumper=_NoAliasDumper)
        elif default_flow_style == "OrderedDumper":
            from assetutilities.common.saveData import OrderedDumper

            with open(fileName + ".yml", "w") as f:
                yaml.dump(data, f, Dumper=OrderedDumper, sort_keys=sort_keys)
        elif default_flow_style in ("ruamel", "round_trip_dump"):
            # Shared comment/format preserving writer, as in saveData.saveDataYaml.
            from assetutilities.modules.yml_utilities.ruamel_yaml import save_yml

            save_yml(data, fileName + ".yml")
        else:
            file_path = fileName + ".yml"
            with open(file_path, "w") as f:
                yaml.dump(
                    data, f, default_flow_style=default_flow_style, sort_keys=sort_keys
                )

    def saveDataFrame(self, df: pd.DataFrame, fileName: str) -> None:
        df.to_csv(fileName + ".csv")

    def save_ascii_file_from_array(
        self, array: list[Any], file_name: str, extension: str = ""
    ) -> None:
        with open(file_name + extension, "w") as f:
            for item in array:
                line = "".join(item) if isinstance(item, list) else item
                f.write(line)
                if not line.endswith("\n"):
                    f.write("\n")

    def DataFrame_To_xlsx_xlsxwriter(
        self, df: pd.DataFrame, data: dict[str, Any]
    ) -> None:
        """
        https://xlsxwriter.readthedocs.io/working_with_pandas.html
        """
        with pd.ExcelWriter(data["FileName"], engine="xlsxwriter") as writer:
            df.to_excel(writer, sheet_name=data["SheetName"])

    """
    References:
    https://stackoverflow.com/questions/42370977/how-to-save-a-new-sheet-in-an-existing-excel-file-using-pandas/42371251
    https://stackoverflow.com/questions/36814050/openpyxl-get-sheet-by-name
    """

    def DataFrame_To_xlsx_openpyxl(self, df: pd.DataFrame, data: dict[str, Any]) -> None:
        """Write ``df`` to a sheet, keeping the other sheets of an existing file."""
        if os.path.isfile(data["FileName"]):
            writer = pd.ExcelWriter(
                data["FileName"], engine="openpyxl", mode="a", if_sheet_exists="replace"
            )
        else:
            writer = pd.ExcelWriter(data["FileName"], engine="openpyxl")
        with writer:
            df.to_excel(writer, sheet_name=data["SheetName"])

    def DataFrameArray_To_xlsx_openpyxl(
        self, dfArray: list[pd.DataFrame], data: dict[str, Any]
    ) -> None:
        """Write a nonempty batch of frames to a workbook path.

        Supply a list or tuple of DataFrames and a dict with a local
        nonblank FileName and a matching list or tuple of Excel SheetNames. Each
        title must be unique ignoring case and contain 1 to 31 characters.
        Replace the destination only after all sheets have saved and closed.
        """
        if not isinstance(data, dict) or not isinstance(
            data.get("FileName"), (str, os.PathLike)
        ):
            raise ValueError("FileName must be a workbook path")
        destination = Path(data["FileName"])
        if not destination.name.strip() or destination.name == "..":
            raise ValueError("FileName must name a workbook")
        names = data.get("SheetNames")
        if not isinstance(dfArray, (list, tuple)) or not dfArray:
            raise ValueError("Provide at least one DataFrame")
        if not all(isinstance(frame, pd.DataFrame) for frame in dfArray):
            raise ValueError("Every sheet requires a DataFrame")
        if not isinstance(names, (list, tuple)) or len(names) != len(dfArray):
            raise ValueError("Provide one sheet name per frame")
        for name in names:
            if (
                not isinstance(name, str)
                or not name.strip()
                or len(name) > 31
                or name.startswith("'")
                or name.endswith("'")
                or name.casefold() == "history"
                or any(char in name for char in "/\\?*:[]")
                # XML also forbids some characters allowed by openpyxl.
                or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", name)
            ):
                raise ValueError(f"Invalid Excel sheet name: {name!r}")
        if len({name.casefold() for name in names}) != len(names):
            raise ValueError("Sheet names must be unique")

        # Keep the workbook on the same filesystem for atomic replacement.
        with TemporaryDirectory(dir=destination.parent) as directory:
            workbook = Path(directory) / destination.name
            with pd.ExcelWriter(str(workbook), engine="openpyxl") as writer:
                for frame, name in zip(dfArray, names):
                    frame.to_excel(writer, sheet_name=name)
            if destination.is_file():
                shutil.copymode(destination, workbook)
            os.replace(workbook, destination)

            """
            References:
            https://stackoverflow.com/questions/24917201/applying-borders-to-a-cell-in-openpyxl
            """
            # property cell.border should be used instead of cell.style.border
            # if data['thin_border']:
            #     ws = wb.active
            #     thin_border = Border(
            #         left=Side(border_style=BORDER_THIN, color='00000000'),
            #         right=Side(border_style=BORDER_THIN, color='00000000'),
            #         top=Side(border_style=BORDER_THIN, color='00000000'),
            #         bottom=Side(border_style=BORDER_THIN, color='00000000')
            #     )
            #     rows = len(dfArray[dfIndex])+1
            #     columns = len(dfArray[dfIndex].columns)+1
            #     ws.cell(row=rows, column=columns).border = thin_border

    def df_to_sheet_in_existing_workbook(self, cfg: dict[str, Any]) -> None:
        # cfg_example = {'template_file_name': file_name, 'sheetname': sheetname, 'saved_file_name': file_name, 'if_sheet_exists': 'replace', 'df': df, 'index': False}

        template_file_name = cfg["template_file_name"]
        saved_file_name = cfg.get("saved_file_name") or template_file_name
        sheetname = cfg["sheetname"]
        df = cfg["df"]
        if_sheet_exists = cfg.get("if_sheet_exists", "replace")
        index = cfg.get("index", True)

        if len(df) > 0:
            # Never edit the template itself when another output name is given.
            if os.path.abspath(saved_file_name) != os.path.abspath(template_file_name):
                shutil.copyfile(template_file_name, saved_file_name)
            with pd.ExcelWriter(
                saved_file_name,
                engine="openpyxl",
                if_sheet_exists=if_sheet_exists,
                mode="a",
            ) as writer:
                df.to_excel(writer, sheet_name=sheetname, index=index)
            logger.info(f"Data write to sheet {sheetname} SUCCESS...")
        else:
            logger.info(f"No data to write to sheet {sheetname}")

    def df_to_table_as_image(self, df: pd.DataFrame, cfg: dict[str, Any]) -> None:
        (ax, fig) = self.render_df_table(
            df, header_columns=0, col_width=2.0, font_size=8
        )
        fig.savefig(cfg["file_name"])
        self.plt.close()

    def df_to_table_as_docx(self, df: pd.DataFrame, cfg: dict[str, Any]) -> None:
        from docx import Document

        document = Document()
        document.add_heading("Heading")
        table = document.add_table(
            rows=(df.shape[0] + 1), cols=df.shape[1]
        )  # First row are table headers!

        for j in range(df.shape[-1]):
            table.cell(0, j).text = df.columns[j]
        for i in range(df.shape[0]):
            for j in range(df.shape[-1]):
                table.cell(i + 1, j).text = str(df.values[i, j])

        document.save(cfg["file_name"] + ".docx")

    def render_df_table(
        self,
        data: pd.DataFrame,
        col_width: float = 3.0,
        row_height: float = 0.625,
        font_size: int = 14,
        header_color: str = "#40466e",
        row_colors: Optional[list[str]] = None,
        edge_color: str = "w",
        bbox: Optional[list[float]] = None,
        header_columns: int = 0,
        ax: Any = None,
        **kwargs: Any,
    ) -> Any:
        import matplotlib.pyplot as plt

        if bbox is None:
            bbox = [0, 0, 1, 1]
        if row_colors is None:
            row_colors = ["#f1f1f2", "w"]
        self.plt = plt

        if ax is None:
            size = (np.array(data.shape[::-1]) + np.array([0, 1])) * np.array(
                [col_width, row_height]
            )
            fig, ax = plt.subplots(figsize=size)
            ax.axis("off")
        else:
            fig = ax.figure

        mpl_table = ax.table(
            cellText=data.values, bbox=bbox, colLabels=data.columns, **kwargs
        )

        mpl_table.auto_set_font_size(False)
        mpl_table.set_fontsize(font_size)

        for k, cell in mpl_table.get_celld().items():
            cell.set_edgecolor(edge_color)
            if k[0] == 0 or k[1] < header_columns:
                cell.set_text_props(weight="bold", color="w")
                cell.set_facecolor(header_color)
            else:
                cell.set_facecolor(row_colors[k[0] % len(row_colors)])
        return ax, fig

    def write_ascii_file_from_text(self, text: str, file_name: str) -> None:
        with open(file_name, "wb") as f:
            f.write(text.encode())

    def WriteOrcaFlexYMLFile(
        self,
        Files: Iterable[str | os.PathLike[str] | Mapping[str, Any]],
        output_filename: str | os.PathLike[str],
    ) -> None:
        """Combine a nonempty iterable of YAML mappings and text file paths.

        A one-shot iterator is consumed once. The output must be a nonblank
        file path distinct from every input, including hard links.
        """
        from assetutilities.common.utilities import is_file_valid_func

        if (
            not isinstance(output_filename, (str, os.PathLike))
            or not os.path.basename(output_filename).strip()
        ):
            raise ValueError("OrcaFlex output must be a nonblank file path")
        if (
            not isinstance(Files, Iterable)
            or isinstance(Files, (str, bytes, Mapping))
            or np.ma.is_masked(Files)
        ):
            raise ValueError("Expected an iterable of OrcaFlex fragments")

        # Prepare the fragments in one pass before opening the destination.
        destination = Path(output_filename)
        fragments = []
        for source in Files:
            if isinstance(source, Mapping):
                fragments.append(yaml.dump(dict(source)))
                continue
            if (
                not isinstance(source, (str, os.PathLike))
                or not os.path.basename(source).strip()
            ):
                raise ValueError("OrcaFlex fragment must be a mapping or file path")
            found, _ = is_file_valid_func(source)
            if not found:
                raise FileNotFoundError(source)
            if destination.exists() and destination.samefile(source):
                raise ValueError("OrcaFlex output would overwrite an input file")
            fragment = Path(source).read_text()
            if fragment and not fragment.endswith("\n"):
                fragment += "\n"
            fragments.append(fragment)
        if not fragments:
            raise ValueError("OrcaFlex input must not be empty")
        with destination.open("w") as f:
            f.writelines(fragments)
        logger.info(f'Write file: "{output_filename}" .... COMPLETE')
