#!/usr/bin/env python3
"""Python Automation Toolkit.

Four file-management tools behind one CLI: organise files into folders,
find and remove duplicate files, create/rotate/restore zip backups, and
analyse log files. Standard library only.

Usage:
    python automation_toolkit.py organize SRC DEST --by extension
    python automation_toolkit.py duplicates DIR [--remove] [--keep newest] [--dry-run]
    python automation_toolkit.py backup create SRC BACKUP_DIR [--rotate N]
    python automation_toolkit.py backup restore BACKUP_DIR ARCHIVE_NAME DEST
    python automation_toolkit.py logs FILE --errors | --levels | --pattern REGEX
"""

import argparse
import hashlib
import json
import logging
import re
import shutil
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


def _collision_safe_dest(dest: Path) -> Path:
    """Return a destination path that does not overwrite an existing file.

    ``report.pdf`` becomes ``report_1.pdf``, then ``report_2.pdf``, and so on.
    """
    if not dest.exists():
        return dest
    counter = 1
    while True:
        candidate = dest.with_name(f"{dest.stem}_{counter}{dest.suffix}")
        if not candidate.exists():
            return candidate
        counter += 1


class FileOrganizer:
    """Organise files into subfolders by extension, date, or custom rules."""

    def __init__(self, source_dir: str, dest_dir: str):
        self.source_dir = Path(source_dir)
        self.dest_dir = Path(dest_dir)

    def _move(self, file_path: Path, dest_folder: Path) -> None:
        dest_folder.mkdir(parents=True, exist_ok=True)
        shutil.move(str(file_path), str(_collision_safe_dest(dest_folder / file_path.name)))

    def organize_by_extension(self) -> Dict[str, int]:
        """Move files to folders named after their extension."""
        stats: Dict[str, int] = {}
        for file_path in list(self.source_dir.iterdir()):
            if file_path.is_file():
                ext = file_path.suffix.lower() or "no_extension"
                self._move(file_path, self.dest_dir / ext.replace(".", ""))
                stats[ext] = stats.get(ext, 0) + 1
        logger.info("Organized %d files by extension", sum(stats.values()))
        return stats

    def organize_by_date(self, date_format: str = "%Y-%m") -> Dict[str, int]:
        """Move files to folders named after their modification date."""
        stats: Dict[str, int] = {}
        for file_path in list(self.source_dir.iterdir()):
            if file_path.is_file():
                mtime = datetime.fromtimestamp(file_path.stat().st_mtime)
                folder_name = mtime.strftime(date_format)
                self._move(file_path, self.dest_dir / folder_name)
                stats[folder_name] = stats.get(folder_name, 0) + 1
        logger.info("Organized %d files by date", sum(stats.values()))
        return stats

    def organize_by_rules(self, rules: Dict[str, List[str]]) -> Dict[str, int]:
        """Move files matching glob patterns into named folders.

        Args:
            rules: destination folder -> glob patterns,
                   e.g. ``{"images": ["*.jpg", "*.png"], "docs": ["*.pdf"]}``
        """
        stats: Dict[str, int] = {}
        for dest_folder, patterns in rules.items():
            for pattern in patterns:
                for file_path in list(self.source_dir.glob(pattern)):
                    if file_path.is_file():
                        self._move(file_path, self.dest_dir / dest_folder)
                        stats[dest_folder] = stats.get(dest_folder, 0) + 1
        logger.info("Organized %d files by rules", sum(stats.values()))
        return stats


class DuplicateFinder:
    """Find and optionally remove duplicate files by content hash.

    Files are first grouped by size (cheap) and only same-size files are
    hashed (SHA-256), so large trees scan quickly.
    """

    def __init__(self, directory: str):
        self.directory = Path(directory)

    @staticmethod
    def calculate_hash(file_path: Path, block_size: int = 65536) -> str:
        """SHA-256 of a file, read in chunks so memory stays flat."""
        hasher = hashlib.sha256()
        with open(file_path, "rb") as f:
            while chunk := f.read(block_size):
                hasher.update(chunk)
        return hasher.hexdigest()

    def find_duplicates(self) -> Dict[str, List[Path]]:
        """Return ``{hash: [paths...]}`` for every set of identical files."""
        by_size: Dict[int, List[Path]] = {}
        for file_path in self.directory.rglob("*"):
            if file_path.is_file():
                by_size.setdefault(file_path.stat().st_size, []).append(file_path)

        duplicates: Dict[str, List[Path]] = {}
        for paths in by_size.values():
            if len(paths) < 2:
                continue
            by_hash: Dict[str, List[Path]] = {}
            for path in paths:
                try:
                    by_hash.setdefault(self.calculate_hash(path), []).append(path)
                except OSError as e:
                    logger.error("Error processing %s: %s", path, e)
            for file_hash, group in by_hash.items():
                if len(group) > 1:
                    duplicates[file_hash] = sorted(group)

        logger.info("Found %d sets of duplicates", len(duplicates))
        return duplicates

    def remove_duplicates(self, keep: str = "first", dry_run: bool = False) -> List[Path]:
        """Delete duplicates, keeping one file per set.

        Args:
            keep: ``"first"`` (alphabetically first path) or ``"newest"``.
            dry_run: if True, report what would be removed without deleting.

        Returns:
            The list of removed (or would-be-removed) paths.
        """
        if keep not in ("first", "newest"):
            raise ValueError(f"keep must be 'first' or 'newest', got {keep!r}")

        removed: List[Path] = []
        for paths in self.find_duplicates().values():
            if keep == "newest":
                paths = sorted(paths, key=lambda p: p.stat().st_mtime, reverse=True)
            for path in paths[1:]:
                removed.append(path)
                if dry_run:
                    logger.info("[dry run] would remove: %s", path)
                else:
                    path.unlink()
                    logger.debug("Removed duplicate: %s", path)

        action = "Would remove" if dry_run else "Removed"
        logger.info("%s %d duplicate files", action, len(removed))
        return removed


class BackupManager:
    """Create, rotate, and restore timestamped zip backups."""

    def __init__(self, source: str, backup_dir: str):
        self.source = Path(source)
        self.backup_dir = Path(backup_dir)
        self.backup_dir.mkdir(parents=True, exist_ok=True)

    def create_backup(self, name: Optional[str] = None) -> Path:
        """Zip the source tree into ``backup_<timestamp>.zip``."""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = self.backup_dir / f"{name or f'backup_{timestamp}'}.zip"
        with zipfile.ZipFile(backup_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for file_path in sorted(self.source.rglob("*")):
                if file_path.is_file():
                    zf.write(file_path, file_path.relative_to(self.source))
        logger.info("Created backup: %s", backup_path)
        return backup_path

    def rotate_backups(self, keep_count: int = 5) -> List[Path]:
        """Delete the oldest backups beyond ``keep_count``."""
        backups = sorted(self.backup_dir.glob("*.zip"), key=lambda p: p.stat().st_mtime, reverse=True)
        removed = []
        for backup in backups[keep_count:]:
            backup.unlink()
            removed.append(backup)
        logger.info("Rotated backups, removed %d", len(removed))
        return removed

    def restore_backup(self, backup_name: str, dest: str) -> Path:
        """Extract a named backup archive into ``dest``."""
        backup_path = self.backup_dir / backup_name
        if not backup_path.exists():
            raise FileNotFoundError(f"Backup not found: {backup_path}")
        dest_path = Path(dest)
        dest_path.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(backup_path, "r") as zf:
            zf.extractall(dest_path)
        logger.info("Restored backup to: %s", dest_path)
        return dest_path


class LogAnalyzer:
    """Extract errors, count levels, and grep patterns in a log file."""

    LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")

    def __init__(self, log_file: str):
        self.log_file = Path(log_file)

    def extract_errors(self, output_file: Optional[str] = None) -> List[str]:
        """Return ERROR/CRITICAL lines; optionally write them to a file."""
        errors = [
            line.strip()
            for line in self.log_file.read_text(encoding="utf-8", errors="replace").splitlines()
            if "ERROR" in line.upper() or "CRITICAL" in line.upper()
        ]
        if output_file:
            Path(output_file).write_text("\n".join(errors), encoding="utf-8")
            logger.info("Wrote %d errors to %s", len(errors), output_file)
        return errors

    def count_by_level(self) -> Dict[str, int]:
        """Count lines per log level (first level found wins per line)."""
        counts: Dict[str, int] = {}
        for line in self.log_file.read_text(encoding="utf-8", errors="replace").splitlines():
            upper = line.upper()
            for level in self.LEVELS:
                if level in upper:
                    counts[level] = counts.get(level, 0) + 1
                    break
        return counts

    def find_patterns(self, pattern: str) -> List[str]:
        """Return lines matching a regex (case-insensitive)."""
        regex = re.compile(pattern, re.IGNORECASE)
        return [
            line.strip()
            for line in self.log_file.read_text(encoding="utf-8", errors="replace").splitlines()
            if regex.search(line)
        ]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Python Automation Toolkit")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("organize", help="Organise files into subfolders")
    p.add_argument("source")
    p.add_argument("dest")
    p.add_argument("--by", choices=["extension", "date"], default="extension")

    p = sub.add_parser("duplicates", help="Find (and optionally remove) duplicate files")
    p.add_argument("directory")
    p.add_argument("--remove", action="store_true")
    p.add_argument("--keep", choices=["first", "newest"], default="first")
    p.add_argument("--dry-run", action="store_true")

    p = sub.add_parser("backup", help="Create, rotate, or restore zip backups")
    backup_sub = p.add_subparsers(dest="backup_command", required=True)
    c = backup_sub.add_parser("create")
    c.add_argument("source")
    c.add_argument("backup_dir")
    c.add_argument("--rotate", type=int, metavar="N", help="keep only the newest N archives")
    r = backup_sub.add_parser("restore")
    r.add_argument("backup_dir")
    r.add_argument("archive_name")
    r.add_argument("dest")

    p = sub.add_parser("logs", help="Analyse a log file")
    p.add_argument("file")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--errors", action="store_true")
    g.add_argument("--levels", action="store_true")
    g.add_argument("--pattern", metavar="REGEX")

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)

    if args.command == "organize":
        organizer = FileOrganizer(args.source, args.dest)
        stats = organizer.organize_by_extension() if args.by == "extension" else organizer.organize_by_date()
        print(json.dumps(stats, indent=2))

    elif args.command == "duplicates":
        finder = DuplicateFinder(args.directory)
        if args.remove or args.dry_run:
            removed = finder.remove_duplicates(keep=args.keep, dry_run=args.dry_run)
            print(json.dumps([str(p) for p in removed], indent=2))
        else:
            dupes = finder.find_duplicates()
            print(json.dumps({h[:12]: [str(p) for p in ps] for h, ps in dupes.items()}, indent=2))

    elif args.command == "backup":
        if args.backup_command == "create":
            manager = BackupManager(args.source, args.backup_dir)
            print(manager.create_backup())
            if args.rotate:
                manager.rotate_backups(keep_count=args.rotate)
        else:
            manager = BackupManager(args.dest, args.backup_dir)
            manager.restore_backup(args.archive_name, args.dest)

    elif args.command == "logs":
        analyzer = LogAnalyzer(args.file)
        if args.errors:
            print("\n".join(analyzer.extract_errors()))
        elif args.levels:
            print(json.dumps(analyzer.count_by_level(), indent=2))
        else:
            print("\n".join(analyzer.find_patterns(args.pattern)))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
