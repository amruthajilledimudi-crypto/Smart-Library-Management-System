"""Reset local development data. This permanently removes the SQLite database."""
from pathlib import Path
root=Path(__file__).resolve().parents[1]
db=root/'data'/'library.db'
if not db.exists():
    print('No database exists; nothing to reset.')
else:
    print('WARNING: all local users, loans, books and settings will be deleted.')
    if input('Type RESET to continue: ')=='RESET':
        db.unlink(); print('Database removed. Restart the app to create a fresh seeded database.')
    else: print('Reset cancelled.')
