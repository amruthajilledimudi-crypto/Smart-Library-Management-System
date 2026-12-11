# Local reset checklist

Use this only when you intentionally want to erase the local demonstration database.

1. Stop the running Uvicorn server in the terminal (`Ctrl+C`).
2. Create a backup first: `python scripts/backup_database.py`.
3. Confirm the backup exists in `data/backups/`.
4. Run `python scripts/reset_database.py`.
5. Type `RESET` only if you really want to delete `data/library.db`.
6. Start the app again with `python run.py`; the database, admin account, sample categories, books and physical copies are seeded again.
7. Change the development administrator password and approve newly registered members.

The reset script does not delete backup files, uploaded cover images or log files. Remove those manually only if you also intend to clear those assets.
