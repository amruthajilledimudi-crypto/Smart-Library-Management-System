from datetime import datetime, timedelta, timezone
from jose import jwt, JWTError
from passlib.context import CryptContext
from fastapi import Depends, HTTPException, status, Request
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session
from app.config import settings
from app.database import get_db
from app.models import User, RevokedToken

pwd = CryptContext(schemes=['bcrypt'], deprecated='auto')
oauth2 = OAuth2PasswordBearer(tokenUrl='/api/auth/login', auto_error=False)
def hash_password(value:str)->str: return pwd.hash(value)
def verify_password(value:str, hashed:str)->bool: return pwd.verify(value, hashed)
def create_token(user:User)->str:
    exp=datetime.now(timezone.utc)+timedelta(minutes=settings.access_token_minutes)
    import secrets
    return jwt.encode({'sub':str(user.id),'role':user.role,'jti':secrets.token_hex(24),'iat':datetime.now(timezone.utc),'exp':exp},settings.secret_key,algorithm='HS256')
def current_user(request:Request, token:str|None=Depends(oauth2), db:Session=Depends(get_db))->User:
    token = token or request.cookies.get('sl_access_token')
    error=HTTPException(status_code=401,detail='Invalid or expired session',headers={'WWW-Authenticate':'Bearer'})
    if not token: raise error
    try: data=jwt.decode(token,settings.secret_key,algorithms=['HS256']); uid=int(data['sub'])
    except (JWTError,ValueError,KeyError): raise error
    jti=data.get('jti')
    if jti and db.query(RevokedToken).filter_by(jti=jti).first(): raise error
    user=db.get(User,uid)
    if not user or user.status not in ('active',): raise error
    if user.password_changed_at and data.get('iat'):
        issued=datetime.fromtimestamp(int(data['iat']),timezone.utc).replace(tzinfo=None)
        if issued < user.password_changed_at: raise error
    return user
def admin_user(user:User=Depends(current_user))->User:
    if user.role!='admin': raise HTTPException(403,'Administrator access required')
    return user
def member_user(user:User=Depends(current_user))->User:
    if user.role!='user': raise HTTPException(403,'Member access required')
    return user
