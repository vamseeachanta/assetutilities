# ABOUTME: Regression and branch tests for reading tables from ZIP files and zipping by stem.
# ABOUTME: Covers encodings, unreadable members, empty archives, extension checks and the worker limit.

import ntpath
import zipfile
from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path

import numpy as np
import pytest
from assetutilities.modules.csv_utilities.csv_utilities import CSVUtilities
from assetutilities.modules.yml_utilities.ruamel_yaml import RuamelYAML
from assetutilities.modules.zip_utilities import zip_utilities
from assetutilities.modules.zip_utilities.zip_files_to_dataframe import ZipFilestoDf
from assetutilities.modules.zip_utilities.zip_utilities import ZipUtilities


def read(path, column_names=None, nrows=None):
    settings = {"file_name": str(path), "column_names": column_names, "nrows": nrows}
    return ZipFilestoDf().zip_file_to_dataframe({"zip_utilities": settings})


@pytest.fixture
def archive(tmp_path):
    def build(members):
        path = tmp_path / "a.zip"
        with zipfile.ZipFile(path, "w") as zf:
            for name, content in members.items():
                zf.writestr(name, content)
        return path

    return build


class TestZipToDataframe:
    def test_members_are_keyed_by_stem(self, archive):
        frames = read(archive({"d/": "", "d/one.csv": "a,b\n1,2\n", "two.txt": "a\n3\n"}))
        assert {name: frame.to_dict("list") for name, frame in frames.items()} == {
            "one": {"a": [1], "b": [2]},
            "two": {"a": [3]},
        }

    def test_latin1_text_is_read(self, archive):
        frames = read(archive({"one.csv": "name\nM\xfcnchen\n".encode("latin-1")}))
        assert frames["one"]["name"].tolist() == ["M\xfcnchen"]

    def test_column_names_and_row_limit(self, archive):
        frames = read(archive({"one.csv": "a,b\n1,2\n3,4\n"}), ["x", "y"], nrows=1)
        assert frames["one"].to_dict("list") == {"x": [1], "y": [2]}

    def test_unreadable_member_does_not_stop_the_others(self, archive):
        frames = read(archive({"empty.csv": "", "one.csv": "a\n1\n"}))
        assert list(frames) == ["one"]

    def test_duplicate_table_keys_are_rejected(self, archive):
        path = archive({"A/load.csv": "kN\n90\n", "B/load.csv": "kN\n10\n"})
        with pytest.raises(ValueError, match="load"):
            read(path)

    def test_headerless_keeps_first_measurement(self, archive):
        path = archive({"load.csv": "0,90\n1,10\n"})
        cfg = {"zip_utilities": {"file_name": path, "column_names": ["t", "kN"],
                                 "nrows": 2, "headerless": True}}
        frames = ZipFilestoDf().zip_file_to_dataframe(cfg)
        assert frames["load"].to_dict("list") == {"t": [0, 1], "kN": [90, 10]}

    @pytest.mark.parametrize("flag", ["'false'", ".nan"])
    def test_invalid_yaml_headerless_cannot_displace_peak(self, archive, tmp_path, flag):
        path = archive({"load.csv": "1,2\n0,10\n1,90\n"})
        config = tmp_path / "loads.yml"
        config.write_text(
            f"zip_utilities:\n  file_name: '{path}'\n  column_names: [t, kN]\n"
            f"  nrows: 2\n  headerless: {flag}\n",
            encoding="utf-8",
        )
        _, cfg = RuamelYAML().load_clean_yaml_file(config)
        with pytest.raises(ValueError, match="headerless"):
            ZipFilestoDf().zip_file_to_dataframe(cfg)

    def test_direct_parse_defaults_to_numeric_header(self, archive):
        path = archive({"load.csv": "1,2,3\n0,10,\n1,90,\n2,30,\n"})
        with zipfile.ZipFile(path) as zf:
            frames = ZipFilestoDf().parse_zip_files(
                {}, ["t", "kN", "empty"], np.int32(2), zf, zf.namelist(), {}, ","
            )
        assert frames["load"]["kN"].tolist() == [10, 90]
        assert frames["load"]["empty"].isna().all()

    def test_false_keeps_numeric_header_and_leaves_config_intact(self, archive):
        path = archive({"load.csv": "1,2\n0,10\n1,90\n"})
        settings = {"file_name": path, "column_names": ["t", "kN"], "nrows": 2}
        cfg = {"zip_utilities": {**settings, "headerless": False}}
        frame = ZipFilestoDf().zip_file_to_dataframe(cfg)["load"]
        assert frame["kN"].tolist() == [10, 90]
        assert "csv_utilities" not in cfg

    @pytest.mark.parametrize(
        "field, value",
        [("zf", None), ("file_list", "load.csv"), ("file_list", [" "]),
         ("dataframe_dict", []), ("delimiter", "bad")],
    )
    def test_direct_parse_rejects_invalid_inputs(self, archive, field, value):
        path = archive({"load.csv": "kN\n90\n"})
        with zipfile.ZipFile(path) as zf:
            args = {"zf": zf, "file_list": zf.namelist(), "dataframe_dict": {}, "delimiter": ","}
            args[field] = value
            with pytest.raises(ValueError, match=field):
                ZipFilestoDf().parse_zip_files({}, None, None, **args)

    @pytest.mark.parametrize(
        "field, value",
        [
            ("headerless", None),
            ("headerless", 0),
            ("headerless", np.int32(1)),
            ("file_name", np.nan),
            ("file_name", " "),
            ("column_names", ["t", np.nan]),
            ("column_names", ["t", " "]),
            ("column_names", False),
            ("nrows", False),
            ("nrows", 1.5),
        ] + [
            (field, value)
            for field in ("headerless", "nrows")
            for value in (
                np.bool_(True), np.ma.masked, np.nan, np.timedelta64(1, "ns"),
                np.datetime64("2026-12-01"), timedelta(days=1), datetime(2026, 12, 1),
                1j, "false",
            )
        ],
    )
    def test_invalid_options_raise_outside_member_handler(self, archive, field, value):
        path = archive({"load.csv": "1,2\n0,10\n1,90\n"})
        options = {"file_name": path, "column_names": ["t", "kN"], "nrows": 2}
        options[field] = value
        with pytest.raises(ValueError, match=field):
            ZipFilestoDf().zip_file_to_dataframe({"zip_utilities": options})

    @pytest.mark.parametrize(
        "field, value",
        [
            ("headerless", "false"), ("headerless", np.nan), ("nrows", 1.0),
            ("delimiter", None), ("file", "bad path"),
        ],
    )
    def test_direct_csv_refuses_invalid_options(self, field, value):
        options = {"file": BytesIO(b"1,2\n0,10\n1,90\n"), field: value}
        with pytest.raises(ValueError, match=field):
            CSVUtilities().read_zip_file_with_latin1({"csv_utilities": options})

    def test_empty_archive_is_rejected(self, archive):
        with pytest.raises(ValueError, match="is empty"):
            read(archive({}))


class TestZipByStem:
    def cfg(self, tmp_path, stems, **parallel):
        source = tmp_path / "in"
        source.mkdir()
        for stem in stems:
            (source / f"{stem}.csv").write_text(stem)
            (source / f"{stem}.log").write_text("skipped")
        return {
            "basename": "zip_utilities",
            "analysis_settings": {"flag": True, "by": "stem"},
            "file_management": {
                "filename": {"extension": ["csv"]},
                "input_files": {"csv": [Path(f"{stem}.csv") for stem in stems]},
            },
            "analysis": {"input_directory": str(source), "filename": {"extension": ["csv"]}},
            "Analysis": {
                "analysis_root_folder": str(tmp_path),
                "result_folder": str(tmp_path),
            },
            "parallel_processing": parallel,
        }

    def test_windows_output_collisions_preserve_archive(self, tmp_path, monkeypatch):
        cfg = self.cfg(tmp_path, ["Case_A", "case_B", "other"], enabled=False)
        cfg["file_management"] = {
            "filename": {"extension": ["yml", "txt"]},
            "input_files": {"yml": [Path("Case.yml"), Path("other.yml")],
                            "txt": [Path("case.txt")]},
        }
        previous = tmp_path / "Case.zip"
        previous.write_bytes(b"original")
        monkeypatch.setattr(zip_utilities.os.path, "normcase", ntpath.normcase)
        results = ZipUtilities().router(cfg)["zip_utilities"]
        assert [item["stem"] for item in results] == ["other"]
        assert previous.read_bytes() == b"original"
        assert len(list(tmp_path.glob("*.zip"))) == 2

    @pytest.mark.parametrize("extensions", [None, [None], float("nan")])
    def test_invalid_input_extensions(self, tmp_path, extensions):
        cfg = self.cfg(tmp_path, ["case"])
        cfg["analysis"]["filename"]["extension"] = extensions
        assert ZipUtilities().router(cfg)["zip_utilities"] == []
        assert not (tmp_path / "case.zip").exists()

    @pytest.mark.parametrize(
        "extensions",
        [[], (), [""], ["."], [".."], ["csv", ""], ["", "csv"], [" "], ["c sv"],
         ["a/csv"], ["a\\csv"], [b"csv"], [True], [np.int32(1)], [np.timedelta64(1)]],
    )
    def test_empty_or_blank_extensions_preserve_archive(self, tmp_path, extensions):
        cfg = self.cfg(tmp_path, ["case"])
        cfg["analysis"]["filename"]["extension"] = extensions
        previous = tmp_path / "case.zip"
        with zipfile.ZipFile(previous, "w") as archive:
            archive.writestr("important.csv", "keep")
        assert ZipUtilities().router(cfg)["zip_utilities"] == []
        with zipfile.ZipFile(previous) as archive:
            assert archive.namelist() == ["important.csv"]

    def test_sequential_run_zips_and_unzips(self, tmp_path):
        cfg = ZipUtilities().router(self.cfg(tmp_path, ["one", "two"], enabled=False))
        results = cfg["zip_utilities"]
        assert [item["stem"] for item in results] == ["one", "two"]
        ZipUtilities().unzip_files(results[0]["zip_file_path"], str(tmp_path / "out"))
        assert [p.name for p in (tmp_path / "out").iterdir()] == ["one.csv"]

    @pytest.mark.parametrize("parallel", [False, True])
    def test_longest_matching_stem_owns_each_file(self, tmp_path, parallel):
        stems = ["caseA", "caseA_mod", "caseA_mod_1"]
        cfg = self.cfg(tmp_path, stems, enabled=parallel, max_workers=2)
        source = Path(cfg["analysis"]["input_directory"])
        for name in ("caseA_part2.csv", "old_caseA_mod_1.csv", "caseA_mod_10.csv"):
            (source / name).write_text(name)

        results = ZipUtilities().router(cfg)["zip_utilities"]
        expected = {
            "caseA": ["caseA.csv", "caseA_part2.csv"],
            "caseA_mod": ["caseA_mod.csv", "caseA_mod_10.csv"],
            "caseA_mod_1": ["caseA_mod_1.csv", "old_caseA_mod_1.csv"],
        }
        assert sorted(item["stem"] for item in results) == stems
        for item in results:
            with zipfile.ZipFile(item["zip_file_path"]) as archive:
                assert sorted(archive.namelist()) == expected[item["stem"]]

    def test_stems_compete_across_marker_extensions_in_input_order(self, tmp_path):
        cfg = self.cfg(tmp_path, ["ab", "cd", "ab_mod"], enabled=False)
        markers = cfg["file_management"]
        markers["filename"]["extension"] = ["yml", "txt"]
        markers["input_files"] = {
            "yml": [Path("cd.yml"), Path("ab.yml")],
            "txt": [Path("ab_mod.txt"), Path("cd.txt")],
        }
        (tmp_path / "in" / "ab_cd.csv").touch()
        results = ZipUtilities().router(cfg)["zip_utilities"]
        assert [item["stem"] for item in results] == ["cd", "ab", "ab_mod"]
        assert [sorted(Path(p).name for p in item["files"]) for item in results] == [
            ["ab_cd.csv", "cd.csv"],
            ["ab.csv"],
            ["ab_mod.csv"],
        ]

    @pytest.mark.parametrize(
        ("stem", "expected"),
        [
            # A longer number is another run; a suffix or prefix is the same run.
            ("run_1", ["old_run_1.csv", "run_1.csv", "run_1_part2.csv", "run_1a.csv"]),
            ("run_10", ["run_10.csv", "run_10_part2.csv"]),
            ("1_run", ["1_run.csv"]),
            # A stem without a digit at its edge keeps matching anywhere.
            ("part", ["run_10_part2.csv", "run_1_part2.csv"]),
            # A stem is plain text, not a pattern.
            ("r.n", []),
        ],
    )
    def test_stem_does_not_match_part_of_a_number(self, tmp_path, stem, expected):
        cfg = self.cfg(tmp_path, [stem], enabled=False)
        source = Path(cfg["analysis"]["input_directory"])
        for path in source.iterdir():
            path.unlink()
        for name in (
            "run_1.csv run_1_part2.csv run_1a.csv old_run_1.csv run_10.csv "
            "run_10_part2.csv run_100.csv 1_run.csv 21_run.csv"
        ).split():
            (source / name).write_text(name)
        (result,) = ZipUtilities().router(cfg)["zip_utilities"]
        with zipfile.ZipFile(result["zip_file_path"]) as zf:
            assert sorted(zf.namelist()) == expected

    def test_failed_stem_is_left_out(self, tmp_path):
        cfg = self.cfg(tmp_path, ["one"], enabled=False)
        cfg["Analysis"]["result_folder"] = str(tmp_path / "absent")
        assert ZipUtilities().router(cfg)["zip_utilities"] == []

    def test_parallel_failure_does_not_reassign_files_to_shorter_stem(self, tmp_path):
        cfg = self.cfg(tmp_path, ["caseA", "caseA_mod"], enabled=True)
        (tmp_path / "caseA_mod.zip").mkdir()  # Block only the longer stem's output.
        (result,) = ZipUtilities().router(cfg)["zip_utilities"]
        with zipfile.ZipFile(result["zip_file_path"]) as archive:
            assert archive.namelist() == ["caseA.csv"]

    @pytest.mark.parametrize("requested", ["auto", 500, -1])
    def test_worker_count_stays_within_the_windows_limit(
        self, tmp_path, monkeypatch, requested
    ):
        asked = []
        monkeypatch.setattr(zip_utilities, "cpu_count", lambda: 128)
        monkeypatch.setattr(
            ZipUtilities,
            "_process_stems_parallel",
            lambda self, cfg, groups, workers: asked.append(workers) or [],
        )
        stems = [f"s{i:03d}" for i in range(100)]
        ZipUtilities().router(self.cfg(tmp_path, stems, max_workers=requested))
        assert asked == [61]

    @pytest.mark.parametrize("extensions", [["csv", "csv.gz"], [".csv", ".csv.gz"]])
    def test_longest_stem_cannot_claim_the_file_extension(self, tmp_path, extensions):
        cfg = self.cfg(tmp_path, ["case", "case.csv"], enabled=False)
        cfg["analysis"]["filename"]["extension"] = extensions
        source = tmp_path / "in"
        (source / "case.csv.gz").touch()
        (source / "case.notcsv").touch()
        (source / "case_dir.csv").mkdir()

        results = ZipUtilities().router(cfg)["zip_utilities"]
        members = {}
        for item in results:
            with zipfile.ZipFile(item["zip_file_path"]) as archive:
                members[item["stem"]] = sorted(archive.namelist())
        assert members == {
            "case": ["case.csv", "case.csv.gz"],
            "case.csv": ["case.csv.csv"],
        }


def test_missing_source_preserves_existing_archive(tmp_path, archive):
    path = archive({"original.csv": "kN\n80\n"})
    before = path.read_bytes()
    cfg = {"Analysis": {"result_folder": tmp_path}}
    with pytest.raises(FileNotFoundError):
        ZipUtilities().zip_files(cfg, [tmp_path / "absent.csv"], path.stem)
    assert path.read_bytes() == before
    assert list(tmp_path.iterdir()) == [path]


def test_archive_cannot_replace_its_input(tmp_path, archive):
    path = archive({"original.csv": "kN\n80\n"})
    before = path.read_bytes()
    cfg = {"Analysis": {"result_folder": tmp_path}}
    with pytest.raises(ValueError, match="input"):
        ZipUtilities().zip_files(cfg, [path], path.stem)
    assert path.read_bytes() == before


def test_duplicate_archive_names_refused_before_writing(tmp_path):
    paths = [tmp_path / folder / "load.csv" for folder in ("A", "B")]
    for path, load in zip(paths, [90, 10]):
        path.parent.mkdir()
        path.write_text(f"kN\n{load}\n")
    cfg = {"Analysis": {"result_folder": tmp_path}}
    with pytest.raises(ValueError, match="load.csv"):
        ZipUtilities().zip_files(cfg, paths, "run")
    assert not (tmp_path / "run.zip").exists()


def test_read_only_archive_is_not_replaced(tmp_path, archive):
    path = archive({"original.csv": "kN\n80\n"})
    before = path.read_bytes()
    source = tmp_path / "replacement.csv"
    source.write_text("kN\n10\n")
    cfg = {"Analysis": {"result_folder": tmp_path}}
    path.chmod(0o444)
    try:
        with pytest.raises(PermissionError):
            ZipUtilities().zip_files(cfg, [source], path.stem)
        assert path.read_bytes() == before
        assert set(tmp_path.iterdir()) == {path, source}
    finally:
        path.chmod(0o600)
