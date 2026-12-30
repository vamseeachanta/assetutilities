# ABOUTME: Regression and branch tests for reading tables from ZIP files and zipping by stem.
# ABOUTME: Covers encodings, unreadable members, empty archives, extension checks and the worker limit.

import ntpath
import zipfile
from pathlib import Path

import numpy as np
import pytest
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
