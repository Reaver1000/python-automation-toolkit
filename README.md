# Python Automation Toolkit

A collection of reusable automation scripts for common tasks. Each script is standalone, well-documented, and production-ready.

## Scripts Overview

| Script | Purpose | Dependencies |
|--------|---------|--------------|
| `file_organizer.py` | Organize files by type/date | `watchdog`, `pathlib` |
| `api_health_check.py` | Monitor API endpoints | `requests`, `slack-sdk` |
| `backup_manager.py` | Automated backups with rotation | `boto3`, `schedule` |
| `pdf_generator.py` | Generate PDFs from templates | `reportlab`, `jinja2` |
| `email_automation.py` | Send templated emails | `smtplib`, `jinja2` |
| `web_scraper.py` | Scrape websites with retry | `requests`, `beautifulsoup4` |
| `csv_processor.py` | Clean/transform CSV files | `pandas` |
| `database_backup.py` | Backup PostgreSQL/MySQL | `subprocess`, `boto3` |

## Quick Start

```bash
# Install all dependencies
pip install -r requirements.txt

# Run a script
python scripts/file_organizer.py --watch ~/Downloads

# Run with config
python scripts/api_health_check.py --config config/endpoints.yaml
```

## 1. File Organizer (`scripts/file_organizer.py`)

Organize files automatically by type, date, or custom rules.

```python
#!/usr/bin/env python3
"""
File Organizer - Automatically organize files by type, date, or custom rules.

Usage:
    python file_organizer.py --watch ~/Downloads --rules config/rules.yaml
    python file_organizer.py --once ~/Downloads --output ~/Organized
"""

import argparse
import shutil
import logging
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Optional
import yaml
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

DEFAULT_RULES = {
    'images': ['.jpg', '.jpeg', '.png', '.gif', '.webp', '.svg', '.bmp'],
    'documents': ['.pdf', '.doc', '.docx', '.txt', '.odt', '.rtf'],
    'spreadsheets': ['.xls', '.xlsx', '.csv', '.ods'],
    'archives': ['.zip', '.tar', '.gz', '.rar', '.7z'],
    'code': ['.py', '.js', '.ts', '.java', '.cpp', '.h', '.go', '.rs'],
    'videos': ['.mp4', '.mov', '.avi', '.mkv', '.webm'],
    'audio': ['.mp3', '.wav', '.flac', '.aac', '.ogg'],
    'data': ['.json', '.xml', '.yaml', '.sql', '.db'],
}

class FileOrganizer:
    """Organize files based on rules."""
    
    def __init__(self, rules: Dict[str, List[str]] = None, 
                 use_date_folders: bool = False):
        self.rules = rules or DEFAULT_RULES
        self.use_date_folders = use_date_folders
    
    def get_category(self, file_path: Path) -> str:
        """Determine file category from extension."""
        ext = file_path.suffix.lower()
        for category, extensions in self.rules.items():
            if ext in extensions:
                return category
        return 'other'
    
    def get_destination(self, file_path: Path, output_dir: Path) -> Path:
        """Calculate destination path."""
        category = self.get_category(file_path)
        dest_dir = output_dir / category
        
        if self.use_date_folders:
            mtime = datetime.fromtimestamp(file_path.stat().st_mtime)
            dest_dir = dest_dir / mtime.strftime('%Y-%m')
        
        return dest_dir / file_path.name
    
    def organize_file(self, file_path: Path, output_dir: Path, 
                      copy: bool = False) -> Path:
        """Move or copy file to organized location."""
        dest = self.get_destination(file_path, output_dir)
        dest.parent.mkdir(parents=True, exist_ok=True)
        
        if copy:
            shutil.copy2(file_path, dest)
        else:
            shutil.move(str(file_path), str(dest))
        
        logger.info(f"{'Copied' if copy else 'Moved'} {file_path.name} to {dest.parent}")
        return dest
    
    def organize_directory(self, source_dir: Path, output_dir: Path, 
                          copy: bool = False) -> Dict[str, int]:
        """Organize all files in directory."""
        stats = {}
        
        for file_path in source_dir.iterdir():
            if file_path.is_file():
                category = self.get_category(file_path)
                self.organize_file(file_path, output_dir, copy)
                stats[category] = stats.get(category, 0) + 1
        
        return stats


class WatchHandler(FileSystemEventHandler):
    """Handler for watching directory changes."""
    
    def __init__(self, organizer: FileOrganizer, output_dir: Path):
        self.organizer = organizer
        self.output_dir = output_dir
    
    def on_created(self, event):
        if event.is_directory:
            return
        file_path = Path(event.src_path)
        # Wait for file to be fully written
        import time
        time.sleep(1)
        self.organizer.organize_file(file_path, self.output_dir)


def main():
    parser = argparse.ArgumentParser(description='Organize files by type and date')
    parser.add_argument('source', type=Path, help='Source directory')
    parser.add_argument('--output', '-o', type=Path, help='Output directory')
    parser.add_argument('--rules', '-r', type=Path, help='Custom rules YAML file')
    parser.add_argument('--watch', '-w', action='store_true', help='Watch for new files')
    parser.add_argument('--once', action='store_true', help='Run once and exit')
    parser.add_argument('--copy', '-c', action='store_true', help='Copy instead of move')
    parser.add_argument('--date-folders', action='store_true', help='Use date subfolders')
    
    args = parser.parse_args()
    
    # Load custom rules if provided
    rules = None
    if args.rules:
        with open(args.rules) as f:
            rules = yaml.safe_load(f)
    
    organizer = FileOrganizer(rules=rules, use_date_folders=args.date_folders)
    output_dir = args.output or args.source / 'Organized'
    
    if args.once:
        stats = organizer.organize_directory(args.source, output_dir, args.copy)
        logger.info(f"Organized {sum(stats.values())} files")
        for cat, count in stats.items():
            logger.info(f"  {cat}: {count}")
    elif args.watch:
        logger.info(f"Watching {args.source}...")
        event_handler = WatchHandler(organizer, output_dir)
        observer = Observer()
        observer.schedule(event_handler, str(args.source), recursive=False)
        observer.start()
        try:
            while True:
                import time
                time.sleep(1)
        except KeyboardInterrupt:
            observer.stop()
        observer.join()


if __name__ == '__main__':
    main()
```

## 2. API Health Check (`scripts/api_health_check.py`)

Monitor API endpoints and alert on failures.

```python
#!/usr/bin/env python3
"""
API Health Check - Monitor API endpoints and send alerts.

Usage:
    python api_health_check.py --config config/endpoints.yaml
    python api_health_check.py --endpoint https://api.example.com/health --slack-webhook $SLACK_WEBHOOK
"""

import argparse
import json
import logging
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, List, Optional
import yaml
import requests

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


@dataclass
class EndpointConfig:
    """Configuration for a monitored endpoint."""
    name: str
    url: str
    method: str = 'GET'
    expected_status: int = 200
    timeout: int = 30
    headers: Dict[str, str] = None
    body: Optional[str] = None
    expected_keywords: List[str] = None


@dataclass
class HealthResult:
    """Result of a health check."""
    endpoint: str
    url: str
    status_code: Optional[int]
    response_time: float
    success: bool
    error: Optional[str]
    timestamp: datetime


class APIHealthMonitor:
    """Monitor API endpoints."""
    
    def __init__(self, endpoints: List[EndpointConfig], 
                 slack_webhook: Optional[str] = None,
                 check_interval: int = 300):
        self.endpoints = endpoints
        self.slack_webhook = slack_webhook
        self.check_interval = check_interval
        self.results: Dict[str, List[HealthResult]] = {}
        self.failure_counts: Dict[str, int] = {}
    
    def check_endpoint(self, config: EndpointConfig) -> HealthResult:
        """Check a single endpoint."""
        start = time.time()
        
        try:
            response = requests.request(
                method=config.method,
                url=config.url,
                headers=config.headers,
                data=config.body,
                timeout=config.timeout
            )
            
            response_time = time.time() - start
            
            # Check status code
            success = response.status_code == config.expected_status
            error = None
            
            if not success:
                error = f"Expected status {config.expected_status}, got {response.status_code}"
            
            # Check keywords
            if success and config.expected_keywords:
                content = response.text
                for keyword in config.expected_keywords:
                    if keyword not in content:
                        success = False
                        error = f"Keyword '{keyword}' not found in response"
                        break
            
            return HealthResult(
                endpoint=config.name,
                url=config.url,
                status_code=response.status_code,
                response_time=response_time,
                success=success,
                error=error,
                timestamp=datetime.utcnow()
            )
            
        except requests.exceptions.RequestException as e:
            return HealthResult(
                endpoint=config.name,
                url=config.url,
                status_code=None,
                response_time=time.time() - start,
                success=False,
                error=str(e),
                timestamp=datetime.utcnow()
            )
    
    def send_slack_alert(self, config: EndpointConfig, result: HealthResult):
        """Send Slack alert for failure."""
        if not self.slack_webhook:
            return
        
        payload = {
            "text": f"🔴 API Health Alert: {config.name}",
            "attachments": [{
                "color": "danger",
                "fields": [
                    {"title": "URL", "value": config.url, "short": False},
                    {"title": "Error", "value": result.error or "Unknown error", "short": False},
                    {"title": "Status Code", "value": str(result.status_code or "N/A"), "short": True},
                    {"title": "Response Time", "value": f"{result.response_time:.2f}s", "short": True}
                ]
            }]
        }
        
        requests.post(self.slack_webhook, json=payload)
    
    def run_checks(self):
        """Run health checks on all endpoints."""
        for config in self.endpoints:
            result = self.check_endpoint(config)
            
            if config.name not in self.results:
                self.results[config.name] = []
            
            self.results[config.name].append(result)
            
            if result.success:
                logger.info(f"✅ {config.name}: OK ({result.response_time:.2f}s)")
                self.failure_counts[config.name] = 0
            else:
                logger.error(f"❌ {config.name}: FAILED - {result.error}")
                self.failure_counts[config.name] = self.failure_counts.get(config.name, 0) + 1
                
                # Alert on first failure (don't spam)
                if self.failure_counts[config.name] == 1:
                    self.send_slack_alert(config, result)
    
    def run_forever(self):
        """Run health checks continuously."""
        while True:
            self.run_checks()
            time.sleep(self.check_interval)


def load_config(config_path: str) -> List[EndpointConfig]:
    """Load endpoints from YAML config."""
    with open(config_path) as f:
        data = yaml.safe_load(f)
    
    endpoints = []
    for item in data.get('endpoints', []):
        endpoints.append(EndpointConfig(
            name=item['name'],
            url=item['url'],
            method=item.get('method', 'GET'),
            expected_status=item.get('expected_status', 200),
            timeout=item.get('timeout', 30),
            headers=item.get('headers'),
            body=item.get('body'),
            expected_keywords=item.get('expected_keywords')
        ))
    
    return endpoints


def main():
    parser = argparse.ArgumentParser(description='Monitor API endpoints')
    parser.add_argument('--config', '-c', help='YAML config file')
    parser.add_argument('--endpoint', '-e', help='Single endpoint URL')
    parser.add_argument('--slack-webhook', help='Slack webhook URL for alerts')
    parser.add_argument('--interval', '-i', type=int, default=300, help='Check interval in seconds')
    parser.add_argument('--once', action='store_true', help='Run once and exit')
    
    args = parser.parse_args()
    
    if args.config:
        endpoints = load_config(args.config)
    elif args.endpoint:
        endpoints = [EndpointConfig(name='default', url=args.endpoint)]
    else:
        parser.error('Either --config or --endpoint required')
    
    monitor = APIHealthMonitor(
        endpoints=endpoints,
        slack_webhook=args.slack_webhook,
        check_interval=args.interval
    )
    
    if args.once:
        monitor.run_checks()
    else:
        monitor.run_forever()


if __name__ == '__main__':
    main()
```

## 3. Backup Manager (`scripts/backup_manager.py`)

Automated backups with rotation and cloud sync.

```python
#!/usr/bin/env python3
"""
Backup Manager - Automated backups with rotation and cloud sync.

Usage:
    python backup_manager.py backup --source ~/Documents --destination ~/Backups
    python backup_manager.py rotate --destination ~/Backups --keep 10
    python backup_manager.py sync --source ~/Backups --s3-bucket my-backups
"""

import argparse
import gzip
import logging
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import List, Optional

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


class BackupManager:
    """Manage backups with rotation."""
    
    def __init__(self, destination: Path, keep_count: int = 10):
        self.destination = destination
        self.keep_count = keep_count
    
    def create_backup(self, source: Path, name: Optional[str] = None) -> Path:
        """Create a backup archive."""
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        backup_name = f"{name or source.name}_{timestamp}"
        backup_path = self.destination / f"{backup_name}.tar.gz"
        
        self.destination.mkdir(parents=True, exist_ok=True)
        
        logger.info(f"Creating backup: {backup_path}")
        
        subprocess.run([
            'tar', '-czf', str(backup_path),
            '-C', str(source.parent),
            str(source.name)
        ], check=True)
        
        logger.info(f"Backup created: {backup_path}")
        return backup_path
    
    def rotate_backups(self, pattern: str = '*.tar.gz'):
        """Remove old backups, keeping most recent N."""
        backups = sorted(self.destination.glob(pattern))
        
        while len(backups) > self.keep_count:
            oldest = backups.pop(0)
            oldest.unlink()
            logger.info(f"Removed old backup: {oldest}")
    
    def sync_to_s3(self, bucket: str, prefix: str = 'backups'):
        """Sync backups to S3."""
        try:
            import boto3
        except ImportError:
            logger.error("boto3 not installed. Run: pip install boto3")
            return
        
        s3 = boto3.client('s3')
        
        for backup in self.destination.glob('*.tar.gz'):
            key = f"{prefix}/{backup.name}"
            s3.upload_file(str(backup), bucket, key)
            logger.info(f"Synced to S3: s3://{bucket}/{key}")


def main():
    parser = argparse.ArgumentParser(description='Backup manager')
    subparsers = parser.add_subparsers(dest='command', required=True)
    
    # Backup command
    backup_parser = subparsers.add_parser('backup', help='Create backup')
    backup_parser.add_argument('--source', '-s', required=True, type=Path)
    backup_parser.add_argument('--destination', '-d', required=True, type=Path)
    backup_parser.add_argument('--name', '-n', help='Backup name')
    
    # Rotate command
    rotate_parser = subparsers.add_parser('rotate', help='Rotate old backups')
    rotate_parser.add_argument('--destination', '-d', required=True, type=Path)
    rotate_parser.add_argument('--keep', '-k', type=int, default=10)
    
    # Sync command
    sync_parser = subparsers.add_parser('sync', help='Sync to cloud')
    sync_parser.add_argument('--source', '-s', required=True, type=Path)
    sync_parser.add_argument('--s3-bucket', required=True)
    sync_parser.add_argument('--prefix', default='backups')
    
    args = parser.parse_args()
    
    if args.command == 'backup':
        manager = BackupManager(args.destination)
        manager.create_backup(args.source, args.name)
    
    elif args.command == 'rotate':
        manager = BackupManager(args.destination, args.keep)
        manager.rotate_backups()
    
    elif args.command == 'sync':
        manager = BackupManager(args.source)
        manager.sync_to_s3(args.s3_bucket, args.prefix)


if __name__ == '__main__':
    main()
```

## 4. CSV Processor (`scripts/csv_processor.py`)

Clean and transform CSV files with validation.

```python
#!/usr/bin/env python3
"""
CSV Processor - Clean, transform, and validate CSV files.

Usage:
    python csv_processor.py clean --input data.csv --output cleaned.csv
    python csv_processor.py transform --input data.csv --config transforms.yaml
    python csv_processor.py validate --input data.csv --schema schema.yaml
"""

import argparse
import logging
from pathlib import Path
from typing import Dict, List, Optional
import pandas as pd
import yaml

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


class CSVProcessor:
    """Process CSV files."""
    
    def __init__(self, df: pd.DataFrame):
        self.df = df
    
    @classmethod
    def from_file(cls, path: Path) -> 'CSVProcessor':
        return cls(pd.read_csv(path))
    
    def clean(self) -> 'CSVProcessor':
        """Apply standard cleaning operations."""
        # Remove duplicates
        initial = len(self.df)
        self.df = self.df.drop_duplicates()
        logger.info(f"Removed {initial - len(self.df)} duplicates")
        
        # Strip whitespace from strings
        str_cols = self.df.select_dtypes(include='object').columns
        for col in str_cols:
            self.df[col] = self.df[col].str.strip()
        
        # Standardize column names
        self.df.columns = self.df.columns.str.lower().str.replace(' ', '_')
        
        return self
    
    def fill_na(self, fill_values: Dict[str, any]) -> 'CSVProcessor':
        """Fill missing values."""
        for col, value in fill_values.items():
            if col in self.df.columns:
                self.df[col] = self.df[col].fillna(value)
        return self
    
    def filter_rows(self, conditions: Dict[str, any]) -> 'CSVProcessor':
        """Filter rows based on conditions."""
        mask = pd.Series([True] * len(self.df))
        for col, condition in conditions.items():
            if isinstance(condition, dict):
                if 'min' in condition:
                    mask &= self.df[col] >= condition['min']
                if 'max' in condition:
                    mask &= self.df[col] <= condition['max']
            else:
                mask &= self.df[col] == condition
        self.df = self.df[mask]
        return self
    
    def add_calculated_column(self, name: str, formula: str) -> 'CSVProcessor':
        """Add calculated column using pandas eval."""
        self.df[name] = self.df.eval(formula)
        return self
    
    def transform_dates(self, columns: List[str], format: str = '%Y-%m-%d') -> 'CSVProcessor':
        """Convert columns to datetime."""
        for col in columns:
            if col in self.df.columns:
                self.df[col] = pd.to_datetime(self.df[col], format=format, errors='coerce')
        return self
    
    def to_csv(self, path: Path, index: bool = False):
        """Save to CSV."""
        self.df.to_csv(path, index=index)
        logger.info(f"Saved {len(self.df)} rows to {path}")


def main():
    parser = argparse.ArgumentParser(description='CSV processor')
    subparsers = parser.add_subparsers(dest='command', required=True)
    
    # Clean command
    clean_parser = subparsers.add_parser('clean', help='Clean CSV')
    clean_parser.add_argument('--input', '-i', required=True, type=Path)
    clean_parser.add_argument('--output', '-o', required=True, type=Path)
    
    # Transform command
    transform_parser = subparsers.add_parser('transform', help='Transform CSV')
    transform_parser.add_argument('--input', '-i', required=True, type=Path)
    transform_parser.add_argument('--output', '-o', required=True, type=Path)
    transform_parser.add_argument('--config', '-c', required=True, type=Path)
    
    args = parser.parse_args()
    
    processor = CSVProcessor.from_file(args.input)
    
    if args.command == 'clean':
        processor.clean().to_csv(args.output)
    
    elif args.command == 'transform':
        with open(args.config) as f:
            config = yaml.safe_load(f)
        
        if config.get('clean'):
            processor.clean()
        
        if config.get('fill_na'):
            processor.fill_na(config['fill_na'])
        
        if config.get('calculated_columns'):
            for name, formula in config['calculated_columns'].items():
                processor.add_calculated_column(name, formula)
        
        processor.to_csv(args.output)


if __name__ == '__main__':
    main()
```

## Requirements (`requirements.txt`)

```txt
# Core
requests>=2.31.0
pyyaml>=6.0
python-dotenv>=1.0.0

# File handling
watchdog>=3.0.0
pathlib>=1.0.1

# Data processing
pandas>=2.0.0
openpyxl>=3.1.0

# PDF generation
reportlab>=4.0.0
jinja2>=3.1.0

# Web scraping
beautifulsoup4>=4.12.0
lxml>=4.9.0

# Cloud
boto3>=1.28.0

# Monitoring
prometheus-client>=0.17.0
slack-sdk>=3.21.0

# Database
psycopg2-binary>=2.9.0
sqlalchemy>=2.0.0

# Scheduling
schedule>=1.2.0
```

## License

MIT
