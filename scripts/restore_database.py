"""Restore a SQLite backup after creating a safety copy of the current database."""
from pathlib import Path
from datetime import datetime
import shutil

root=Path(__file__).resolve().parents[1]
db=root/'data'/'library.db'
backup_dir=root/'data'/'backups'
backup_dir.mkdir(parents=True,exist_ok=True)
source=Path(input('Path to backup .db file: ').strip().strip('"')).expanduser()
if not source.is_file() or source.suffix.lower()!='.db':
    raise SystemExit('A valid .db backup file is required.')
confirm=input(f'Restore {source} over {db}? Type RESTORE to continue: ')
if confirm!='RESTORE':
    raise SystemExit('Restore cancelled.')
if db.exists():
    safety=backup_dir/f'pre-restore-{datetime.now():%Y%m%d-%H%M%S}.db'
    shutil.copy2(db,safety)
    print(f'Current database saved to {safety}')
shutil.copy2(source,db)
print('Database restored. Restart the application.')
