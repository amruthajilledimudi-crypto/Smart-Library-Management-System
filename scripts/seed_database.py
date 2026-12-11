"""Create the schema and insert the standard local sample data."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.main import seed
seed()
print('Database seed routine completed. Existing records are preserved.')
