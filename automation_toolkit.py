#!/usr/bin/env python3
"""
Python Automation Toolkit
Collection of standalone automation scripts for common tasks.
"""

import os
import json
import shutil
import hashlib
import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Dict, Any, Optional
import subprocess
import zipfile
import csv

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class FileOrganizer:
    """Organize files by extension, date, or custom rules."""
    
    def __init__(self, source_dir: str, dest_dir: str):
        self.source_dir = Path(source_dir)
        self.dest_dir = Path(dest_dir)
    
    def organize_by_extension(self) -> Dict[str, int]:
        """Move files to folders based on extension."""
        stats = {}
        
        for file_path in self.source_dir.iterdir():
            if file_path.is_file():
                ext = file_path.suffix.lower() or 'no_extension'
                dest_folder = self.dest_dir / ext.replace('.', '')
                dest_folder.mkdir(parents=True, exist_ok=True)
                
                shutil.move(str(file_path), str(dest_folder / file_path.name))
                stats[ext] = stats.get(ext, 0) + 1
        
        logger.info(f"Organized {sum(stats.values())} files by extension")
        return stats
    
    def organize_by_date(self, date_format: str = '%Y-%m') -> Dict[str, int]:
        """Move files to folders based on modification date."""
        stats = {}
        
        for file_path in self.source_dir.iterdir():
            if file_path.is_file():
                mtime = datetime.fromtimestamp(file_path.stat().st_mtime)
                folder_name = mtime.strftime(date_format)
                dest_folder = self.dest_dir / folder_name
                dest_folder.mkdir(parents=True, exist_ok=True)
                
                shutil.move(str(file_path), str(dest_folder / file_path.name))
                stats[folder_name] = stats.get(folder_name, 0) + 1
        
        logger.info(f"Organized {sum(stats.values())} files by date")
        return stats
    
    def organize_by_rules(self, rules: Dict[str, List[str]]) -> Dict[str, int]:
        """Move files based on custom rules.
        
        Args:
            rules: Dict mapping destination folder to list of patterns
                   e.g., {'images': ['*.jpg', '*.png'], 'docs': ['*.pdf', '*.docx']}
        """
        stats = {}
        
        for dest_folder, patterns in rules.items():
            dest_path = self.dest_dir / dest_folder
            dest_path.mkdir(parents=True, exist_ok=True)
            
            for pattern in patterns:
                for file_path in self.source_dir.glob(pattern):
                    if file_path.is_file():
                        shutil.move(str(file_path), str(dest_path / file_path.name))
                        stats[dest_folder] = stats.get(dest_folder, 0) + 1
        
        logger.info(f"Organized {sum(stats.values())} files by rules")
        return stats


class DuplicateFinder:
    """Find and handle duplicate files."""
    
    def __init__(self, directory: str):
        self.directory = Path(directory)
        self.hash_cache: Dict[str, Path] = {}
    
    def calculate_hash(self, file_path: Path, block_size: int = 65536) -> str:
        """Calculate MD5 hash of a file."""
        hasher = hashlib.md5()
        
        with open(file_path, 'rb') as f:
            while chunk := f.read(block_size):
                hasher.update(chunk)
        
        return hasher.hexdigest()
    
    def find_duplicates(self) -> Dict[str, List[Path]]:
        """Find all duplicate files in directory."""
        duplicates: Dict[str, List[Path]] = {}
        
        for file_path in self.directory.rglob('*'):
            if file_path.is_file():
                try:
                    file_hash = self.calculate_hash(file_path)
                    
                    if file_hash in self.hash_cache:
                        if file_hash not in duplicates:
                            duplicates[file_hash] = [self.hash_cache[file_hash]]
                        duplicates[file_hash].append(file_path)
                    else:
                        self.hash_cache[file_hash] = file_path
                        
                except Exception as e:
                    logger.error(f"Error processing {file_path}: {e}")
        
        logger.info(f"Found {len(duplicates)} sets of duplicates")
        return duplicates
    
    def remove_duplicates(self, keep: str = 'first') -> int:
        """Remove duplicate files, keeping specified one."""
        duplicates = self.find_duplicates()
        removed_count = 0
        
        for file_hash, paths in duplicates.items():
            if keep == 'first':
                to_keep = paths[0]
                to_remove = paths[1:]
            elif keep == 'newest':
                paths_sorted = sorted(paths, key=lambda p: p.stat().st_mtime, reverse=True)
                to_keep = paths_sorted[0]
                to_remove = paths_sorted[1:]
            else:
                continue
            
            for path in to_remove:
                path.unlink()
                removed_count += 1
                logger.debug(f"Removed duplicate: {path}")
        
        logger.info(f"Removed {removed_count} duplicate files")
        return removed_count


class BackupManager:
    """Create and manage backups."""
    
    def __init__(self, source: str, backup_dir: str):
        self.source = Path(source)
        self.backup_dir = Path(backup_dir)
        self.backup_dir.mkdir(parents=True, exist_ok=True)
    
    def create_backup(self, name: Optional[str] = None) -> Path:
        """Create a timestamped backup archive."""
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        backup_name = name or f"backup_{timestamp}"
        backup_path = self.backup_dir / f"{backup_name}.zip"
        
        with zipfile.ZipFile(backup_path, 'w', zipfile.ZIP_DEFLATED) as zf:
            for file_path in self.source.rglob('*'):
                if file_path.is_file():
                    arcname = file_path.relative_to(self.source)
                    zf.write(file_path, arcname)
        
        logger.info(f"Created backup: {backup_path}")
        return backup_path
    
    def rotate_backups(self, keep_count: int = 5) -> List[Path]:
        """Remove old backups, keeping specified count."""
        backups = sorted(
            self.backup_dir.glob('*.zip'),
            key=lambda p: p.stat().st_mtime,
            reverse=True
        )
        
        removed = []
        for backup in backups[keep_count:]:
            backup.unlink()
            removed.append(backup)
            logger.debug(f"Removed old backup: {backup}")
        
        logger.info(f"Rotated backups, removed {len(removed)} old backups")
        return removed
    
    def restore_backup(self, backup_name: str, dest: str) -> None:
        """Restore from a backup archive."""
        backup_path = self.backup_dir / backup_name
        dest_path = Path(dest)
        
        if not backup_path.exists():
            raise FileNotFoundError(f"Backup not found: {backup_path}")
        
        dest_path.mkdir(parents=True, exist_ok=True)
        
        with zipfile.ZipFile(backup_path, 'r') as zf:
            zf.extractall(dest_path)
        
        logger.info(f"Restored backup to: {dest_path}")


class LogAnalyzer:
    """Analyze and parse log files."""
    
    def __init__(self, log_file: str):
        self.log_file = Path(log_file)
    
    def extract_errors(self, output_file: Optional[str] = None) -> List[str]:
        """Extract ERROR level log entries."""
        errors = []
        
        with open(self.log_file, 'r') as f:
            for line in f:
                if 'ERROR' in line.upper():
                    errors.append(line.strip())
        
        if output_file:
            with open(output_file, 'w') as f:
                f.write('\n'.join(errors))
            logger.info(f"Wrote {len(errors)} errors to {output_file}")
        
        return errors
    
    def count_by_level(self) -> Dict[str, int]:
        """Count log entries by level."""
        counts = {}
        
        with open(self.log_file, 'r') as f:
            for line in f:
                line_upper = line.upper()
                for level in ['DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL']:
                    if level in line_upper:
                        counts[level] = counts.get(level, 0) + 1
                        break
        
        return counts
    
    def find_patterns(self, pattern: str) -> List[str]:
        """Find entries matching a pattern."""
        import re
        
        matches = []
        regex = re.compile(pattern, re.IGNORECASE)
        
        with open(self.log_file, 'r') as f:
            for line in f:
                if regex.search(line):
                    matches.append(line.strip())
        
        return matches


class Scheduler:
    """Simple task scheduler for running scripts."""
    
    def __init__(self):
        self.tasks: List[Dict[str, Any]] = []
    
    def add_task(
        self,
        name: str,
        command: str,
        schedule: str = 'daily',
        time: str = '09:00'
    ) -> None:
        """Add a scheduled task."""
        self.tasks.append({
            'name': name,
            'command': command,
            'schedule': schedule,
            'time': time,
            'last_run': None
        })
    
    def get_next_run(self, task: Dict[str, Any]) -> datetime:
        """Calculate next run time for a task."""
        now = datetime.now()
        hour, minute = map(int, task['time'].split(':'))
        
        next_run = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        
        if next_run <= now:
            if task['schedule'] == 'daily':
                next_run += timedelta(days=1)
            elif task['schedule'] == 'hourly':
                next_run += timedelta(hours=1)
        
        return next_run
    
    def save_config(self, config_file: str) -> None:
        """Save tasks to config file."""
        with open(config_file, 'w') as f:
            json.dump(self.tasks, f, indent=2, default=str)
    
    def load_config(self, config_file: str) -> None:
        """Load tasks from config file."""
        with open(config_file, 'r') as f:
            self.tasks = json.load(f)


class WebhookSender:
    """Send automated webhook notifications."""
    
    def __init__(self, webhook_url: str):
        self.webhook_url = webhook_url
    
    def send_slack_message(
        self,
        text: str,
        channel: Optional[str] = None,
        username: str = 'Automation Bot'
    ) -> Dict[str, Any]:
        """Send message to Slack webhook."""
        import requests
        
        payload = {
            'text': text,
            'username': username
        }
        
        if channel:
            payload['channel'] = channel
        
        response = requests.post(self.webhook_url, json=payload)
        response.raise_for_status()
        
        return response.json()
    
    def send_discord_message(
        self,
        content: str,
        username: str = 'Automation Bot'
    ) -> Dict[str, Any]:
        """Send message to Discord webhook."""
        import requests
        
        payload = {
            'content': content,
            'username': username
        }
        
        response = requests.post(self.webhook_url, json=payload)
        response.raise_for_status()
        
        return response.json()


if __name__ == '__main__':
    # Example usage
    import argparse
    
    parser = argparse.ArgumentParser(description='Python Automation Toolkit')
    subparsers = parser.add_subparsers(dest='command', help='Available commands')
    
    # File organizer command
    organize_parser = subparsers.add_parser('organize', help='Organize files')
    organize_parser.add_argument('source', help='Source directory')
    organize_parser.add_argument('dest', help='Destination directory')
    organize_parser.add_argument('--by', choices=['extension', 'date'], default='extension')
    
    # Duplicate finder command
    dup_parser = subparsers.add_parser('duplicates', help='Find duplicates')
    dup_parser.add_argument('directory', help='Directory to scan')
    dup_parser.add_argument('--remove', action='store_true', help='Remove duplicates')
    
    # Backup command
    backup_parser = subparsers.add_parser('backup', help='Create backup')
    backup_parser.add_argument('source', help='Source directory')
    backup_parser.add_argument('dest', help='Backup directory')
    
    args = parser.parse_args()
    
    if args.command == 'organize':
        organizer = FileOrganizer(args.source, args.dest)
        if args.by == 'extension':
            organizer.organize_by_extension()
        else:
            organizer.organize_by_date()
    
    elif args.command == 'duplicates':
        finder = DuplicateFinder(args.directory)
        if args.remove:
            finder.remove_duplicates()
        else:
            finder.find_duplicates()
    
    elif args.command == 'backup':
        backup_mgr = BackupManager(args.source, args.dest)
        backup_mgr.create_backup()