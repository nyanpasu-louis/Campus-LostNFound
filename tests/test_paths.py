"""路径解析测试。"""

from __future__ import annotations

from pathlib import Path

from app.core.paths import ProjectPaths, is_within, iter_model_weight_files


def test_relative_paths_resolve_under_project(tmp_path: Path) -> None:
    paths = ProjectPaths.from_mapping({"data_dir": "data"}, project_root=tmp_path)
    assert paths.data_dir == (tmp_path / "data").resolve()
    expected_database = (tmp_path / "data" / "database" / "campus_lost_found.db").resolve()
    assert paths.database_file == expected_database
    assert paths.exports_dir == (tmp_path / "data" / "exports").resolve()


def test_absolute_paths_are_preserved(tmp_path: Path) -> None:
    target = tmp_path / "elsewhere" / "custom.db"
    paths = ProjectPaths.from_mapping(
        {"data_dir": str(tmp_path / "data"), "database_file": str(target)},
        project_root=tmp_path,
    )
    assert paths.database_file == target.resolve()


def test_ensure_directories_creates_all(tmp_path: Path) -> None:
    paths = ProjectPaths.from_mapping({"data_dir": "data"}, project_root=tmp_path)
    paths.ensure_directories()
    for directory in paths.all_directories():
        assert directory.is_dir()


def test_is_within(tmp_path: Path) -> None:
    assert is_within(tmp_path / "a" / "b", tmp_path)
    assert is_within(tmp_path, tmp_path)
    assert not is_within(tmp_path.parent / "outside", tmp_path)


def test_as_dict_exports_string_paths(tmp_path: Path) -> None:
    paths = ProjectPaths.from_mapping({"data_dir": "data"}, project_root=tmp_path)
    exported = paths.as_dict()
    assert exported["data_dir"] == str(paths.data_dir)
    assert all(isinstance(value, str) for value in exported.values())


def test_iter_model_weight_files_ignores_docs(tmp_path: Path) -> None:
    assert iter_model_weight_files(tmp_path / "missing") == ()

    model_dir = tmp_path / "clipcn"
    model_dir.mkdir()
    (model_dir / "README.md").write_text("docs", encoding="utf-8")
    (model_dir / ".gitattributes").write_text("hidden", encoding="utf-8")
    assert iter_model_weight_files(model_dir) == ()

    weight = model_dir / "clip_cn_rn50.pt"
    weight.write_bytes(b"stub")
    assert iter_model_weight_files(model_dir) == (weight,)
