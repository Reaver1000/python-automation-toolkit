"""Tests for automation_toolkit — all run against pytest tmp_path sandboxes."""

import time
import zipfile

import pytest

from automation_toolkit import (
    BackupManager,
    DuplicateFinder,
    FileOrganizer,
    LogAnalyzer,
    _collision_safe_dest,
    main,
)


# ---------- FileOrganizer ----------

def test_organize_by_extension(tmp_path):
    src, dest = tmp_path / "src", tmp_path / "dest"
    src.mkdir()
    (src / "a.txt").write_text("a")
    (src / "b.TXT").write_text("b")
    (src / "c.pdf").write_text("c")
    (src / "noext").write_text("d")

    stats = FileOrganizer(src, dest).organize_by_extension()

    assert stats == {".txt": 2, ".pdf": 1, "no_extension": 1}
    assert (dest / "txt" / "a.txt").exists()
    assert (dest / "txt" / "b.TXT").exists()
    assert (dest / "pdf" / "c.pdf").exists()
    assert (dest / "no_extension" / "noext").exists()
    assert not any(src.iterdir())


def test_organize_by_extension_does_not_overwrite_on_name_collision(tmp_path):
    src, dest = tmp_path / "src", tmp_path / "dest"
    src.mkdir()
    (dest / "txt").mkdir(parents=True)
    (dest / "txt" / "a.txt").write_text("existing")
    (src / "a.txt").write_text("incoming")

    FileOrganizer(src, dest).organize_by_extension()

    assert (dest / "txt" / "a.txt").read_text() == "existing"
    assert (dest / "txt" / "a_1.txt").read_text() == "incoming"


def test_organize_by_date_uses_mtime_folder(tmp_path):
    src, dest = tmp_path / "src", tmp_path / "dest"
    src.mkdir()
    f = src / "old.txt"
    f.write_text("x")
    stamp = time.mktime((2023, 5, 15, 12, 0, 0, 0, 0, -1))
    import os
    os.utime(f, (stamp, stamp))

    stats = FileOrganizer(src, dest).organize_by_date()

    assert stats == {"2023-05": 1}
    assert (dest / "2023-05" / "old.txt").exists()


def test_organize_by_rules(tmp_path):
    src, dest = tmp_path / "src", tmp_path / "dest"
    src.mkdir()
    (src / "pic.jpg").write_text("j")
    (src / "doc.pdf").write_text("p")
    (src / "other.bin").write_text("b")

    stats = FileOrganizer(src, dest).organize_by_rules(
        {"images": ["*.jpg"], "docs": ["*.pdf"]}
    )

    assert stats == {"images": 1, "docs": 1}
    assert (src / "other.bin").exists()  # unmatched files stay put


def test_collision_safe_dest_increments(tmp_path):
    f = tmp_path / "r.txt"
    f.write_text("1")
    (tmp_path / "r_1.txt").write_text("2")
    assert _collision_safe_dest(f).name == "r_2.txt"


# ---------- DuplicateFinder ----------

@pytest.fixture
def dup_tree(tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "a.txt").write_text("same content")
    (tmp_path / "sub" / "b.txt").write_text("same content")
    (tmp_path / "unique.txt").write_text("different")
    return tmp_path


def test_find_duplicates(dup_tree):
    dupes = DuplicateFinder(dup_tree).find_duplicates()
    assert len(dupes) == 1
    (paths,) = dupes.values()
    assert {p.name for p in paths} == {"a.txt", "b.txt"}


def test_find_duplicates_ignores_same_size_different_content(tmp_path):
    (tmp_path / "x.txt").write_text("aaaa")
    (tmp_path / "y.txt").write_text("bbbb")  # same size, different bytes
    assert DuplicateFinder(tmp_path).find_duplicates() == {}


def test_remove_duplicates_keeps_first(dup_tree):
    removed = DuplicateFinder(dup_tree).remove_duplicates(keep="first")
    assert len(removed) == 1
    assert (dup_tree / "a.txt").exists()  # alphabetically first survives
    assert not (dup_tree / "sub" / "b.txt").exists()
    assert (dup_tree / "unique.txt").exists()


def test_remove_duplicates_keeps_newest(dup_tree):
    import os
    old = time.time() - 10_000
    os.utime(dup_tree / "a.txt", (old, old))

    DuplicateFinder(dup_tree).remove_duplicates(keep="newest")

    assert not (dup_tree / "a.txt").exists()
    assert (dup_tree / "sub" / "b.txt").exists()


def test_remove_duplicates_dry_run_deletes_nothing(dup_tree):
    removed = DuplicateFinder(dup_tree).remove_duplicates(dry_run=True)
    assert len(removed) == 1
    assert (dup_tree / "a.txt").exists()
    assert (dup_tree / "sub" / "b.txt").exists()


def test_remove_duplicates_rejects_bad_keep(dup_tree):
    with pytest.raises(ValueError):
        DuplicateFinder(dup_tree).remove_duplicates(keep="oldest")


# ---------- BackupManager ----------

@pytest.fixture
def backup_setup(tmp_path):
    src = tmp_path / "src"
    (src / "nested").mkdir(parents=True)
    (src / "file.txt").write_text("data")
    (src / "nested" / "deep.txt").write_text("deep")
    return src, tmp_path / "backups"


def test_create_backup_archives_full_tree(backup_setup):
    src, backup_dir = backup_setup
    archive = BackupManager(src, backup_dir).create_backup(name="snap")

    assert archive.name == "snap.zip"
    with zipfile.ZipFile(archive) as zf:
        assert sorted(zf.namelist()) == ["file.txt", "nested/deep.txt"]


def test_backup_roundtrip_restores_content(backup_setup, tmp_path):
    src, backup_dir = backup_setup
    manager = BackupManager(src, backup_dir)
    archive = manager.create_backup(name="snap")

    restore_dir = tmp_path / "restored"
    manager.restore_backup(archive.name, restore_dir)

    assert (restore_dir / "file.txt").read_text() == "data"
    assert (restore_dir / "nested" / "deep.txt").read_text() == "deep"


def test_rotate_backups_removes_oldest(backup_setup):
    src, backup_dir = backup_setup
    manager = BackupManager(src, backup_dir)
    archives = [manager.create_backup(name=f"snap{i}") for i in range(4)]
    # Force distinct mtimes so rotation order is deterministic
    import os
    for i, archive in enumerate(archives):
        stamp = time.time() - (100 - i)
        os.utime(archive, (stamp, stamp))

    removed = manager.rotate_backups(keep_count=2)

    assert {p.name for p in removed} == {"snap0.zip", "snap1.zip"}
    assert {p.name for p in backup_dir.glob("*.zip")} == {"snap2.zip", "snap3.zip"}


def test_restore_missing_backup_raises(backup_setup):
    src, backup_dir = backup_setup
    with pytest.raises(FileNotFoundError):
        BackupManager(src, backup_dir).restore_backup("nope.zip", src)


# ---------- LogAnalyzer ----------

LOG = """\
2026-01-01 INFO startup complete
2026-01-01 WARNING disk 80% full
2026-01-01 ERROR db connection refused
2026-01-01 INFO retrying
2026-01-01 CRITICAL db connection lost
"""


@pytest.fixture
def log_file(tmp_path):
    f = tmp_path / "app.log"
    f.write_text(LOG)
    return f


def test_extract_errors_includes_critical(log_file):
    errors = LogAnalyzer(log_file).extract_errors()
    assert len(errors) == 2
    assert "db connection refused" in errors[0]
    assert "db connection lost" in errors[1]


def test_extract_errors_writes_output_file(log_file, tmp_path):
    out = tmp_path / "errors.txt"
    LogAnalyzer(log_file).extract_errors(output_file=str(out))
    assert "db connection refused" in out.read_text()


def test_count_by_level(log_file):
    assert LogAnalyzer(log_file).count_by_level() == {
        "INFO": 2,
        "WARNING": 1,
        "ERROR": 1,
        "CRITICAL": 1,
    }


def test_find_patterns_case_insensitive(log_file):
    assert len(LogAnalyzer(log_file).find_patterns(r"DB CONNECTION")) == 2


# ---------- CLI ----------

def test_cli_organize_and_duplicates_roundtrip(tmp_path, capsys):
    src, dest = tmp_path / "src", tmp_path / "dest"
    src.mkdir()
    (src / "a.txt").write_text("same")
    (src / "b.txt").write_text("same")

    assert main(["organize", str(src), str(dest), "--by", "extension"]) == 0
    assert (dest / "txt" / "a.txt").exists()

    assert main(["duplicates", str(dest), "--remove"]) == 0
    remaining = list((dest / "txt").iterdir())
    assert len(remaining) == 1
