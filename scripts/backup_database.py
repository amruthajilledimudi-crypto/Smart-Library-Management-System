from pathlib import Path
from datetime import datetime
import shutil
src=Path('data/library.db')
if not src.exists(): raise SystemExit('Database does not exist yet. Start the application first.')
out=Path('data/backups');out.mkdir(parents=True,exist_ok=True)
dest=out/f'library-{datetime.now():%Y%m%d-%H%M%S}.db';shutil.copy2(src,dest);print(f'Backup created: {dest}')
