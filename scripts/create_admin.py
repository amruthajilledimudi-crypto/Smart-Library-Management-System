import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.database import Base,engine,SessionLocal
from app.models import User
from app.security import hash_password
Base.metadata.create_all(engine)
email=input('Admin email: ').strip().lower(); name=input('Admin name: ').strip(); password=input('Admin password (min 12 chars): ')
if len(password)<12: raise SystemExit('Password must be at least 12 characters')
db=SessionLocal()
try:
 if db.query(User).filter_by(email=email).first(): raise SystemExit('Email already exists')
 db.add(User(name=name,email=email,password_hash=hash_password(password),role='admin',status='active'));db.commit();print('Administrator created.')
finally: db.close()
