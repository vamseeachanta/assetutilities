# ABOUTME: Regression and branch tests for SaveData, saveData and the Transform helpers.
# ABOUTME: Every writer is checked by reading its output back.

from collections import OrderedDict

import matplotlib
import numpy as np
import pandas as pd
import pytest
import yaml
from assetutilities.common import saveData as legacy
from assetutilities.common.data import SaveData, Transform, TransformData
from openpyxl.utils.exceptions import IllegalCharacterError

matplotlib.use("Agg")


@pytest.fixture
def save():
    return SaveData()


@pytest.fixture
def df():
    return pd.DataFrame({"a": [1, 2], "b": [3, 4]})


def sheets(path):
    return {
        name: frame.to_dict("list")
        for name, frame in pd.read_excel(path, sheet_name=None, index_col=0).items()
    }


class TestYamlStyles:
    STYLES = [None, False, True, "NonAlias", "ruamel", "round_trip_dump"]

    @pytest.mark.parametrize("style", STYLES)
    def test_every_style_round_trips(self, save, tmp_path, style):
        data = {"b": [1, 2], "a": {"c": "x"}}
        save.saveDataYaml(data, str(tmp_path / "new"), style)
        legacy.saveDataYaml(data, str(tmp_path / "old"), style)
        for name in ("new.yml", "old.yml"):
            assert yaml.safe_load((tmp_path / name).read_text()) == data

    def test_non_alias_writes_repeated_objects_in_full(self, save, tmp_path):
        shared = [1]
        save.saveDataYaml({"a": shared, "b": shared}, str(tmp_path / "f"), "NonAlias")
        assert (tmp_path / "f.yml").read_text() == "a:\n- 1\nb:\n- 1\n"

    def test_ordered_dumper_keeps_key_order(self, tmp_path):
        data = OrderedDict([("z", 1), ("a", 2)])
        legacy.saveDataYaml(data, str(tmp_path / "f"), "OrderedDumper")
        assert (tmp_path / "f.yml").read_text() == "z: 1\na: 2\n"


class TestTextFiles:
    def test_json_failure_preserves_result(self, save, tmp_path):
        path = tmp_path / "result.json"
        path.write_text('{"load":100}')
        with pytest.raises(TypeError):
            save.saveDataJson({"load": np.int64(80)}, str(tmp_path / "result"))
        assert path.read_text() == '{"load":100}'

    def test_embedded_newline(self, save, tmp_path):
        out = tmp_path / "loads.txt"
        save.save_ascii_file_from_array(["100\n200", "300"], str(out))
        assert out.read_text() == "100\n200\n300\n"

    def test_unterminated_comment(self, save, tmp_path):
        head = tmp_path / "head.yml"
        head.write_text("Load_kN: 100 # nominal")
        out = tmp_path / "all.yml"
        save.WriteOrcaFlexYMLFile([str(head), {"Limit_kN": 80}], str(out))
        assert yaml.safe_load(out.read_text()) == {"Load_kN": 100, "Limit_kN": 80}

    @pytest.mark.parametrize("from_file", [False, True])
    def test_orcaflex_iterator_rerun(self, save, tmp_path, from_file):
        out = tmp_path / "model.yml"
        load = {"Load_kN": 100}
        if from_file:
            load = tmp_path / "load.yml"
            load.write_text("Load_kN: 100 # nominal")
        for _ in range(2):
            save.WriteOrcaFlexYMLFile(iter([load, {"Limit_kN": 80}]), out)
            assert yaml.safe_load(out.read_text()) == {"Load_kN": 100, "Limit_kN": 80}

    def test_orcaflex_exhausted_iterator_preserves_output(self, save, tmp_path):
        out = tmp_path / "model.yml"
        records = iter([{"Load_kN": 100}])
        save.WriteOrcaFlexYMLFile(records, out)
        with pytest.raises(ValueError, match="empty"):
            save.WriteOrcaFlexYMLFile(records, out)
        assert out.read_text() == "Load_kN: 100\n"

    @pytest.mark.parametrize(
        "bad",
        [
            True, np.bool_(False), np.ma.masked, np.nan, None, np.int32(100),
            np.timedelta64(100, "ns"), np.datetime64("2026-01-01"), 1j, "  ",
        ],
    )
    def test_orcaflex_rejects_invalid_inputs_before_writing(self, save, tmp_path, bad):
        out = tmp_path / "model.yml"
        out.write_text("Load_kN: 100\n")
        with pytest.raises(ValueError, match="fragment"):
            save.WriteOrcaFlexYMLFile(iter([{"Limit_kN": 80}, bad]), out)
        with pytest.raises(ValueError, match="iterable"):
            save.WriteOrcaFlexYMLFile(bad, out)
        assert out.read_text() == "Load_kN: 100\n"

    @pytest.mark.parametrize("filename", ["  ", np.int32(-1), None])
    def test_orcaflex_rejects_invalid_destination(self, save, tmp_path, monkeypatch, filename):
        monkeypatch.chdir(tmp_path)
        with pytest.raises(ValueError, match="output"):
            save.WriteOrcaFlexYMLFile([{"Load_kN": 100}], filename)
        assert not list(tmp_path.iterdir())

    @pytest.mark.parametrize("linked", [False, True])
    def test_orcaflex_preserves_input(self, save, tmp_path, linked):
        source = tmp_path / "a.yml"
        source.write_text("Load_kN: 100")
        out = source
        if linked:
            out = tmp_path / "linked.yml"
            out.hardlink_to(source)
        with pytest.raises(ValueError):
            save.WriteOrcaFlexYMLFile([str(source), {"Limit_kN": 80}], str(out))
        assert source.read_text() == "Load_kN: 100"

    def test_lines_and_nested_lists(self, save, tmp_path):
        lines = [["a", "b"], "c\n", "d"]
        save.save_ascii_file_from_array(lines, str(tmp_path / "f"), ".txt")
        assert (tmp_path / "f.txt").read_text() == "ab\nc\nd\n"
        assert lines == [["a", "b"], "c\n", "d"]

    def test_combined_yaml_from_files_and_mappings(self, save, tmp_path):
        (tmp_path / "head.yml").write_text("a: 1\n")
        out = tmp_path / "all.yml"
        save.WriteOrcaFlexYMLFile([str(tmp_path / "head.yml"), {"b": 2}], str(out))
        assert out.read_text() == "a: 1\nb: 2\n"

    def test_legacy_dataframe_goes_to_the_results_folder(self, df, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / "results" / "catenary").mkdir(parents=True)
        legacy.saveDataFrame(df, "f")
        assert (tmp_path / "results" / "catenary" / "f.csv").is_file()


class TestWorkbooks:
    EXPECTED = {"a": [1, 2], "b": [3, 4]}

    def test_xlsxwriter(self, save, df, tmp_path):
        path = str(tmp_path / "w.xlsx")
        save.DataFrame_To_xlsx_xlsxwriter(df, {"FileName": path, "SheetName": "S"})
        assert sheets(path) == {"S": self.EXPECTED}

    def test_openpyxl_creates_then_extends_then_replaces(self, save, df, tmp_path):
        path = str(tmp_path / "w.xlsx")
        save.DataFrame_To_xlsx_openpyxl(df, {"FileName": path, "SheetName": "One"})
        save.DataFrame_To_xlsx_openpyxl(df * 2, {"FileName": path, "SheetName": "Two"})
        save.DataFrame_To_xlsx_openpyxl(df * 3, {"FileName": path, "SheetName": "One"})
        assert sheets(path) == {
            "One": {"a": [3, 6], "b": [9, 12]},
            "Two": {"a": [2, 4], "b": [6, 8]},
        }

    @pytest.mark.parametrize(
        "count, names",
        [
            (2, ["Load", "Load"]),
            (2, ["Load", "load"]),
            (0, []),
            (2, ["Load"]),
            (1, ["Load", "Other"]),
            (1, [""]),
            (1, ["Load/A"]),
            (2, ["Load", "Case[1]"]),
            (2, ["Load", "Limit\\kN"]),
            (1, ["x" * 32]),
            (1, ["'Load"]),
            (1, ["Load'"]),
            (1, ["hiSTORY"]),
            (1, ["Load\x00kN"]),
            (1, "A"),
        ],
    )
    def test_invalid_sheets_preserve_workbook(self, save, tmp_path, count, names):
        path = tmp_path / "loads.xlsx"
        pd.DataFrame({"kN": [55]}).to_excel(path, sheet_name="Old")
        original = path.read_bytes()
        frames = [pd.DataFrame({"kN": values}) for values in ([100, 200], [80])]
        with pytest.raises(ValueError):
            save.DataFrameArray_To_xlsx_openpyxl(
                frames[:count], {"FileName": str(path), "SheetNames": names}
            )
        assert path.read_bytes() == original
        assert sheets(path) == {"Old": {"kN": [55]}}

    def test_invalid_frame_preserves_workbook(self, save, df, tmp_path):
        path = tmp_path / "loads.xlsx"
        df.to_excel(path, sheet_name="Old")
        original = path.read_bytes()
        with pytest.raises(ValueError, match="DataFrame"):
            save.DataFrameArray_To_xlsx_openpyxl(
                [df, None], {"FileName": path, "SheetNames": ["Load", "Limit"]}
            )
        assert path.read_bytes() == original

    @pytest.mark.parametrize("filename", ["", "  "])
    def test_blank_workbook_path(self, save, df, tmp_path, monkeypatch, filename):
        monkeypatch.chdir(tmp_path)
        with pytest.raises(ValueError, match="FileName"):
            save.DataFrameArray_To_xlsx_openpyxl(
                [df], {"FileName": filename, "SheetNames": ["Load"]}
            )
        assert not list(tmp_path.iterdir())

    @pytest.mark.parametrize(
        "cell, error",
        [
            (pd.Timestamp("2026-12-01 09:00", tz="UTC"), ValueError),
            ("bad\x01text", IllegalCharacterError),
        ],
    )
    @pytest.mark.parametrize("existing", [True, False])
    def test_failed_second_sheet_leaves_no_partial_workbook(
        self, save, tmp_path, cell, error, existing
    ):
        path = tmp_path / "loads.xlsx"
        if existing:
            pd.DataFrame({"kN": [55]}).to_excel(path, sheet_name="Old")
        before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
        loads = pd.DataFrame({"kN": [np.int32(100)], "missing": [np.nan]})
        with pytest.raises(error):
            save.DataFrameArray_To_xlsx_openpyxl(
                [loads, pd.DataFrame({"time": [cell]})],
                {"FileName": path, "SheetNames": ["Load", "Time"]},
            )
        assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before

    def test_several_frames(self, save, df, tmp_path):
        path = str(tmp_path / "w.xlsx")
        save.DataFrameArray_To_xlsx_openpyxl(
            [df, df * 2], {"FileName": path, "SheetNames": ["One", "Two"]}
        )
        assert list(sheets(path)) == ["One", "Two"]

    @pytest.fixture
    def template(self, df, tmp_path):
        path = str(tmp_path / "template.xlsx")
        df.to_excel(path, sheet_name="Old")
        return path

    def test_new_output_name_leaves_the_template_alone(self, save, df, tmp_path, template):
        output = str(tmp_path / "out.xlsx")
        save.df_to_sheet_in_existing_workbook(
            {
                "template_file_name": template,
                "saved_file_name": output,
                "sheetname": "New",
                "df": df,
            }
        )
        assert list(sheets(template)) == ["Old"]
        assert list(sheets(output)) == ["Old", "New"]

    @pytest.mark.parametrize("same_name", [True, False])
    def test_template_is_extended_in_place(self, save, df, template, same_name):
        cfg = {"template_file_name": template, "sheetname": "New", "df": df}
        if same_name:
            cfg["saved_file_name"] = template
        save.df_to_sheet_in_existing_workbook(cfg)
        assert list(sheets(template)) == ["Old", "New"]

    def test_empty_frame_is_not_written(self, save, template, caplog):
        cfg = {"template_file_name": template, "sheetname": "New", "df": pd.DataFrame()}
        with caplog.at_level("INFO"):
            save.df_to_sheet_in_existing_workbook(cfg)
        assert list(sheets(template)) == ["Old"]
        assert "No data to write to sheet New" in caplog.text


class TestRenderedTables:
    def test_image(self, save, df, tmp_path):
        path = tmp_path / "t.png"
        save.df_to_table_as_image(df, {"file_name": str(path)})
        assert path.read_bytes().startswith(b"\x89PNG")

    def test_existing_axes_are_used(self, save, df):
        import matplotlib.pyplot as plt

        figure, axes = plt.subplots()
        try:
            assert save.render_df_table(df, ax=axes) == (axes, figure)
            assert len(axes.tables[0].get_celld()) == 6
        finally:
            plt.close(figure)

    def test_docx(self, save, df, tmp_path):
        from docx import Document

        save.df_to_table_as_docx(df, {"file_name": str(tmp_path / "t")})
        table = Document(str(tmp_path / "t.docx")).tables[0]
        assert [[cell.text for cell in row.cells] for row in table.rows] == [
            ["a", "b"],
            ["1", "3"],
            ["2", "4"],
        ]


class TestUniqueNames:
    @pytest.mark.parametrize(
        ("style", "expected"),
        [
            ("trailing_alphabet", ["x", "xa", "xaa"]),
            ("leading_alphabet", ["x", "ax", "aax"]),
            ("trailing_space", ["x", "x ", "x  "]),
            ("leading_space", ["x", " x", "  x"]),
        ],
    )
    def test_repeats_are_padded(self, style, expected):
        names = ["x", "x", "x"]
        cfg = {"list": names, "transform_character": style}
        assert Transform().transform_list_to_unique_list(cfg) == expected
        assert names == ["x", "x", "x"]

    def test_result_is_unique_when_the_padded_name_is_taken(self):
        names = ["x", "x", "xa", "y"]
        cfg = {"list": names, "transform_character": "trailing_alphabet"}
        assert Transform().transform_list_to_unique_list(cfg) == ["x", "xaa", "xa", "y"]
        assert names == ["x", "x", "xa", "y"]

    def test_unknown_style_is_rejected(self):
        with pytest.raises(ValueError, match="'bogus'"):
            Transform().transform_list_to_unique_list(
                {"list": ["x"], "transform_character": "bogus"}
            )


class TestTransformDoesNotChangeItsInput:
    def test_json_can_be_made_twice(self, df):
        first = Transform().dataframe_to_json(df)
        assert Transform().dataframe_to_json(df) == first
        assert first == '[{"   ":0,"a":1,"b":3},{"   ":1,"a":2,"b":4}]'
        assert df.columns.tolist() == ["a", "b"]

    def test_json_without_index_and_with_repeated_columns(self):
        df = pd.DataFrame([[1, 2]], columns=["a", "a"])
        text = Transform().dataframe_to_json(df, {"index": False})
        assert text == '[{"a":1,"aa":2}]'
        assert df.columns.tolist() == ["a", "a"]

    def test_transpose_and_add_column(self):
        df = pd.DataFrame({"l": ["p", "q"], "v": [1, 2]})
        cfg = {
            "transposed_df_column_name": {"column": "l", "drop": True},
            "add_column_to_transposed_df": {"location": 0, "header": "h", "values": ["V"]},
        }
        result = Transform().dataframe_to_dataframe(df, cfg)
        assert result.to_dict("records") == [{"h": "V", "p": 1, "q": 2}]
        assert df.columns.tolist() == ["l", "v"]

        kept = df.copy()
        Transform().add_column_to_df(
            kept, {"add_column_to_transposed_df": {"location": 0, "header": "h", "values": [1, 2]}}
        )
        assert kept.columns.tolist() == ["l", "v"]


class TestTransformValues:
    def test_numpy_values_become_plain_python(self):
        data = {
            "f": np.float64(1.5),
            "one": np.array([7]),
            "many": np.array([1, 2]),
            "none": None,
            "list": [1],
            "flag": True,
        }
        result = Transform().convert_numpy_types_to_native_python_types(
            {"datatype": dict, "data": data}
        )
        assert result == {
            "f": 1.5,
            "one": 7,
            "many": [1, 2],
            "none": None,
            "list": [1],
            "flag": True,
        }
        assert type(result["f"]) is float

    def test_other_containers_are_reported(self, caplog):
        cfg = {"datatype": list, "data": []}
        assert Transform().convert_numpy_types_to_native_python_types(cfg) is None
        assert "not supported" in caplog.text

    def test_coordinates_are_projected(self):
        df = pd.DataFrame({"lat": ["29.0", "bad"], "lon": ["-91.0", "-91.0"]})
        cfg = {"Longitude": "lon", "Latitude": "lat", "label": "p"}
        result = Transform().gis_deg_to_distance(df, cfg)
        # UTM zone 15 has its central meridian (500 km easting) at 93 W; two degrees
        # east of it at 29 N is about 2 x 97.4 km further.
        assert result["p_zone"].iloc[0] == 15
        assert result["p_x"].iloc[0] == pytest.approx(694_800, abs=500)
        assert pd.isna(result["p_x"].iloc[1])

    def test_json_strings_become_objects(self):
        df = pd.DataFrame({"j": ['{"a": 1}']})
        cfg = {"json_transformation": {"columns": ["j"]}}
        assert Transform().df_JSON_strings_values_to_dict(df, cfg)["j"].iloc[0] == {"a": 1}
        assert Transform().df_JSON_strings_values_to_dict(None, cfg) is None

    def test_html(self, df):
        html = Transform().dataframe_to_html(df, {"index": False})
        assert '<thead class="thead-light">' in html
        assert html.count("<tr") == 3
        assert "physics" in Transform().dataframe_to_html()

    def test_nested_html(self):
        df = pd.DataFrame({"j": [{"a": [1, 2]}, {"a": 1}]})
        result = Transform().dataframe_to_html(df, {"json_transformation": {"columns": ["j"]}})
        assert [row["j"].count("<table") for row in result] == [1, 1]

    @pytest.mark.parametrize(("data", "expected"), [([1, 2], [3, 5]), (4, 9)])
    def test_linear_dispatch(self, data, expected):
        cfg = {"type": "linear", "scale": 2, "shift": 1, "data": data}
        TransformData().get_transformed_data(cfg)
        assert cfg["data"] == expected
