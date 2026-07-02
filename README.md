# Python Automation Toolkit

[![CI](https://github.com/Reaver1000/python-automation-toolkit/actions/workflows/ci.yml/badge.svg)](https://github.com/Reaver1000/python-automation-toolkit/actions/workflows/ci.yml)

Four file-management tools behind one CLI. **Standard library only** — no dependencies to install for the tool itself; `pytest` is the only dev dependency.

| Tool | What it does |
|---|---|
| `organize` | Sort a folder's files into subfolders by extension or by modification month |
| `duplicates` | Find byte-identical files (size pre-filter + SHA-256), list or delete them, with `--dry-run` |
| `backup` | Timestamped zip backups with rotation (`--rotate N` keeps the newest N) and restore |
| `logs` | Pull ERROR/CRITICAL lines from a log, count entries per level, or grep a regex |

## Usage

```bash
# Sort ~/Downloads into ./sorted/txt, ./sorted/pdf, ...
python automation_toolkit.py organize ~/Downloads ./sorted --by extension

# See what duplicate removal WOULD delete, without deleting anything
python automation_toolkit.py duplicates ./photos --dry-run

# Actually delete, keeping the newest copy of each duplicate set
python automation_toolkit.py duplicates ./photos --remove --keep newest

# Nightly-style backup: create archive, keep only the 7 newest
python automation_toolkit.py backup create ./project ./backups --rotate 7
python automation_toolkit.py backup restore ./backups backup_20260702_090000.zip ./restored

# Log triage
python automation_toolkit.py logs app.log --errors
python automation_toolkit.py logs app.log --levels
python automation_toolkit.py logs app.log --pattern "timeout|refused"
```

## Design notes

- **Nothing is ever overwritten.** File moves resolve name collisions by suffixing (`report.pdf` → `report_1.pdf`) rather than clobbering — the organiser is safe to run into a non-empty destination.
- **Duplicate detection is two-phase**: files are grouped by size first, and only same-size candidates are hashed. On a typical photo library this skips hashing for almost everything. SHA-256 rather than MD5 — collision resistance matters when the next step is deletion.
- **Destructive operations have a dry-run.** `duplicates --dry-run` prints exactly what `--remove` would delete.
- **Backups are deterministic**: archive members are written in sorted order, so two backups of the same tree are byte-comparable.

## Tests

```bash
pip install pytest
pytest
```

20 tests cover the happy paths, the safety behaviours (collision handling, dry-run, last-copy survival), and the failure modes (missing archive, invalid options). Everything runs against `tmp_path` sandboxes — the suite never touches real files.
