import logging, os, csv, io, uuid
from datetime import date, datetime, timedelta
from pathlib import Path
from fastapi import FastAPI, Depends, HTTPException, UploadFile, File, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse, FileResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, EmailStr, Field, field_validator
from urllib.parse import urlparse
from sqlalchemy.orm import Session
from sqlalchemy import func, or_
from app.database import Base, engine, get_db, SessionLocal
from app.models import *
from app.security import hash_password, verify_password, create_token, current_user, admin_user, member_user, oauth2
from app.config import settings

ROOT=Path(__file__).resolve().parent
(ROOT/'static/uploads').mkdir(parents=True,exist_ok=True)
Path('data').mkdir(exist_ok=True); Path('logs').mkdir(exist_ok=True)
logging.basicConfig(filename='logs/smart_library.log',level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s')
log=logging.getLogger('smart_library')
app=FastAPI(title='Smart Library API',version='1.0.0',description='Premium Library Management System')
app.mount('/static',StaticFiles(directory=str(ROOT/'static')),name='static')
templates=Jinja2Templates(directory=str(ROOT/'templates'))
Base.metadata.create_all(bind=engine)
# Lightweight SQLite forward migration for projects created by earlier ZIP builds.
from sqlalchemy import inspect as sa_inspect
with engine.begin() as _conn:
    _tables=sa_inspect(engine).get_table_names()
    if 'users' in _tables and 'password_changed_at' not in [c['name'] for c in sa_inspect(engine).get_columns('users')]: _conn.exec_driver_sql("ALTER TABLE users ADD COLUMN password_changed_at DATETIME")
    if 'books' in _tables and 'genre' not in [c['name'] for c in sa_inspect(engine).get_columns('books')]: _conn.exec_driver_sql("ALTER TABLE books ADD COLUMN genre VARCHAR(100) NOT NULL DEFAULT ''")
    if 'categories' in _tables and 'parent_id' not in [c['name'] for c in sa_inspect(engine).get_columns('categories')]: _conn.exec_driver_sql("ALTER TABLE categories ADD COLUMN parent_id INTEGER REFERENCES categories(id)")
    if 'loans' in _tables:
        _loan_cols=[c['name'] for c in sa_inspect(engine).get_columns('loans')]
        if 'extension_requested' not in _loan_cols: _conn.exec_driver_sql("ALTER TABLE loans ADD COLUMN extension_requested BOOLEAN NOT NULL DEFAULT 0")
        if 'extension_count' not in _loan_cols: _conn.exec_driver_sql("ALTER TABLE loans ADD COLUMN extension_count INTEGER NOT NULL DEFAULT 0")

class RegisterIn(BaseModel): name:str=Field(min_length=2,max_length=120); email:EmailStr; password:str=Field(min_length=8); phone:str=''
class LoginIn(BaseModel): email:EmailStr; password:str
class BookIn(BaseModel):
 title:str=Field(min_length=1,max_length=220); author:str=Field(min_length=1,max_length=160); isbn:str=Field(min_length=8,max_length=30); publisher:str=''; year:int=Field(default=2024,ge=1000,le=2100); description:str=''; price:float=Field(default=0,ge=0); purchase_url:str=''; category_id:int|None=None; genre:str=''; copies:int=Field(default=1,ge=0,le=500); featured:bool=False
 @field_validator('purchase_url')
 @classmethod
 def validate_purchase_url(cls,value):
  if value and urlparse(value).scheme not in ('http','https'): raise ValueError('Purchase URL must use http or https')
  return value
class CategoryIn(BaseModel): name:str; description:str=''; parent_id:int|None=None
class ReviewIn(BaseModel): rating:int=Field(ge=1,le=5); body:str=''
class GoalIn(BaseModel): year:int; target:int=Field(ge=1,le=500)
class FineAction(BaseModel): reason:str=''; paid:bool=False
class AnnouncementIn(BaseModel): title:str; message:str
class ProfileIn(BaseModel): name:str; phone:str=''; email:EmailStr|None=None
class PasswordIn(BaseModel): current_password:str; new_password:str=Field(min_length=8)

def notify(db,user_id,title,message):
 pref=db.query(UserPreference).filter_by(user_id=user_id).first() if 'UserPreference' in globals() else None
 if not pref or pref.in_app_notifications:
  db.add(Notification(user_id=user_id,title=title,message=message))
 if pref and pref.email_notifications and settings.smtp_host and settings.smtp_from_email:
  try:
   import smtplib
   from email.message import EmailMessage
   recipient=db.get(User,user_id)
   if recipient:
    mail=EmailMessage(); mail['Subject']=title; mail['From']=settings.smtp_from_email; mail['To']=recipient.email; mail.set_content(message)
    with smtplib.SMTP(settings.smtp_host,settings.smtp_port,timeout=8) as server:
     if settings.smtp_use_tls: server.starttls()
     if settings.smtp_username: server.login(settings.smtp_username,settings.smtp_password)
     server.send_message(mail)
  except Exception: log.exception('Email notification delivery failed for user %s',user_id)
def audit(db,actor,action,detail=''):
 db.add(AuditLog(actor_id=actor.id if actor else None,action=action,detail=detail)); log.info('%s actor=%s %s',action,actor.id if actor else 'system',detail)
def available_count(book): return sum(1 for c in book.copies if c.status=='available')
def page(request,name,**ctx):
 db=SessionLocal()
 try: info={x.key:x.value for x in db.query(Setting).filter(Setting.key.in_(['library_address','library_phone','library_email','opening_hours'])).all()}
 finally: db.close()
 return templates.TemplateResponse(request=request,name=name,context={'library_name':settings.library_name,'library_address':info.get('library_address',''),'library_phone':info.get('library_phone',''),'library_email':info.get('library_email',''),'opening_hours':info.get('opening_hours',''),'current_year':date.today().year,**ctx})

@app.get('/health')
def health(): return {'status':'ok','service':'Smart Library'}
@app.post('/api/auth/register')
def register(data:RegisterIn,db:Session=Depends(get_db)):
 if db.query(User).filter(func.lower(User.email)==data.email.lower()).first(): raise HTTPException(409,'Email already registered')
 user=User(name=data.name,email=data.email.lower(),password_hash=hash_password(data.password),phone=data.phone,status='pending',role='user')
 db.add(user); db.commit(); db.refresh(user); log.info('Registration pending: %s',user.email)
 return {'message':'Registration submitted. Wait for administrator approval.'}
@app.post('/api/auth/login')
def login(data:LoginIn,response:Response,db:Session=Depends(get_db)):
 cutoff=datetime.utcnow()-timedelta(minutes=15)
 attempts=db.query(LoginAttempt).filter(func.lower(LoginAttempt.email)==data.email.lower(),LoginAttempt.attempted_at>=cutoff,LoginAttempt.succeeded==False).count()
 if attempts>=5: raise HTTPException(429,'Too many login attempts. Try again in 15 minutes.')
 user=db.query(User).filter(func.lower(User.email)==data.email.lower()).first()
 if not user or not verify_password(data.password,user.password_hash):
  db.add(LoginAttempt(email=data.email.lower(),succeeded=False)); db.commit(); raise HTTPException(401,'Incorrect email or password')
 db.add(LoginAttempt(email=data.email.lower(),succeeded=True)); db.commit()
 if user.status!='active': raise HTTPException(403,'Your account is pending approval or has been disabled')
 token=create_token(user); response.set_cookie('sl_access_token',token,httponly=True,secure=settings.cookie_secure,samesite='lax',max_age=settings.access_token_minutes*60,path='/'); return {'access_token':token,'token_type':'bearer','role':user.role,'name':user.name}
@app.get('/api/auth/me')
def me(user:User=Depends(current_user)): return {'id':user.id,'name':user.name,'email':user.email,'role':user.role,'status':user.status}
@app.post('/api/auth/logout')
def logout(request:Request,response:Response,token:str|None=Depends(oauth2),user:User=Depends(current_user),db:Session=Depends(get_db)):
 token=token or request.cookies.get('sl_access_token')
 try:
  payload=jose_jwt.decode(token,settings.secret_key,algorithms=['HS256']); jti=payload.get('jti')
  if jti and not db.query(RevokedToken).filter_by(jti=jti).first(): db.add(RevokedToken(jti=jti,expires_at=datetime.fromtimestamp(payload['exp']))); db.commit()
 except Exception: pass
 response.delete_cookie('sl_access_token',path='/')
 return {'message':'Session revoked. You are logged out.'}

@app.get('/',response_class=HTMLResponse)
def home(request:Request,db:Session=Depends(get_db)):
 books=db.query(Book).filter(Book.active==True).order_by(Book.featured.desc(),Book.id.desc()).limit(8).all()
 return page(request,'home.html',books=books)
@app.get('/about',response_class=HTMLResponse)
def about(request:Request): return page(request,'about.html')
@app.get('/contact',response_class=HTMLResponse)
def contact(request:Request): return page(request,'contact.html')
@app.get('/admin/login',response_class=HTMLResponse)
def admin_login(request:Request): return page(request,'login.html',portal='admin')
@app.get('/user/login',response_class=HTMLResponse)
def user_login(request:Request): return page(request,'login.html',portal='user')
@app.get('/register',response_class=HTMLResponse)
def register_page(request:Request): return page(request,'register.html')
@app.get('/books',response_class=HTMLResponse)
def explore(request:Request,q:str='',category:int|None=None,genre:str='',sort:str='newest',available:bool=False,db:Session=Depends(get_db)):
 query=db.query(Book).filter(Book.active==True)
 if q: query=query.filter(or_(Book.title.ilike(f'%{q}%'),Book.author.ilike(f'%{q}%'),Book.isbn.ilike(f'%{q}%')))
 if category: query=query.filter(Book.category_id==category)
 if genre: query=query.filter(Book.genre.ilike(f'%{genre}%'))
 if sort=='title': query=query.order_by(Book.title)
 elif sort=='popular': query=query.outerjoin(BookCopy,BookCopy.book_id==Book.id).outerjoin(Loan,Loan.copy_id==BookCopy.id).group_by(Book.id).order_by(func.count(Loan.id).desc())
 else: query=query.order_by(Book.id.desc())
 books=query.all()
 if available: books=[b for b in books if available_count(b)>0]
 return page(request,'books.html',books=books,categories=db.query(Category).all(),q=q,category=category,genre=genre,sort=sort,available=available)
@app.get('/books/{book_id}',response_class=HTMLResponse)
def book_detail(request:Request,book_id:int,db:Session=Depends(get_db)):
 book=db.get(Book,book_id)
 if not book or not book.active: raise HTTPException(404,'Book not found')
 reviews=db.query(Review).filter(Review.book_id==book_id).order_by(Review.created_at.desc()).all()
 avg=db.query(func.avg(Review.rating)).filter(Review.book_id==book_id).scalar() or 0
 return page(request,'book_detail.html',book=book,available=available_count(book),reviews=reviews,average=round(avg,1))
@app.get('/api/books')
def list_books(q:str='',category:int|None=None,genre:str='',available:bool=False,sort:str='newest',db:Session=Depends(get_db)):
 query=db.query(Book).filter(Book.active==True)
 if q: query=query.filter(or_(Book.title.ilike(f'%{q}%'),Book.author.ilike(f'%{q}%'),Book.isbn.ilike(f'%{q}%')))
 if category: query=query.filter(Book.category_id==category)
 if genre: query=query.filter(Book.genre.ilike(f'%{genre}%'))
 if sort=='title': query=query.order_by(Book.title.asc())
 elif sort=='popular': query=query.outerjoin(Review,Review.book_id==Book.id).group_by(Book.id).order_by(func.count(Review.id).desc())
 else: query=query.order_by(Book.id.desc())
 books=query.all(); out=[]
 for b in books:
  count=available_count(b)
  if available and count==0: continue
  out.append({'id':b.id,'title':b.title,'author':b.author,'isbn':b.isbn,'description':b.description,'cover':b.cover,'publisher':b.publisher,'year':b.year,'genre':b.genre,'available_copies':count,'category':b.category.name if b.category else None,'price':b.price,'purchase_url':b.purchase_url})
 return out
@app.get('/api/books/{book_id}')
def get_book(book_id:int,db:Session=Depends(get_db)):
 b=db.get(Book,book_id)
 if not b or not b.active: raise HTTPException(404,'Book not found')
 return {'id':b.id,'title':b.title,'author':b.author,'isbn':b.isbn,'publisher':b.publisher,'year':b.year,'description':b.description,'price':b.price,'purchase_url':b.purchase_url,'genre':b.genre,'category':b.category.name if b.category else None,'available_copies':available_count(b)}

# User-owned services
@app.get('/api/users/me')
def profile(db:Session=Depends(get_db),user:User=Depends(member_user)): return {'id':user.id,'name':user.name,'email':user.email,'phone':user.phone,'status':user.status,'profile_image':setting_value(db,f'user_profile_{user.id}','')}
@app.put('/api/users/me/profile')
def update_profile(data:ProfileIn,db:Session=Depends(get_db),user:User=Depends(member_user)):
 user.name=data.name; user.phone=data.phone
 if data.email and data.email.lower()!=user.email.lower():
  if db.query(User).filter(func.lower(User.email)==data.email.lower()).first(): raise HTTPException(409,'Email already registered')
  user.email=data.email.lower()
 db.commit(); return {'message':'Profile updated'}
@app.post('/api/users/me/password')
def change_password(data:PasswordIn,db:Session=Depends(get_db),user:User=Depends(current_user)):
 if not verify_password(data.current_password,user.password_hash): raise HTTPException(400,'Current password is incorrect')
 user.password_hash=hash_password(data.new_password); user.password_changed_at=datetime.utcnow(); db.commit(); return {'message':'Password changed. Sign in again with your new password.'}
@app.post('/api/loans')
def request_loan(book_id:int,db:Session=Depends(get_db),user:User=Depends(member_user)):
 active=db.query(Loan).filter(Loan.user_id==user.id,Loan.status.in_(['requested','issued'])).count()
 if active>=settings.max_active_loans: raise HTTPException(400,'Borrowing limit reached')
 book=db.get(Book,book_id)
 if not book or not book.active: raise HTTPException(404,'Book not found')
 copy=db.query(BookCopy).filter(BookCopy.book_id==book_id,BookCopy.status=='available').first()
 if not copy: raise HTTPException(409,'No copies available. Reserve this title instead.')
 if db.query(Loan).filter(Loan.user_id==user.id,Loan.copy_id==copy.id,Loan.status.in_(['requested','issued'])).first(): raise HTTPException(409,'Already requested this copy')
 copy.status='requested'; loan=Loan(user_id=user.id,copy_id=copy.id,status='requested'); db.add(loan); db.flush()
 admins=db.query(User).filter(User.role=='admin',User.status=='active').all()
 for a in admins: notify(db,a.id,'Borrow request',f'{user.name} requested {book.title}.')
 notify(db,user.id,'Request received',f'Your request for {book.title} is awaiting approval.')
 audit(db,user,'loan.request',f'book={book.id} loan={loan.id}'); db.commit(); return {'message':'Borrowing request submitted','loan_id':loan.id}
@app.get('/api/loans/my')
def my_loans(db:Session=Depends(get_db),user:User=Depends(member_user)):
 loans=db.query(Loan).filter(Loan.user_id==user.id).order_by(Loan.id.desc()).all()
 return [{'id':l.id,'book':l.copy.book.title,'status':l.status,'issued_at':str(l.issued_at or ''),'due_date':str(l.due_date or ''),'returned_at':str(l.returned_at or ''),'extension_requested':l.extension_requested,'extension_count':l.extension_count} for l in loans]
@app.post('/api/loans/{loan_id}/extend')
def extend_loan(loan_id:int,db:Session=Depends(get_db),user:User=Depends(member_user)):
 loan=db.get(Loan,loan_id)
 if not loan or loan.user_id!=user.id: raise HTTPException(404,'Loan not found')
 if loan.status!='issued' or not loan.due_date: raise HTTPException(400,'Only active loans can be extended')
 if loan.extension_count>=1: raise HTTPException(409,'This loan has already used its extension')
 if loan.extension_requested: raise HTTPException(409,'An extension request is already pending')
 loan.extension_requested=True
 admins=db.query(User).filter_by(role='admin',status='active').all()
 for a in admins: notify(db,a.id,'Loan extension requested',f'{user.name} requested an extension for {loan.copy.book.title}.')
 db.commit(); return {'message':'Extension request sent to the library administrator.'}
@app.post('/api/reservations')
def reserve(book_id:int,db:Session=Depends(get_db),user:User=Depends(member_user)):
 book=db.get(Book,book_id)
 if not book or not book.active: raise HTTPException(404,'Book not found')
 if available_count(book)>0: raise HTTPException(409,'A copy is available. Request to borrow instead of reserving.')
 if db.query(Reservation).filter(Reservation.user_id==user.id,Reservation.book_id==book_id,Reservation.status.in_(['waiting','ready'])).first(): raise HTTPException(409,'Already in waiting list')
 r=Reservation(user_id=user.id,book_id=book_id); db.add(r); notify(db,user.id,'Reservation placed',f'You joined the waiting list for {book.title}.'); db.commit(); return {'reservation_id':r.id,'message':'Reservation created'}
@app.get('/api/reservations/my')
def my_reservations(db:Session=Depends(get_db),user:User=Depends(member_user)):
 rs=db.query(Reservation).filter(Reservation.user_id==user.id).order_by(Reservation.id.desc()).all()
 return [{'id':r.id,'book':r.book.title,'status':r.status,'queue_position':db.query(Reservation).filter(Reservation.book_id==r.book_id,Reservation.status=='waiting',Reservation.id<=r.id).count(),'expires_at':str(r.expires_at or '')} for r in rs]
@app.delete('/api/reservations/{rid}')
def cancel_reservation(rid:int,db:Session=Depends(get_db),user:User=Depends(member_user)):
 r=db.get(Reservation,rid)
 if not r or r.user_id!=user.id: raise HTTPException(404,'Reservation not found')
 was_ready=r.status=='ready'; r.status='cancelled'
 if was_ready:
  copy=db.query(BookCopy).filter_by(book_id=r.book_id,status='reserved').first()
  next_r=db.query(Reservation).filter_by(book_id=r.book_id,status='waiting').order_by(Reservation.id).first()
  if copy and next_r:
   next_r.status='ready'; next_r.expires_at=date.today()+timedelta(days=setting_value(db,'reservation_expiry_days',3)); notify(db,next_r.user_id,'Reserved book available',f'{next_r.book.title} is ready until {next_r.expires_at}.')
  elif copy: copy.status='available'
 db.commit(); return {'message':'Reservation cancelled'}
@app.get('/api/wishlist')
def wishlist(db:Session=Depends(get_db),user:User=Depends(member_user)):
 rows=db.query(Wishlist).filter(Wishlist.user_id==user.id).all()
 return [{'id':w.id,'book_id':w.book.id,'title':w.book.title,'author':w.book.author,'available_copies':available_count(w.book),'purchase_url':w.book.purchase_url} for w in rows]
@app.post('/api/wishlist/{book_id}')
def add_wishlist(book_id:int,db:Session=Depends(get_db),user:User=Depends(member_user)):
 if not db.get(Book,book_id): raise HTTPException(404,'Book not found')
 if not db.query(Wishlist).filter_by(user_id=user.id,book_id=book_id).first(): db.add(Wishlist(user_id=user.id,book_id=book_id)); db.commit()
 return {'message':'Added to wishlist'}
@app.delete('/api/wishlist/{book_id}')
def remove_wishlist(book_id:int,db:Session=Depends(get_db),user:User=Depends(member_user)):
 db.query(Wishlist).filter_by(user_id=user.id,book_id=book_id).delete(); db.commit(); return {'message':'Removed from wishlist'}
@app.post('/api/reviews/{book_id}')
def add_review(book_id:int,data:ReviewIn,db:Session=Depends(get_db),user:User=Depends(member_user)):
 if not db.get(Book,book_id): raise HTTPException(404,'Book not found')
 r=db.query(Review).filter_by(user_id=user.id,book_id=book_id).first()
 if r: r.rating=data.rating; r.body=data.body
 else: db.add(Review(user_id=user.id,book_id=book_id,rating=data.rating,body=data.body))
 db.commit(); return {'message':'Review saved'}
@app.get('/api/notifications')
def notifications(db:Session=Depends(get_db),user:User=Depends(current_user)):
 return [{'id':n.id,'title':n.title,'message':n.message,'read':n.read,'created_at':n.created_at.isoformat()} for n in db.query(Notification).filter(Notification.user_id==user.id).order_by(Notification.id.desc()).all()]
@app.post('/api/notifications/{nid}/read')
def read_notification(nid:int,db:Session=Depends(get_db),user:User=Depends(current_user)):
 n=db.get(Notification,nid)
 if not n or n.user_id!=user.id: raise HTTPException(404,'Notification not found')
 n.read=True; db.commit(); return {'message':'Marked as read'}
@app.post('/api/reading-goals')
def set_goal(data:GoalIn,db:Session=Depends(get_db),user:User=Depends(member_user)):
 g=db.query(ReadingGoal).filter_by(user_id=user.id,year=data.year).first()
 if g: g.target=data.target
 else: db.add(ReadingGoal(user_id=user.id,year=data.year,target=data.target))
 db.commit(); return {'message':'Reading goal saved'}
@app.get('/api/reading-goals')
def get_goal(db:Session=Depends(get_db),user:User=Depends(member_user)):
 y=date.today().year; g=db.query(ReadingGoal).filter_by(user_id=user.id,year=y).first(); done=db.query(ReadingActivity).filter(ReadingActivity.user_id==user.id,func.strftime('%Y',ReadingActivity.completed_on)==str(y)).count()
 return {'year':y,'target':g.target if g else 12,'completed':done}
@app.post('/api/reading-goals/complete/{book_id}')
def complete_reading(book_id:int,db:Session=Depends(get_db),user:User=Depends(member_user)):
 if not db.get(Book,book_id): raise HTTPException(404,'Book not found')
 db.add(ReadingActivity(user_id=user.id,book_id=book_id)); db.commit(); return {'message':'Reading activity recorded'}
@app.get('/api/recommendations')
def recommendations(db:Session=Depends(get_db),user:User=Depends(member_user)):
 scores={}
 def add_category(cid,weight):
  if cid: scores[cid]=scores.get(cid,0)+weight
 for (cid,) in db.query(Book.category_id).join(Wishlist,Wishlist.book_id==Book.id).filter(Wishlist.user_id==user.id).all(): add_category(cid,3)
 for (cid,) in db.query(Book.category_id).join(BookCopy,BookCopy.book_id==Book.id).join(Loan,Loan.copy_id==BookCopy.id).filter(Loan.user_id==user.id).all(): add_category(cid,4)
 for cid,rating in db.query(Book.category_id,Review.rating).join(Review,Review.book_id==Book.id).filter(Review.user_id==user.id).all(): add_category(cid,3 if rating>=4 else (-2 if rating<=2 else 0))
 pref=db.query(UserPreference).filter_by(user_id=user.id).first()
 if pref:
  for cid in [int(x) for x in pref.preferred_categories.split(',') if x]: add_category(cid,5)
 seen={x[0] for x in db.query(Wishlist.book_id).filter_by(user_id=user.id).all()}
 seen.update(x[0] for x in db.query(BookCopy.book_id).join(Loan,Loan.copy_id==BookCopy.id).filter(Loan.user_id==user.id).all())
 books=db.query(Book).filter(Book.active==True).all()
 ranked=[]
 for b in books:
  if b.id in seen: continue
  popularity=db.query(Loan).join(BookCopy,BookCopy.id==Loan.copy_id).filter(BookCopy.book_id==b.id).count()
  score=scores.get(b.category_id,0)+(2 if b.featured else 0)+min(popularity,10)*0.2
  ranked.append((score,b))
 ranked.sort(key=lambda x:(x[0],x[1].id),reverse=True)
 return [{'id':b.id,'title':b.title,'author':b.author,'available_copies':available_count(b),'recommendation_score':round(score,2)} for score,b in ranked[:8]]
@app.post('/api/chatbot')
def chatbot(message:str,db:Session=Depends(get_db)):
 text=message.lower();
 if 'fine' in text: answer=f'Overdue fines are currently configured at ₹{settings.fine_per_day:.2f} per day. Contact the library desk for account-specific balances.'
 elif 'borrow' in text or 'loan' in text: answer=f'Approved members can borrow up to {settings.max_active_loans} books for {settings.default_loan_days} days, subject to availability.'
 elif 'reserve' in text: answer='Sign in to your member portal, open a book and choose Reserve to join its waiting list.'
 elif 'available' in text:
  books=db.query(Book).filter(Book.active==True).all(); available=[b.title for b in books if available_count(b)>0][:6]; answer='Currently available titles: '+(', '.join(available) if available else 'Please check the catalogue for updates.')
 else: answer='I can help with book availability, borrowing rules, reservations and overdue fines. Try asking one of those questions.'
 return {'answer':answer}

# Admin-only management APIs: role checked on every endpoint
@app.get('/api/admin/dashboard')
def admin_dashboard(db:Session=Depends(get_db),admin:User=Depends(admin_user)):
 popular=[{'title':row[0],'borrow_count':row[1]} for row in db.query(Book.title,func.count(Loan.id).label('n')).join(BookCopy,BookCopy.book_id==Book.id).join(Loan,Loan.copy_id==BookCopy.id).group_by(Book.id).order_by(func.count(Loan.id).desc()).limit(5).all()]
 recent=[{'action':a.action,'detail':a.detail,'created_at':a.created_at.isoformat()} for a in db.query(AuditLog).order_by(AuditLog.id.desc()).limit(8).all()]
 return {'titles':db.query(Book).filter_by(active=True).count(),'copies':db.query(BookCopy).count(),'available':db.query(BookCopy).filter_by(status='available').count(),'borrowed':db.query(BookCopy).filter_by(status='issued').count(),'members':db.query(User).filter_by(role='user').count(),'pending_users':db.query(User).filter_by(role='user',status='pending').count(),'active_loans':db.query(Loan).filter_by(status='issued').count(),'overdue':db.query(Loan).filter(Loan.status=='issued',Loan.due_date<date.today()).count(),'reservations':db.query(Reservation).filter_by(status='waiting').count(),'pending_reservations':db.query(Reservation).filter_by(status='waiting').count(),'total_fines':db.query(func.coalesce(func.sum(Fine.amount),0)).scalar(),'fine_collection':db.query(func.coalesce(func.sum(Fine.amount),0)).filter(Fine.status=='paid').scalar(),'unpaid_fines':db.query(Fine).filter_by(status='unpaid').count(),'popular_books':popular,'recent_activities':recent}
@app.get('/api/admin/users')
def admin_users(q:str='',db:Session=Depends(get_db),admin:User=Depends(admin_user)):
 users=db.query(User).filter(User.role=='user')
 if q: users=users.filter(or_(User.name.ilike(f'%{q}%'),User.email.ilike(f'%{q}%')))
 return [{'id':u.id,'name':u.name,'email':u.email,'status':u.status,'phone':u.phone} for u in users.order_by(User.id.desc()).all()]
@app.patch('/api/admin/users/{uid}/{action}')
def user_action(uid:int,action:str,db:Session=Depends(get_db),admin:User=Depends(admin_user)):
 u=db.get(User,uid)
 if not u or u.role!='user': raise HTTPException(404,'Member not found')
 if action not in ('approve','reject','suspend','activate'): raise HTTPException(400,'Invalid action')
 u.status={'approve':'active','reject':'rejected','suspend':'suspended','activate':'active'}[action]
 notify(db,u.id,'Account status updated',f'Your account status is now {u.status}.'); audit(db,admin,'user.'+action,f'user={uid}'); db.commit(); return {'message':f'User {action}d' if action!='reject' else 'User rejected'}
@app.get('/api/admin/categories')
def categories(q:str='',db:Session=Depends(get_db),admin:User=Depends(admin_user)):
 query=db.query(Category)
 if q: query=query.filter(Category.name.ilike(f'%{q}%'))
 return [{'id':c.id,'name':c.name,'description':c.description,'parent_id':c.parent_id} for c in query.order_by(Category.name).all()]
@app.post('/api/admin/categories')
def create_category(data:CategoryIn,db:Session=Depends(get_db),admin:User=Depends(admin_user)):
 if db.query(Category).filter(func.lower(Category.name)==data.name.lower()).first(): raise HTTPException(409,'Category exists')
 
 if data.parent_id and not db.get(Category,data.parent_id): raise HTTPException(400,'Parent category not found')
 c=Category(name=data.name,description=data.description,parent_id=data.parent_id); db.add(c); audit(db,admin,'category.create',data.name); db.commit(); return {'id':c.id,'name':c.name}
@app.put('/api/admin/categories/{cid}')
def update_category(cid:int,data:CategoryIn,db:Session=Depends(get_db),admin:User=Depends(admin_user)):
 c=db.get(Category,cid)
 if not c: raise HTTPException(404,'Category not found')
 
 if data.parent_id==cid: raise HTTPException(400,'A category cannot be its own parent')
 if data.parent_id and not db.get(Category,data.parent_id): raise HTTPException(400,'Parent category not found')
 c.name=data.name;c.description=data.description;c.parent_id=data.parent_id;audit(db,admin,'category.update',str(cid));db.commit();return {'message':'Updated'}
@app.delete('/api/admin/categories/{cid}')
def delete_category(cid:int,db:Session=Depends(get_db),admin:User=Depends(admin_user)):
 c=db.get(Category,cid)
 if not c: raise HTTPException(404,'Category not found')
 if db.query(Book).filter_by(category_id=cid).count(): raise HTTPException(409,'Move books to another category first')
 if db.query(Category).filter_by(parent_id=cid).count(): raise HTTPException(409,'Move or delete child categories first')
 db.delete(c);audit(db,admin,'category.delete',str(cid));db.commit();return {'message':'Deleted'}
@app.post('/api/admin/books')
def create_book(data:BookIn,db:Session=Depends(get_db),admin:User=Depends(admin_user)):
 normalized_isbn=''.join(ch for ch in data.isbn if ch.isalnum()).upper()
 if db.query(Book).filter_by(isbn=normalized_isbn).first(): raise HTTPException(409,'ISBN already exists')
 if data.category_id and not db.get(Category,data.category_id): raise HTTPException(400,'Category not found')
 b=Book(title=data.title,author=data.author,isbn=normalized_isbn,publisher=data.publisher,year=data.year,description=data.description,price=data.price,purchase_url=data.purchase_url,category_id=data.category_id,genre=data.genre,featured=data.featured)
 db.add(b);db.flush()
 for i in range(max(1,min(data.copies,500))): db.add(BookCopy(book_id=b.id,barcode=f'SL-{uuid.uuid4().hex[:12].upper()}'))
 audit(db,admin,'book.create',b.title);db.commit();return {'id':b.id,'message':'Book and copies created'}
@app.put('/api/admin/books/{bid}')
def update_book(bid:int,data:BookIn,db:Session=Depends(get_db),admin:User=Depends(admin_user)):
 b=db.get(Book,bid)
 if not b: raise HTTPException(404,'Book not found')
 normalized_isbn=''.join(ch for ch in data.isbn if ch.isalnum()).upper()
 if normalized_isbn!=b.isbn and db.query(Book).filter_by(isbn=normalized_isbn).first(): raise HTTPException(409,'ISBN already exists')
 if data.category_id and not db.get(Category,data.category_id): raise HTTPException(400,'Category not found')
 for k in ('title','author','publisher','year','description','price','purchase_url','category_id','genre','featured'): setattr(b,k,getattr(data,k))
 b.isbn=normalized_isbn
 audit(db,admin,'book.update',b.title);db.commit();return {'message':'Book updated'}
@app.delete('/api/admin/books/{bid}')
def delete_book(bid:int,db:Session=Depends(get_db),admin:User=Depends(admin_user)):
 b=db.get(Book,bid)
 if not b: raise HTTPException(404,'Book not found')
 if db.query(Loan).join(BookCopy).filter(BookCopy.book_id==bid,Loan.status.in_(['issued','requested'])).count(): raise HTTPException(409,'Cannot delete a book with active loans or requests')
 b.active=False;audit(db,admin,'book.archive',b.title);db.commit();return {'message':'Book archived'}
@app.post('/api/admin/books/{bid}/cover')
async def upload_cover(bid:int,file:UploadFile=File(...),db:Session=Depends(get_db),admin:User=Depends(admin_user)):
 b=db.get(Book,bid)
 if not b: raise HTTPException(404,'Book not found')
 if file.content_type not in ('image/jpeg','image/png','image/webp'): raise HTTPException(400,'Only JPG, PNG or WEBP images are allowed')
 content=await file.read()
 if len(content)>3*1024*1024: raise HTTPException(413,'Image must be under 3 MB')
 from PIL import Image
 try:
  im=Image.open(io.BytesIO(content)); im.verify()
 except Exception: raise HTTPException(400,'Invalid image file')
 ext={'image/jpeg':'jpg','image/png':'png','image/webp':'webp'}[file.content_type]; name=f'{uuid.uuid4().hex}.{ext}'
 (ROOT/'static/uploads'/name).write_bytes(content); b.cover='/static/uploads/'+name;db.commit();return {'cover':b.cover}
@app.get('/api/admin/loans')
def admin_loans(db:Session=Depends(get_db),admin:User=Depends(admin_user)):
 return [{'id':l.id,'member':l.user.name,'email':l.user.email,'book':l.copy.book.title,'status':l.status,'due_date':str(l.due_date or ''),'extension_requested':l.extension_requested} for l in db.query(Loan).order_by(Loan.id.desc()).all()]
@app.post('/api/admin/loans/{lid}/issue')
def issue_loan(lid:int,db:Session=Depends(get_db),admin:User=Depends(admin_user)):
 l=db.get(Loan,lid)
 if not l or l.status!='requested': raise HTTPException(404,'Pending request not found')
 if l.user.status!='active': raise HTTPException(400,'Member is not active')
 if l.copy.status!='requested': raise HTTPException(409,'Copy is no longer available')
 l.status='issued';l.issued_at=date.today();l.due_date=date.today()+timedelta(days=setting_value(db,'default_loan_days',settings.default_loan_days));l.copy.status='issued'
 notify(db,l.user_id,'Book issued',f'{l.copy.book.title} is issued. Due date: {l.due_date}.');audit(db,admin,'loan.issue',str(lid));db.commit();return {'message':'Book issued','due_date':str(l.due_date)}
@app.post('/api/admin/loans/{lid}/reject')
def reject_loan(lid:int,db:Session=Depends(get_db),admin:User=Depends(admin_user)):
 l=db.get(Loan,lid)
 if not l or l.status!='requested': raise HTTPException(404,'Pending request not found')
 l.status='rejected';l.copy.status='available';notify(db,l.user_id,'Request declined',f'Request for {l.copy.book.title} was declined.');db.commit();return {'message':'Request rejected'}
@app.post('/api/admin/loans/{lid}/return')
def return_loan(lid:int,condition:str='good',db:Session=Depends(get_db),admin:User=Depends(admin_user)):
 l=db.get(Loan,lid)
 if not l or l.status!='issued': raise HTTPException(404,'Active loan not found')
 if condition not in ('good','damaged','lost'): raise HTTPException(400,'Condition must be good, damaged or lost')
 today=date.today();late=max(0,(today-l.due_date).days if l.due_date else 0);amount=late*setting_value(db,'fine_per_day',settings.fine_per_day)
 l.returned_at=today;l.status='returned';l.copy.condition=condition;l.copy.status='available' if condition=='good' else ('damaged' if condition=='damaged' else 'lost')
 if amount:
  existing=db.query(Fine).filter(Fine.loan_id==l.id,Fine.reason.like('%overdue%'),Fine.status=='unpaid').first()
  if existing: existing.amount=amount; existing.reason=f'{late} overdue days'
  else: db.add(Fine(loan_id=l.id,user_id=l.user_id,amount=amount,reason=f'{late} overdue days'))
  notify(db,l.user_id,'Overdue fine',f'An overdue fine of ₹{amount:.2f} was recorded.')
 if condition=='lost':
  replacement=setting_value(db,'replacement_charge',0.0)
  if replacement>0:
   db.add(Fine(loan_id=l.id,user_id=l.user_id,amount=replacement,reason='Lost book replacement charge'))
   notify(db,l.user_id,'Replacement charge',f'A replacement charge of ₹{replacement:.2f} was added for the lost book.')
 notify(db,l.user_id,'Book returned',f'{l.copy.book.title} was marked returned.');audit(db,admin,'loan.return',f'{lid};fine={amount};condition={condition}');
 # Promote the oldest waiting reservation when the copy becomes available.
 if l.copy.status=='available':
  r=db.query(Reservation).filter_by(book_id=l.copy.book_id,status='waiting').order_by(Reservation.id).first()
  if r: r.status='ready';r.expires_at=today+timedelta(days=setting_value(db,'reservation_expiry_days',3));notify(db,r.user_id,'Reserved book available',f'{r.book.title} is ready for pickup until {r.expires_at}.');l.copy.status='reserved'
 db.commit();return {'message':'Return recorded','overdue_days':late,'fine':amount}
@app.get('/api/admin/reservations')
def admin_reservations(db:Session=Depends(get_db),admin:User=Depends(admin_user)):
 return [{'id':r.id,'member':r.user.name,'book':r.book.title,'status':r.status,'created_at':r.created_at.isoformat(),'expires_at':str(r.expires_at or '')} for r in db.query(Reservation).order_by(Reservation.id).all()]
@app.post('/api/admin/reservations/{rid}/{action}')
def reservation_action(rid:int,action:str,db:Session=Depends(get_db),admin:User=Depends(admin_user)):
 r=db.get(Reservation,rid)
 if not r or action not in ('approve','reject','cancel'): raise HTTPException(404,'Reservation/action not found')
 if action=='approve':
  if r.status!='waiting': raise HTTPException(409,'Only waiting reservations can be approved')
  copy=db.query(BookCopy).filter_by(book_id=r.book_id,status='available').first()
  if not copy: raise HTTPException(409,'No available copy to approve this reservation')
  copy.status='reserved'; r.status='ready'; r.expires_at=date.today()+timedelta(days=setting_value(db,'reservation_expiry_days',3))
 else:
  if r.status=='ready':
   copy=db.query(BookCopy).filter_by(book_id=r.book_id,status='reserved').first()
   next_r=db.query(Reservation).filter_by(book_id=r.book_id,status='waiting').order_by(Reservation.id).first()
   if copy and next_r:
    next_r.status='ready'; next_r.expires_at=date.today()+timedelta(days=setting_value(db,'reservation_expiry_days',3)); notify(db,next_r.user_id,'Reserved book available',f'{next_r.book.title} is ready until {next_r.expires_at}.')
   elif copy: copy.status='available'
  r.status='rejected' if action=='reject' else 'cancelled'; r.expires_at=None
 notify(db,r.user_id,'Reservation updated',f'{r.book.title}: {r.status}');audit(db,admin,'reservation.'+action,str(rid));db.commit();return {'message':'Reservation updated'}
@app.get('/api/admin/fines')
def admin_fines(db:Session=Depends(get_db),admin:User=Depends(admin_user)):
 return [{'id':f.id,'member':db.get(User,f.user_id).name,'amount':f.amount,'status':f.status,'reason':f.reason} for f in db.query(Fine).order_by(Fine.id.desc()).all()]
@app.patch('/api/admin/fines/{fid}')
def fine_action(fid:int,data:FineAction,db:Session=Depends(get_db),admin:User=Depends(admin_user)):
 f=db.get(Fine,fid)
 if not f: raise HTTPException(404,'Fine not found')
 f.status='paid' if data.paid else 'waived';f.reason=(f.reason+' | '+data.reason).strip(' |');audit(db,admin,'fine.update',str(fid));db.commit();return {'message':'Fine updated'}
@app.post('/api/admin/announcements')
def announce(data:AnnouncementIn,db:Session=Depends(get_db),admin:User=Depends(admin_user)):
 a=Announcement(title=data.title,message=data.message);db.add(a);db.flush()
 for u in db.query(User).filter_by(role='user',status='active').all(): notify(db,u.id,data.title,data.message)
 audit(db,admin,'announcement.create',data.title);db.commit();return {'message':'Announcement sent'}
@app.get('/api/announcements')
def announcements(db:Session=Depends(get_db)): return [{'id':a.id,'title':a.title,'message':a.message,'created_at':a.created_at.isoformat()} for a in db.query(Announcement).order_by(Announcement.id.desc()).all()]
@app.get('/api/admin/audit-logs')
def audit_logs(db:Session=Depends(get_db),admin:User=Depends(admin_user)):
 return [{'id':a.id,'actor_id':a.actor_id,'action':a.action,'detail':a.detail,'created_at':a.created_at.isoformat()} for a in db.query(AuditLog).order_by(AuditLog.id.desc()).limit(500).all()]
@app.get('/api/reports/summary')
def report_summary(db:Session=Depends(get_db),admin:User=Depends(admin_user)):
 return {'books':db.query(Book).filter_by(active=True).count(),'members':db.query(User).filter_by(role='user').count(),'loans':db.query(Loan).count(),'overdue':db.query(Loan).filter(Loan.status=='issued',Loan.due_date<date.today()).count(),'fine_total':db.query(func.coalesce(func.sum(Fine.amount),0)).scalar(),'popular_books':[{'title':row[0],'borrow_count':row[1]} for row in db.query(Book.title,func.count(Loan.id).label('n')).join(BookCopy,BookCopy.book_id==Book.id).join(Loan,Loan.copy_id==BookCopy.id).group_by(Book.id).order_by(func.count(Loan.id).desc()).limit(10).all()]}
@app.get('/api/reports/export.csv')
def export_csv(db:Session=Depends(get_db),admin:User=Depends(admin_user)):
 output=io.StringIO();writer=csv.writer(output);writer.writerow(['Loan ID','Member','Email','Book','Status','Issued','Due','Returned'])
 for l in db.query(Loan).all(): writer.writerow([l.id,l.user.name,l.user.email,l.copy.book.title,l.status,l.issued_at,l.due_date,l.returned_at])
 return StreamingResponse(iter([output.getvalue()]),media_type='text/csv',headers={'Content-Disposition':'attachment; filename=smart-library-report.csv'})
@app.get('/api/admin/settings')
def get_settings(admin:User=Depends(admin_user)): return {'library_name':settings.library_name,'fine_per_day':settings.fine_per_day,'default_loan_days':settings.default_loan_days,'max_active_loans':settings.max_active_loans}
@app.post('/api/admin/settings')
def update_settings(payload:dict,admin:User=Depends(admin_user)):
 # Settings are environment-configured to avoid insecure runtime mutation of secrets.
 allowed={'fine_per_day','default_loan_days','max_active_loans'}
 if set(payload)-allowed: raise HTTPException(400,'Unsupported setting')
 from app.config import settings as s
 for k,v in payload.items():
  if float(v)<0: raise HTTPException(400,'Settings cannot be negative')
  setattr(s,k,type(getattr(s,k))(v))
 return {'message':'Settings updated for this running process; persist them in .env for restart.'}

# Separate portal pages; dashboard content loads from protected APIs.
@app.get('/admin',response_class=HTMLResponse)
def admin_portal(request:Request): return page(request,'admin/dashboard.html')
@app.get('/user',response_class=HTMLResponse)
def user_portal(request:Request): return page(request,'user/dashboard.html')
@app.get('/api/user/dashboard')
def user_dashboard(db:Session=Depends(get_db),user:User=Depends(member_user)):
 loans=db.query(Loan).filter(Loan.user_id==user.id,Loan.status.in_(['issued','requested'])).all()
 issued=[l for l in loans if l.status=='issued']; overdue=[l for l in issued if l.due_date and l.due_date<date.today()]
 return {'name':user.name,'borrowed':len(issued),'requests':len([l for l in loans if l.status=='requested']),'overdue':len(overdue),'wishlist':db.query(Wishlist).filter_by(user_id=user.id).count(),'reservations':db.query(Reservation).filter(Reservation.user_id==user.id,Reservation.status.in_(['waiting','ready'])).count(),'unpaid_fines':db.query(Fine).filter_by(user_id=user.id,status='unpaid').count(),'borrowed_books':[{'loan_id':l.id,'title':l.copy.book.title,'due_date':str(l.due_date or ''),'status':l.status} for l in issued],'overdue_books':[{'loan_id':l.id,'title':l.copy.book.title,'due_date':str(l.due_date or '')} for l in overdue],'reservations_list':[{'book':r.book.title,'status':r.status,'expires_at':str(r.expires_at or '')} for r in db.query(Reservation).filter(Reservation.user_id==user.id,Reservation.status.in_(['waiting','ready'])).all()],'recently_viewed':[{'book_id':r.book_id,'title':r.book.title} for r in db.query(RecentlyViewed).filter_by(user_id=user.id).order_by(RecentlyViewed.viewed_at.desc()).limit(5).all()],'unread_notifications':db.query(Notification).filter_by(user_id=user.id,read=False).count(),'total_fines':db.query(func.coalesce(func.sum(Fine.amount),0)).filter_by(user_id=user.id).scalar(),'fine_collection':db.query(func.coalesce(func.sum(Fine.amount),0)).filter(Fine.user_id==user.id,Fine.status=='paid').scalar()}

@app.on_event('startup')
def seed():
 db=SessionLocal()
 try:
  existing_admin=db.query(User).filter_by(role='admin').first()
  if not existing_admin:
   admin=User(name='Library Administrator',email='admin@smartlibrary.example.com',password_hash=hash_password('Admin@12345'),role='admin',status='active');db.add(admin)
  elif existing_admin.email.endswith('.local'):
   existing_admin.email='admin@smartlibrary.example.com'
  if db.query(Category).count()==0:
   cats=[Category(name=n) for n in ['Fiction','Science','Technology','Computer Science','History','Mathematics','Business','Self-help','Romance','Mystery','Biography','Competitive Exams']];db.add_all(cats);db.flush()
  if db.query(Book).count()==0:
   samples=[('Atomic Habits','James Clear','9780735211292','Self-help','Build better habits with small, consistent improvements.',599,'https://www.amazon.in/s?k=Atomic+Habits'),('The Alchemist','Paulo Coelho','9780062315007','Fiction','A journey about listening to your heart and following your dreams.',399,'https://www.amazon.in/s?k=The+Alchemist'),('Clean Code','Robert C. Martin','9780132350884','Computer Science','A practical guide to writing readable, maintainable software.',899,'https://www.amazon.in/s?k=Clean+Code'),('A Brief History of Time','Stephen Hawking','9780553380163','Science','An accessible exploration of cosmology and the universe.',499,'https://www.amazon.in/s?k=A+Brief+History+of+Time'),('The Psychology of Money','Morgan Housel','9780857197689','Business','Timeless lessons on wealth, greed and happiness.',450,'https://www.amazon.in/s?k=The+Psychology+of+Money'),('Pride and Prejudice','Jane Austen','9780141439518','Romance','A classic story of love, manners and first impressions.',299,'https://www.amazon.in/s?k=Pride+and+Prejudice')]
   for title,author,isbn,cat,desc,price,url in samples:
    c=db.query(Category).filter_by(name=cat).first();b=Book(title=title,author=author,isbn=isbn,category_id=c.id,description=desc,price=price,purchase_url=url,featured=True);db.add(b);db.flush()
    for i in range(3): db.add(BookCopy(book_id=b.id,barcode=f'SL-SEED-{b.id}-{i+1}'))
  db.commit()
 except Exception: db.rollback();log.exception('Seed failed')
 finally: db.close()

# ---------------------------------------------------------------------------
# Extended features from the complete project specification
# ---------------------------------------------------------------------------
from fastapi.security import OAuth2PasswordBearer
from jose import jwt as jose_jwt
from app.models import (ReviewReport, UserPreference, RecentlyViewed, ReadingGoalPeriod,
                        LoginAttempt, PasswordResetToken, RevokedToken, ContactEnquiry, DailyJobRun)
from app.config import settings as app_settings
from PIL import Image
import hashlib, secrets, qrcode
from fastapi.responses import Response

class UserEditIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    phone: str = ''
    email: EmailStr | None = None
class PreferenceIn(BaseModel):
    email_notifications: bool = False
    in_app_notifications: bool = True
    theme: str = Field(default='light', pattern='^(light|dark)$')
    preferred_categories: list[int] = []
class ReviewReportIn(BaseModel): reason: str = Field(min_length=5, max_length=500)
class ReviewUpdateIn(BaseModel): rating: int = Field(ge=1, le=5); body: str = ''
class PeriodGoalIn(BaseModel): year: int; month: int = Field(ge=0, le=12); target: int = Field(ge=1, le=500)
class FineConfigIn(BaseModel): fine_per_day: float = Field(ge=0, le=10000); replacement_charge: float = Field(ge=0, le=100000)
class ResetRequestIn(BaseModel): email: EmailStr
class ResetConfirmIn(BaseModel): token: str; new_password: str = Field(min_length=8)
class AdminSettingsIn(BaseModel):
    library_name: str = Field(min_length=2, max_length=120)
    fine_per_day: float = Field(ge=0, le=10000)
    default_loan_days: int = Field(ge=1, le=365)
    max_active_loans: int = Field(ge=1, le=50)
    reservation_expiry_days: int = Field(ge=1, le=30)
    inventory_alert_threshold: int = Field(ge=0, le=1000)
    replacement_charge: float = Field(default=0, ge=0, le=100000)
    library_address: str = ''
    library_phone: str = ''
    library_email: str = ''
    opening_hours: str = ''


def setting_value(db, key, default):
    row = db.query(Setting).filter_by(key=key).first()
    if row is None:
        return default
    try:
        return type(default)(row.value)
    except Exception:
        return default

def set_setting(db, key, value):
    row = db.query(Setting).filter_by(key=key).first()
    if row is None:
        db.add(Setting(key=key, value=str(value)))
    else:
        row.value = str(value)

def _safe_user(u):
    return {'id':u.id,'name':u.name,'email':u.email,'phone':u.phone,'status':u.status,'created_at':u.created_at.isoformat()}

@app.post('/api/auth/password-reset/request')
def password_reset_request(data: ResetRequestIn, request: Request, db: Session = Depends(get_db)):
    # The token is delivered through the configured local log in development. In production,
    # connect SMTP and send this same one-time URL; responses never reveal account existence.
    u = db.query(User).filter(func.lower(User.email)==data.email.lower()).first()
    if u and u.status == 'active':
        raw = secrets.token_urlsafe(32)
        db.add(PasswordResetToken(user_id=u.id, token_hash=hashlib.sha256(raw.encode()).hexdigest(), expires_at=datetime.utcnow()+timedelta(minutes=30)))
        db.commit()
        log.warning('Password reset token for %s (development delivery): %s', u.email, raw)
        if settings.smtp_host and settings.smtp_from_email:
            try:
                import smtplib
                from email.message import EmailMessage
                mail=EmailMessage(); mail['Subject']='Smart Library password reset'; mail['From']=settings.smtp_from_email; mail['To']=u.email
                mail.set_content(f'Use this one-time token within 30 minutes: {raw}')
                with smtplib.SMTP(settings.smtp_host,settings.smtp_port,timeout=8) as server:
                    if settings.smtp_use_tls: server.starttls()
                    if settings.smtp_username: server.login(settings.smtp_username,settings.smtp_password)
                    server.send_message(mail)
            except Exception: log.exception('Password reset email delivery failed')
    return {'message':'If an active account exists, password reset instructions will be sent.'}

@app.post('/api/auth/password-reset/confirm')
def password_reset_confirm(data: ResetConfirmIn, db: Session = Depends(get_db)):
    digest=hashlib.sha256(data.token.encode()).hexdigest()
    row=db.query(PasswordResetToken).filter_by(token_hash=digest,used=False).first()
    if not row or row.expires_at < datetime.utcnow(): raise HTTPException(400,'Reset token is invalid or expired')
    u=db.get(User,row.user_id)
    if not u: raise HTTPException(400,'Reset token is invalid')
    u.password_hash=hash_password(data.new_password); u.password_changed_at=datetime.utcnow(); db.query(PasswordResetToken).filter(PasswordResetToken.user_id==u.id,PasswordResetToken.used==False).update({'used':True},synchronize_session=False)
    db.query(RevokedToken).filter(RevokedToken.expires_at>datetime.utcnow()).delete(synchronize_session=False)
    audit(db,u,'account.password_reset','Password reset completed'); db.commit()
    return {'message':'Password reset completed. Please sign in again.'}

@app.post('/api/users/me/profile-image')
async def profile_image(file: UploadFile=File(...), db: Session=Depends(get_db), user: User=Depends(member_user)):
    if file.content_type not in ('image/jpeg','image/png','image/webp'): raise HTTPException(400,'Only JPG, PNG or WEBP images are allowed')
    raw=await file.read()
    if len(raw)>2*1024*1024: raise HTTPException(413,'Profile image must be under 2 MB')
    try:
        im=Image.open(io.BytesIO(raw)); im.verify()
    except Exception: raise HTTPException(400,'Invalid image')
    ext={'image/jpeg':'jpg','image/png':'png','image/webp':'webp'}[file.content_type]
    name=f'profile-{user.id}-{uuid.uuid4().hex}.{ext}'; (ROOT/'static/uploads'/name).write_bytes(raw)
    set_setting(db,f'user_profile_{user.id}','/static/uploads/'+name); db.commit()
    return {'profile_image':'/static/uploads/'+name}

@app.get('/api/users/me/preferences')
def get_preferences(db: Session=Depends(get_db), user: User=Depends(member_user)):
    p=db.query(UserPreference).filter_by(user_id=user.id).first()
    if not p: return {'email_notifications':False,'in_app_notifications':True,'theme':'light','preferred_categories':[]}
    return {'email_notifications':p.email_notifications,'in_app_notifications':p.in_app_notifications,'theme':p.theme,'preferred_categories':[int(x) for x in p.preferred_categories.split(',') if x]}

@app.put('/api/users/me/preferences')
def update_preferences(data: PreferenceIn, db: Session=Depends(get_db), user: User=Depends(member_user)):
    for cid in data.preferred_categories:
        if not db.get(Category,cid): raise HTTPException(400,f'Unknown category: {cid}')
    p=db.query(UserPreference).filter_by(user_id=user.id).first()
    if not p: p=UserPreference(user_id=user.id); db.add(p)
    p.email_notifications=data.email_notifications; p.in_app_notifications=data.in_app_notifications
    p.theme=data.theme; p.preferred_categories=','.join(map(str,data.preferred_categories))
    db.commit(); return {'message':'Preferences saved'}

@app.post('/api/books/{book_id}/view')
def record_book_view(book_id:int, db:Session=Depends(get_db), user:User=Depends(member_user)):
    b=db.get(Book,book_id)
    if not b or not b.active: raise HTTPException(404,'Book not found')
    row=db.query(RecentlyViewed).filter_by(user_id=user.id,book_id=book_id).first()
    if row: row.viewed_at=datetime.utcnow()
    else: db.add(RecentlyViewed(user_id=user.id,book_id=book_id))
    db.commit(); return {'message':'View recorded'}

@app.get('/api/users/me/recently-viewed')
def recently_viewed(db:Session=Depends(get_db), user:User=Depends(member_user)):
    rows=db.query(RecentlyViewed).filter_by(user_id=user.id).order_by(RecentlyViewed.viewed_at.desc()).limit(20).all()
    return [{'book_id':r.book_id,'title':r.book.title,'author':r.book.author,'viewed_at':r.viewed_at.isoformat()} for r in rows]

@app.get('/api/discover/trending')
def trending_books(db:Session=Depends(get_db)):
    rows=db.query(Book,func.count(Loan.id).label('n')).join(BookCopy,BookCopy.book_id==Book.id).join(Loan,Loan.copy_id==BookCopy.id).filter(Book.active==True).group_by(Book.id).order_by(func.count(Loan.id).desc()).limit(12).all()
    return [{'id':b.id,'title':b.title,'author':b.author,'borrow_count':n,'available_copies':available_count(b)} for b,n in rows]

@app.get('/api/discover/featured')
def featured_books(db:Session=Depends(get_db)):
    rows=db.query(Book).filter_by(active=True,featured=True).order_by(Book.id.desc()).limit(12).all()
    return [{'id':b.id,'title':b.title,'author':b.author,'cover':b.cover,'available_copies':available_count(b)} for b in rows]

@app.get('/api/reviews/{book_id}')
def public_reviews(book_id:int, db:Session=Depends(get_db)):
    if not db.get(Book,book_id): raise HTTPException(404,'Book not found')
    rows=db.query(Review).filter_by(book_id=book_id).order_by(Review.created_at.desc()).all()
    return [{'id':r.id,'user':r.user.name,'user_id':r.user_id,'rating':r.rating,'body':r.body,'created_at':r.created_at.isoformat()} for r in rows]

@app.put('/api/reviews/{review_id}')
def update_review(review_id:int,data:ReviewUpdateIn,db:Session=Depends(get_db),user:User=Depends(member_user)):
    r=db.get(Review,review_id)
    if not r or r.user_id!=user.id: raise HTTPException(404,'Review not found')
    r.rating=data.rating; r.body=data.body; db.commit(); return {'message':'Review updated'}

@app.delete('/api/reviews/{review_id}')
def delete_review(review_id:int,db:Session=Depends(get_db),user:User=Depends(member_user)):
    r=db.get(Review,review_id)
    if not r or r.user_id!=user.id: raise HTTPException(404,'Review not found')
    db.delete(r); db.commit(); return {'message':'Review deleted'}

@app.post('/api/reviews/{review_id}/report')
def report_review(review_id:int,data:ReviewReportIn,db:Session=Depends(get_db),user:User=Depends(member_user)):
    if not db.get(Review,review_id): raise HTTPException(404,'Review not found')
    if db.query(ReviewReport).filter_by(review_id=review_id,reporter_id=user.id,status='open').first(): raise HTTPException(409,'You have already reported this review')
    db.add(ReviewReport(review_id=review_id,reporter_id=user.id,reason=data.reason)); db.commit(); return {'message':'Review reported for moderation'}

@app.get('/api/admin/review-reports')
def admin_review_reports(db:Session=Depends(get_db),admin:User=Depends(admin_user)):
    rows=db.query(ReviewReport).order_by(ReviewReport.created_at.desc()).all()
    return [{'id':r.id,'review_id':r.review_id,'reporter':db.get(User,r.reporter_id).name,'reason':r.reason,'status':r.status,'review':(db.get(Review,r.review_id).body if db.get(Review,r.review_id) else '[removed]')} for r in rows]

@app.patch('/api/admin/review-reports/{report_id}/{action}')
def moderate_review(report_id:int,action:str,db:Session=Depends(get_db),admin:User=Depends(admin_user)):
    r=db.get(ReviewReport,report_id)
    if not r or action not in ('dismiss','remove'): raise HTTPException(404,'Report/action not found')
    r.status='dismissed' if action=='dismiss' else 'removed'
    if action=='remove':
        review=db.get(Review,r.review_id)
        if review: db.delete(review)
    audit(db,admin,'review.moderate',f'{report_id}:{action}'); db.commit(); return {'message':'Review report processed'}

@app.get('/api/reading-goals/periods')
def get_period_goals(db:Session=Depends(get_db),user:User=Depends(member_user)):
    y=date.today().year; m=date.today().month
    goals=db.query(ReadingGoalPeriod).filter_by(user_id=user.id,year=y).all()
    result=[]
    for g in goals:
        if g.month==0: completed=db.query(ReadingActivity).filter(ReadingActivity.user_id==user.id,func.strftime('%Y',ReadingActivity.completed_on)==str(y)).count()
        else: completed=db.query(ReadingActivity).filter(ReadingActivity.user_id==user.id,func.strftime('%Y',ReadingActivity.completed_on)==str(y),func.strftime('%m',ReadingActivity.completed_on)==f'{g.month:02d}').count()
        result.append({'year':y,'month':g.month,'target':g.target,'completed':completed})
    return result

@app.put('/api/reading-goals/periods')
def save_period_goal(data:PeriodGoalIn,db:Session=Depends(get_db),user:User=Depends(member_user)):
    g=db.query(ReadingGoalPeriod).filter_by(user_id=user.id,year=data.year,month=data.month).first()
    if not g: g=ReadingGoalPeriod(user_id=user.id,year=data.year,month=data.month,target=data.target); db.add(g)
    else: g.target=data.target
    db.commit(); return {'message':'Reading goal saved'}

@app.get('/api/reading/stats')
def reading_stats(db:Session=Depends(get_db),user:User=Depends(member_user)):
    acts=db.query(ReadingActivity).filter_by(user_id=user.id).order_by(ReadingActivity.completed_on.desc()).all()
    days=sorted({a.completed_on for a in acts},reverse=True); streak=0
    expected=days[0] if days and days[0]>=date.today()-timedelta(days=1) else None
    if expected:
        for day in days:
            if day==expected: streak+=1; expected-=timedelta(days=1)
            elif day<expected: break
    return {'completed_total':len(acts),'current_streak_days':streak,'active_reading_days':len(days),'history':[{'book':a.book.title,'completed_on':str(a.completed_on)} for a in acts[:50]]}

@app.get('/api/books/copies/{copy_id}/qr')
def copy_qr(copy_id:int,db:Session=Depends(get_db),admin:User=Depends(admin_user)):
    c=db.get(BookCopy,copy_id)
    if not c: raise HTTPException(404,'Copy not found')
    qr=qrcode.make(f'SMART-LIBRARY-COPY:{c.barcode}')
    out=io.BytesIO(); qr.save(out,format='PNG')
    return Response(out.getvalue(),media_type='image/png',headers={'Content-Disposition':f'inline; filename={c.barcode}.png'})

@app.get('/api/admin/copies')
def admin_copies(book_id:int|None=None,db:Session=Depends(get_db),admin:User=Depends(admin_user)):
    q=db.query(BookCopy)
    if book_id: q=q.filter_by(book_id=book_id)
    return [{'id':c.id,'book_id':c.book_id,'book':c.book.title,'barcode':c.barcode,'status':c.status,'condition':c.condition,'qr_url':f'/api/books/copies/{c.id}/qr'} for c in q.order_by(BookCopy.id).all()]

@app.post('/api/admin/books/{book_id}/copies')
def add_copies(book_id:int,count:int=1,db:Session=Depends(get_db),admin:User=Depends(admin_user)):
    b=db.get(Book,book_id)
    if not b: raise HTTPException(404,'Book not found')
    if count<1 or count>500: raise HTTPException(400,'Count must be between 1 and 500')
    copies=[]
    for _ in range(count):
        c=BookCopy(book_id=book_id,barcode=f'SL-{uuid.uuid4().hex[:12].upper()}'); db.add(c); copies.append(c)
    audit(db,admin,'inventory.add_copies',f'book={book_id};count={count}'); db.commit()
    return {'added':len(copies)}

@app.get('/api/admin/inventory-alerts')
def inventory_alerts(db:Session=Depends(get_db),admin:User=Depends(admin_user)):
    threshold=setting_value(db,'inventory_alert_threshold',2)
    rows=db.query(Book).filter_by(active=True).all()
    return [{'book_id':b.id,'title':b.title,'total_copies':len(b.copies),'available_copies':available_count(b),'threshold':threshold} for b in rows if available_count(b)<=threshold]

@app.post('/api/admin/inventory-alerts/check')
def send_inventory_alerts(db:Session=Depends(get_db),admin:User=Depends(admin_user)):
    alerts=inventory_alerts(db,admin)
    for a in alerts:
        for recipient in db.query(User).filter_by(role='admin',status='active').all(): notify(db,recipient.id,'Low inventory',f"{a['title']}: {a['available_copies']} available copies (threshold {a['threshold']}).")
    audit(db,admin,'inventory.alert_check',f'{len(alerts)} low-stock titles'); db.commit(); return {'alerts_created':len(alerts),'items':alerts}

@app.put('/api/admin/users/{uid}')
def edit_user(uid:int,data:UserEditIn,db:Session=Depends(get_db),admin:User=Depends(admin_user)):
    u=db.get(User,uid)
    if not u or u.role!='user': raise HTTPException(404,'Member not found')
    if data.email and data.email.lower()!=u.email.lower() and db.query(User).filter(func.lower(User.email)==data.email.lower()).first(): raise HTTPException(409,'Email already registered')
    u.name=data.name; u.phone=data.phone
    if data.email: u.email=data.email.lower()
    audit(db,admin,'user.edit',str(uid)); db.commit(); return {'message':'Member updated'}

@app.delete('/api/admin/users/{uid}')
def delete_user(uid:int,db:Session=Depends(get_db),admin:User=Depends(admin_user)):
    u=db.get(User,uid)
    if not u or u.role!='user': raise HTTPException(404,'Member not found')
    if db.query(Loan).filter_by(user_id=uid,status='issued').count(): raise HTTPException(409,'Cannot delete a member with active loans')
    u.status='deleted'; u.email=f'deleted-{u.id}-{u.email}'; audit(db,admin,'user.delete',str(uid)); db.commit(); return {'message':'Member deactivated and personal login disabled'}

@app.get('/api/admin/users/{uid}/activity')
def member_activity(uid:int,db:Session=Depends(get_db),admin:User=Depends(admin_user)):
    u=db.get(User,uid)
    if not u: raise HTTPException(404,'Member not found')
    loans=db.query(Loan).filter_by(user_id=uid).order_by(Loan.id.desc()).all()
    return {'user':_safe_user(u),'loans':[{'id':l.id,'book':l.copy.book.title,'status':l.status,'issued_at':str(l.issued_at or ''),'due_date':str(l.due_date or ''),'returned_at':str(l.returned_at or ''),'extension_requested':l.extension_requested,'extension_count':l.extension_count} for l in loans], 'fines':[{'id':f.id,'amount':f.amount,'status':f.status,'reason':f.reason} for f in db.query(Fine).filter_by(user_id=uid).all()], 'reservations':[{'id':r.id,'book':r.book.title,'status':r.status} for r in db.query(Reservation).filter_by(user_id=uid).all()]}

@app.post('/api/admin/users/{uid}/reset-password')
def admin_reset_password(uid:int,db:Session=Depends(get_db),admin:User=Depends(admin_user)):
    u=db.get(User,uid)
    if not u or u.role!='user': raise HTTPException(404,'Member not found')
    temp=secrets.token_urlsafe(12); u.password_hash=hash_password(temp); u.password_changed_at=datetime.utcnow()
    notify(db,u.id,'Password reset by library administrator','Your password was reset by an administrator. Sign in using the temporary password provided by the library desk.')
    audit(db,admin,'user.password_reset',str(uid)); db.commit()
    return {'message':'Temporary password generated; deliver it to the member securely.','temporary_password':temp}

@app.get('/api/admin/settings/all')
def admin_settings_all(db:Session=Depends(get_db),admin:User=Depends(admin_user)):
    return {'library_name':setting_value(db,'library_name',settings.library_name),'fine_per_day':setting_value(db,'fine_per_day',settings.fine_per_day),'default_loan_days':setting_value(db,'default_loan_days',settings.default_loan_days),'max_active_loans':setting_value(db,'max_active_loans',settings.max_active_loans),'reservation_expiry_days':setting_value(db,'reservation_expiry_days',3),'inventory_alert_threshold':setting_value(db,'inventory_alert_threshold',2),'replacement_charge':setting_value(db,'replacement_charge',0.0),'library_address':setting_value(db,'library_address',''),'library_phone':setting_value(db,'library_phone',''),'library_email':setting_value(db,'library_email',''),'opening_hours':setting_value(db,'opening_hours','')}

@app.put('/api/admin/settings/all')
def update_admin_settings(data:AdminSettingsIn,db:Session=Depends(get_db),admin:User=Depends(admin_user)):
    for key,val in data.model_dump().items(): set_setting(db,key,val)
    settings.library_name=data.library_name; settings.fine_per_day=data.fine_per_day; settings.default_loan_days=data.default_loan_days; settings.max_active_loans=data.max_active_loans
    audit(db,admin,'settings.update',str(data.model_dump())); db.commit(); return {'message':'Settings saved to database'}

@app.get('/api/admin/analytics/monthly')
def monthly_analytics(year:int|None=None,db:Session=Depends(get_db),admin:User=Depends(admin_user)):
    year=year or date.today().year
    rows=[]
    for month in range(1,13):
        count=db.query(Loan).filter(Loan.issued_at.isnot(None),func.strftime('%Y',Loan.issued_at)==str(year),func.strftime('%m',Loan.issued_at)==f'{month:02d}').count()
        registrations=db.query(User).filter(User.role=='user',func.strftime('%Y',User.created_at)==str(year),func.strftime('%m',User.created_at)==f'{month:02d}').count()
        rows.append({'month':month,'loans':count,'registrations':registrations})
    return {'year':year,'months':rows}

@app.get('/api/admin/analytics/categories')
def category_analytics(db:Session=Depends(get_db),admin:User=Depends(admin_user)):
    return [{'category':c.name,'books':db.query(Book).filter_by(category_id=c.id,active=True).count(),'copies':db.query(BookCopy).join(Book).filter(Book.category_id==c.id).count(),'borrowed':db.query(Loan).join(BookCopy).join(Book).filter(Book.category_id==c.id,Loan.status=='issued').count()} for c in db.query(Category).all()]

@app.get('/api/admin/analytics/users')
def user_analytics(db:Session=Depends(get_db),admin:User=Depends(admin_user)):
    rows=db.query(User).filter_by(role='user').all()
    return [{'user_id':u.id,'name':u.name,'loans':db.query(Loan).filter_by(user_id=u.id).count(),'active_loans':db.query(Loan).filter_by(user_id=u.id,status='issued').count(),'fines':db.query(func.coalesce(func.sum(Fine.amount),0)).filter_by(user_id=u.id).scalar()} for u in rows]

@app.get('/api/admin/returns/damaged-lost')
def damaged_lost_returns(db:Session=Depends(get_db),admin:User=Depends(admin_user)):
    rows=db.query(BookCopy).filter(BookCopy.status.in_(['damaged','lost'])).all()
    return [{'copy_id':c.id,'loan_id':(db.query(Loan).filter_by(copy_id=c.id,status='returned').order_by(Loan.id.desc()).first().id if db.query(Loan).filter_by(copy_id=c.id,status='returned').first() else None),'barcode':c.barcode,'book':c.book.title,'status':c.status,'condition':c.condition} for c in rows]

@app.post('/api/admin/returns/{loan_id}/replacement-charge')
def replacement_charge(loan_id:int,amount:float=Form(...),reason:str=Form('Replacement charge'),db:Session=Depends(get_db),admin:User=Depends(admin_user)):
    l=db.get(Loan,loan_id)
    if not l or l.status!='returned': raise HTTPException(404,'Returned loan not found')
    if amount<=0 or amount>100000: raise HTTPException(400,'Invalid charge amount')
    db.add(Fine(loan_id=l.id,user_id=l.user_id,amount=amount,reason=reason)); notify(db,l.user_id,'Replacement charge added',f'₹{amount:.2f}: {reason}')
    audit(db,admin,'fine.replacement_charge',f'loan={loan_id};amount={amount}'); db.commit(); return {'message':'Replacement charge recorded'}

@app.get('/api/users/me/fines')
def member_fines(db:Session=Depends(get_db),user:User=Depends(member_user)):
    return [{'id':f.id,'amount':f.amount,'status':f.status,'reason':f.reason,'created_at':f.created_at.isoformat()} for f in db.query(Fine).filter_by(user_id=user.id).order_by(Fine.id.desc()).all()]

@app.get('/api/users/me/reading-history')
def reading_history(db:Session=Depends(get_db),user:User=Depends(member_user)):
    return [{'book_id':a.book_id,'title':a.book.title,'completed_on':str(a.completed_on)} for a in db.query(ReadingActivity).filter_by(user_id=user.id).order_by(ReadingActivity.completed_on.desc()).all()]

@app.get('/api/admin/notifications')
def admin_notifications(db:Session=Depends(get_db),admin:User=Depends(admin_user)):
    return [{'id':n.id,'user_id':n.user_id,'member':db.get(User,n.user_id).name,'title':n.title,'message':n.message,'read':n.read,'created_at':n.created_at.isoformat()} for n in db.query(Notification).order_by(Notification.id.desc()).limit(500).all()]

@app.post('/api/admin/notifications/{uid}')
def send_individual_notification(uid:int,title:str=Form(...),message:str=Form(...),db:Session=Depends(get_db),admin:User=Depends(admin_user)):
    u=db.get(User,uid)
    if not u or u.role!='user': raise HTTPException(404,'Member not found')
    notify(db,uid,title,message); audit(db,admin,'notification.send',f'user={uid};title={title}'); db.commit(); return {'message':'Notification sent'}

@app.get('/api/admin/loans/overdue')
def overdue_loans(db:Session=Depends(get_db),admin:User=Depends(admin_user)):
    rows=db.query(Loan).filter(Loan.status=='issued',Loan.due_date<date.today()).all()
    return [{'loan_id':l.id,'member':l.user.name,'email':l.user.email,'book':l.copy.book.title,'due_date':str(l.due_date),'overdue_days':(date.today()-l.due_date).days} for l in rows]

@app.post('/api/admin/loans/run-overdue-check')
def run_overdue_check(db:Session=Depends(get_db),admin:User=Depends(admin_user)):
    created=0
    for l in db.query(Loan).filter(Loan.status=='issued',Loan.due_date<date.today()).all():
        late=(date.today()-l.due_date).days
        existing=db.query(Fine).filter_by(loan_id=l.id).filter(Fine.reason.like('%overdue%')).first()
        amount=late*setting_value(db,'fine_per_day',settings.fine_per_day)
        if existing:
            existing.amount=amount; existing.reason=f'{late} overdue days'
        elif amount:
            db.add(Fine(loan_id=l.id,user_id=l.user_id,amount=amount,reason=f'{late} overdue days')); created+=1
        notify(db,l.user_id,'Overdue book reminder',f'{l.copy.book.title} is {late} day(s) overdue. Current fine: ₹{amount:.2f}.')
    audit(db,admin,'loan.overdue_check',f'{created} fines created/updated'); db.commit(); return {'fines_created':created}

@app.get('/api/admin/reports/inventory.csv')
def inventory_csv(db:Session=Depends(get_db),admin:User=Depends(admin_user)):
    out=io.StringIO(); w=csv.writer(out); w.writerow(['Book ID','Title','ISBN','Total copies','Available','Issued','Damaged','Lost'])
    for b in db.query(Book).all():
        counts={s:sum(1 for c in b.copies if c.status==s) for s in ('available','issued','damaged','lost')}
        w.writerow([b.id,b.title,b.isbn,len(b.copies),counts['available'],counts['issued'],counts['damaged'],counts['lost']])
    return StreamingResponse(iter([out.getvalue()]),media_type='text/csv',headers={'Content-Disposition':'attachment; filename=inventory-report.csv'})

@app.get('/api/admin/reports/fines.csv')
def fines_csv(db:Session=Depends(get_db),admin:User=Depends(admin_user)):
    out=io.StringIO(); w=csv.writer(out); w.writerow(['Fine ID','Member','Email','Amount','Status','Reason','Created'])
    for f in db.query(Fine).all():
        u=db.get(User,f.user_id); w.writerow([f.id,u.name,u.email,f.amount,f.status,f.reason,f.created_at])
    return StreamingResponse(iter([out.getvalue()]),media_type='text/csv',headers={'Content-Disposition':'attachment; filename=fines-report.csv'})

@app.get('/api/admin/reports/reservations.csv')
def reservations_csv(db:Session=Depends(get_db),admin:User=Depends(admin_user)):
    out=io.StringIO(); w=csv.writer(out); w.writerow(['Reservation ID','Member','Book','Status','Created','Expires'])
    for r in db.query(Reservation).all(): w.writerow([r.id,r.user.name,r.book.title,r.status,r.created_at,r.expires_at])
    return StreamingResponse(iter([out.getvalue()]),media_type='text/csv',headers={'Content-Disposition':'attachment; filename=reservations-report.csv'})

class CopyScanIn(BaseModel): barcode:str; action:str=Field(pattern='^(issue|return|lookup)$')
@app.post('/api/admin/copies/scan')
def scan_copy(data:CopyScanIn,db:Session=Depends(get_db),admin:User=Depends(admin_user)):
    c=db.query(BookCopy).filter_by(barcode=data.barcode).first()
    if not c: raise HTTPException(404,'Barcode not found')
    result={'copy_id':c.id,'barcode':c.barcode,'book':c.book.title,'status':c.status,'condition':c.condition}
    if data.action=='lookup': return result
    if data.action=='issue':
        loan=db.query(Loan).filter_by(copy_id=c.id,status='requested').order_by(Loan.id).first()
        if not loan: raise HTTPException(409,'No pending request for this copy')
        if loan.user.status!='active': raise HTTPException(400,'Member is not active')
        loan.status='issued'; loan.issued_at=date.today(); loan.due_date=date.today()+timedelta(days=setting_value(db,'default_loan_days',settings.default_loan_days)); c.status='issued'
        notify(db,loan.user_id,'Book issued',f'{c.book.title} is issued. Due date: {loan.due_date}.'); audit(db,admin,'copy.scan_issue',c.barcode)
    else:
        loan=db.query(Loan).filter_by(copy_id=c.id,status='issued').order_by(Loan.id.desc()).first()
        if not loan: raise HTTPException(409,'No active loan for this copy')
        loan.returned_at=date.today(); loan.status='returned'; c.status='available'; c.condition='good'
        late=max(0,(date.today()-loan.due_date).days if loan.due_date else 0)
        if late:
            amount=late*setting_value(db,'fine_per_day',settings.fine_per_day); db.add(Fine(loan_id=loan.id,user_id=loan.user_id,amount=amount,reason=f'{late} overdue days'))
            notify(db,loan.user_id,'Overdue fine',f'Fine recorded: ₹{amount:.2f}')
        notify(db,loan.user_id,'Book returned',f'{c.book.title} was returned.')
        next_r=db.query(Reservation).filter_by(book_id=c.book_id,status='waiting').order_by(Reservation.id).first()
        if next_r:
            next_r.status='ready'; next_r.expires_at=date.today()+timedelta(days=setting_value(db,'reservation_expiry_days',3)); c.status='reserved'
            notify(db,next_r.user_id,'Reserved book available',f'{next_r.book.title} is ready until {next_r.expires_at}.')
        audit(db,admin,'copy.scan_return',c.barcode)
    db.commit(); result.update({'status':c.status,'message':f'Copy {data.action} completed'}); return result

@app.post('/api/reservations/{rid}/claim')
def claim_reservation(rid:int,db:Session=Depends(get_db),user:User=Depends(member_user)):
    r=db.get(Reservation,rid)
    if not r or r.user_id!=user.id: raise HTTPException(404,'Reservation not found')
    if r.status!='ready': raise HTTPException(409,'Reservation is not ready for pickup')
    if r.expires_at and r.expires_at<date.today(): r.status='expired'; db.commit(); raise HTTPException(410,'Reservation has expired')
    active=db.query(Loan).filter(Loan.user_id==user.id,Loan.status.in_(['requested','issued'])).count()
    if active>=settings.max_active_loans: raise HTTPException(400,'Borrowing limit reached')
    copy=db.query(BookCopy).filter_by(book_id=r.book_id,status='reserved').first()
    if not copy: raise HTTPException(409,'Reserved copy is no longer available')
    copy.status='issued'; loan=Loan(user_id=user.id,copy_id=copy.id,issued_at=date.today(),due_date=date.today()+timedelta(days=setting_value(db,'default_loan_days',settings.default_loan_days)),status='issued')
    r.status='claimed'; db.add(loan); notify(db,user.id,'Reserved book checked out',f'{r.book.title} is checked out. Due {loan.due_date}.'); db.commit()
    return {'loan_id':loan.id,'due_date':str(loan.due_date)}

@app.post('/api/admin/reservations/expire-check')
def expire_reservations(db:Session=Depends(get_db),admin:User=Depends(admin_user)):
    rows=db.query(Reservation).filter(Reservation.status=='ready',Reservation.expires_at<date.today()).all()
    for r in rows:
        r.status='expired'
        copy=db.query(BookCopy).filter_by(book_id=r.book_id,status='reserved').first()
        if copy:
            copy.status='available'
            next_r=db.query(Reservation).filter_by(book_id=r.book_id,status='waiting').order_by(Reservation.id).first()
            if next_r:
                next_r.status='ready'; next_r.expires_at=date.today()+timedelta(days=setting_value(db,'reservation_expiry_days',3)); copy.status='reserved'
                notify(db,next_r.user_id,'Reserved book available',f'{next_r.book.title} is ready until {next_r.expires_at}.')
        notify(db,r.user_id,'Reservation expired',f'Your reservation for {r.book.title} expired.')
    audit(db,admin,'reservation.expire_check',str(len(rows))); db.commit(); return {'expired':len(rows)}

@app.get('/api/admin/books/{book_id}/borrowing-stats')
def book_borrowing_stats(book_id:int,db:Session=Depends(get_db),admin:User=Depends(admin_user)):
    b=db.get(Book,book_id)
    if not b: raise HTTPException(404,'Book not found')
    copies=[c.id for c in b.copies]
    total=db.query(Loan).filter(Loan.copy_id.in_(copies)).count() if copies else 0
    active=db.query(Loan).filter(Loan.copy_id.in_(copies),Loan.status=='issued').count() if copies else 0
    return {'book_id':b.id,'title':b.title,'total_borrowings':total,'active_loans':active,'available_copies':available_count(b),'total_copies':len(b.copies)}

@app.get('/api/admin/books')
def admin_book_list(q:str='',include_archived:bool=False,db:Session=Depends(get_db),admin:User=Depends(admin_user)):
    query=db.query(Book)
    if not include_archived: query=query.filter(Book.active==True)
    if q: query=query.filter(or_(Book.title.ilike(f'%{q}%'),Book.author.ilike(f'%{q}%'),Book.isbn.ilike(f'%{q}%')))
    return [{'id':b.id,'title':b.title,'author':b.author,'isbn':b.isbn,'publisher':b.publisher,'year':b.year,'description':b.description,'genre':b.genre,'category_id':b.category_id,'category':b.category.name if b.category else '', 'active':b.active,'featured':b.featured,'price':b.price,'purchase_url':b.purchase_url,'total_copies':len(b.copies),'available_copies':available_count(b)} for b in query.order_by(Book.id.desc()).all()]

@app.patch('/api/admin/books/{book_id}/status')
def set_book_status(book_id:int,active:bool,db:Session=Depends(get_db),admin:User=Depends(admin_user)):
    b=db.get(Book,book_id)
    if not b: raise HTTPException(404,'Book not found')
    b.active=active; audit(db,admin,'book.status',f'{book_id}:{active}'); db.commit(); return {'message':'Book status updated'}

@app.get('/api/admin/categories/tree')
def category_tree(db:Session=Depends(get_db),admin:User=Depends(admin_user)):
    return [{'id':c.id,'name':c.name,'description':c.description,'parent_id':c.parent_id,'book_count':db.query(Book).filter_by(category_id=c.id).count()} for c in db.query(Category).order_by(Category.name).all()]

@app.get('/api/admin/loans/history')
def all_loan_history(q:str='',db:Session=Depends(get_db),admin:User=Depends(admin_user)):
    rows=db.query(Loan).join(User).join(BookCopy).join(Book)
    if q: rows=rows.filter(or_(User.name.ilike(f'%{q}%'),User.email.ilike(f'%{q}%'),Book.title.ilike(f'%{q}%')))
    return [{'id':l.id,'member':l.user.name,'email':l.user.email,'book':l.copy.book.title,'barcode':l.copy.barcode,'status':l.status,'requested_at':l.requested_at.isoformat(),'issued_at':str(l.issued_at or ''),'due_date':str(l.due_date or ''),'returned_at':str(l.returned_at or '')} for l in rows.order_by(Loan.id.desc()).limit(1000).all()]

@app.get('/api/admin/reports/least-borrowed')
def least_borrowed(db:Session=Depends(get_db),admin:User=Depends(admin_user)):
    return [{'title':b.title,'borrow_count':db.query(Loan).join(BookCopy).filter(BookCopy.book_id==b.id).count()} for b in db.query(Book).filter_by(active=True).all()]

@app.get('/api/admin/reports/popular-categories')
def popular_categories(db:Session=Depends(get_db),admin:User=Depends(admin_user)):
    return [{'category':c.name,'borrow_count':db.query(Loan).join(BookCopy).join(Book).filter(Book.category_id==c.id).count()} for c in db.query(Category).all()]

@app.get('/api/admin/reports/registrations.csv')
def registration_csv(db:Session=Depends(get_db),admin:User=Depends(admin_user)):
    out=io.StringIO(); w=csv.writer(out); w.writerow(['Member ID','Name','Email','Status','Phone','Registered'])
    for u in db.query(User).filter_by(role='user').all(): w.writerow([u.id,u.name,u.email,u.status,u.phone,u.created_at])
    return StreamingResponse(iter([out.getvalue()]),media_type='text/csv',headers={'Content-Disposition':'attachment; filename=member-registrations.csv'})

@app.post('/api/admin/loans/{loan_id}/extension/{action}')
def process_extension(loan_id:int,action:str,db:Session=Depends(get_db),admin:User=Depends(admin_user)):
    l=db.get(Loan,loan_id)
    if not l or l.status!='issued' or not l.extension_requested: raise HTTPException(404,'Pending extension request not found')
    if action not in ('approve','reject'): raise HTTPException(400,'Action must be approve or reject')
    l.extension_requested=False
    if action=='approve':
        if l.extension_count>=1: raise HTTPException(409,'Extension limit reached')
        l.due_date+=timedelta(days=7); l.extension_count+=1
        notify(db,l.user_id,'Loan extension approved',f'New due date for {l.copy.book.title}: {l.due_date}.')
    else: notify(db,l.user_id,'Loan extension declined',f'Your extension request for {l.copy.book.title} was declined.')
    audit(db,admin,'loan.extension_'+action,str(loan_id)); db.commit(); return {'message':'Extension '+action+'d','due_date':str(l.due_date)}

class ContactIn(BaseModel): name:str=Field(min_length=2,max_length=120); email:EmailStr; message:str=Field(min_length=10,max_length=4000)
@app.post('/api/contact')
def submit_contact(data:ContactIn,db:Session=Depends(get_db)):
    row=ContactEnquiry(name=data.name,email=data.email.lower(),message=data.message); db.add(row)
    admins=db.query(User).filter_by(role='admin',status='active').all()
    for a in admins: notify(db,a.id,'New website enquiry',f'{data.name} ({data.email}): {data.message}')
    db.commit(); return {'message':'Thank you. Your enquiry has been sent to the library team.'}

@app.get('/api/admin/contact-enquiries')
def contact_enquiries(db:Session=Depends(get_db),admin:User=Depends(admin_user)):
    return [{'id':e.id,'name':e.name,'email':e.email,'message':e.message,'status':e.status,'created_at':e.created_at.isoformat()} for e in db.query(ContactEnquiry).order_by(ContactEnquiry.id.desc()).all()]

@app.patch('/api/admin/contact-enquiries/{enquiry_id}/{action}')
def process_enquiry(enquiry_id:int,action:str,db:Session=Depends(get_db),admin:User=Depends(admin_user)):
    e=db.get(ContactEnquiry,enquiry_id)
    if not e or action not in ('close','reopen'): raise HTTPException(404,'Enquiry/action not found')
    e.status='closed' if action=='close' else 'open'; audit(db,admin,'contact.'+action,str(enquiry_id)); db.commit(); return {'message':'Enquiry updated'}

@app.get('/api/admin/me')
def admin_profile(admin:User=Depends(admin_user)):
    return {'id':admin.id,'name':admin.name,'email':admin.email}

@app.put('/api/admin/me')
def update_admin_profile(data:ProfileIn,db:Session=Depends(get_db),admin:User=Depends(admin_user)):
    admin.name=data.name; admin.phone=data.phone; audit(db,admin,'admin.profile_update','Profile updated'); db.commit(); return {'message':'Administrator profile updated'}

@app.post('/api/admin/me/password')
def admin_change_password(data:PasswordIn,db:Session=Depends(get_db),admin:User=Depends(admin_user)):
    if not verify_password(data.current_password,admin.password_hash): raise HTTPException(400,'Current password is incorrect')
    admin.password_hash=hash_password(data.new_password); admin.password_changed_at=datetime.utcnow(); audit(db,admin,'admin.password_change','Password changed'); db.commit(); return {'message':'Password changed. Sign in again.'}

@app.on_event('startup')
def load_persisted_library_settings():
    db=SessionLocal()
    try:
        for key,attr,cast in [('library_name','library_name',str),('fine_per_day','fine_per_day',float),('default_loan_days','default_loan_days',int),('max_active_loans','max_active_loans',int)]:
            row=db.query(Setting).filter_by(key=key).first()
            if row:
                try: setattr(settings,attr,cast(row.value))
                except Exception: log.warning('Ignoring invalid saved setting: %s',key)
    finally: db.close()

@app.on_event('startup')
def run_daily_library_maintenance():
    db=SessionLocal(); today=date.today()
    try:
        if db.query(DailyJobRun).filter_by(job_name='library-maintenance',run_date=today).first(): return
        # Expire ready reservations and promote the next waiting member.
        expired=db.query(Reservation).filter(Reservation.status=='ready',Reservation.expires_at<today).all()
        for r in expired:
            r.status='expired'
            copy=db.query(BookCopy).filter_by(book_id=r.book_id,status='reserved').first()
            next_r=db.query(Reservation).filter_by(book_id=r.book_id,status='waiting').order_by(Reservation.id).first()
            if copy and next_r:
                next_r.status='ready'; next_r.expires_at=today+timedelta(days=setting_value(db,'reservation_expiry_days',3))
                notify(db,next_r.user_id,'Reserved book available',f'{next_r.book.title} is ready until {next_r.expires_at}.')
            elif copy: copy.status='available'
            notify(db,r.user_id,'Reservation expired',f'Your reservation for {r.book.title} has expired.')
        # Calculate current overdue balances once per day; update rather than duplicate.
        overdue=db.query(Loan).filter(Loan.status=='issued',Loan.due_date<today).all()
        for loan in overdue:
            days=(today-loan.due_date).days; amount=days*setting_value(db,'fine_per_day',settings.fine_per_day)
            fine=db.query(Fine).filter(Fine.loan_id==loan.id,Fine.reason.like('%overdue%'),Fine.status=='unpaid').first()
            if fine: fine.amount=amount; fine.reason=f'{days} overdue days'
            elif amount: db.add(Fine(loan_id=loan.id,user_id=loan.user_id,amount=amount,reason=f'{days} overdue days'))
            notify(db,loan.user_id,'Overdue book reminder',f'{loan.copy.book.title} is {days} day(s) overdue. Current fine: ₹{amount:.2f}.')
        # Send due-soon reminders for books due in the next two days.
        due_soon=db.query(Loan).filter(Loan.status=='issued',Loan.due_date>=today,Loan.due_date<=today+timedelta(days=2)).all()
        for loan in due_soon:
            notify(db,loan.user_id,'Book due soon',f'{loan.copy.book.title} is due on {loan.due_date}.')
        threshold=setting_value(db,'inventory_alert_threshold',2)
        if threshold>0:
            for book in db.query(Book).filter_by(active=True).all():
                available=available_count(book)
                if available<=threshold:
                    for admin in db.query(User).filter_by(role='admin',status='active').all():
                        notify(db,admin.id,'Low inventory',f'{book.title}: only {available} available copy/copies (threshold {threshold}).')
        db.add(DailyJobRun(job_name='library-maintenance',run_date=today)); db.add(AuditLog(actor_id=None,action='system.daily_maintenance',detail=f'expired={len(expired)};overdue={len(overdue)};due_soon={len(due_soon)}'))
        db.commit(); log.info('Daily library maintenance completed')
    except Exception:
        db.rollback(); log.exception('Daily library maintenance failed')
    finally: db.close()

# Run maintenance hourly; the database job marker makes the work idempotent per day.
@app.on_event('startup')
def start_maintenance_scheduler():
    try:
        from apscheduler.schedulers.background import BackgroundScheduler
        if not hasattr(app.state,'maintenance_scheduler'):
            scheduler=BackgroundScheduler()
            scheduler.add_job(run_daily_library_maintenance,'interval',hours=1,id='smart-library-daily-maintenance',replace_existing=True)
            scheduler.start(); app.state.maintenance_scheduler=scheduler
    except Exception: log.exception('Could not start the maintenance scheduler')

@app.on_event('shutdown')
def stop_maintenance_scheduler():
    scheduler=getattr(app.state,'maintenance_scheduler',None)
    if scheduler and scheduler.running: scheduler.shutdown(wait=False)

@app.get('/api/users/me/reviews')
def my_reviews(db:Session=Depends(get_db),user:User=Depends(member_user)):
    return [{'id':r.id,'book_id':r.book_id,'book':r.book.title,'rating':r.rating,'body':r.body,'created_at':r.created_at.isoformat()} for r in db.query(Review).filter_by(user_id=user.id).order_by(Review.created_at.desc()).all()]

@app.get('/api/discover/book-of-week')
def book_of_week(db:Session=Depends(get_db)):
    since=datetime.utcnow()-timedelta(days=7)
    row=db.query(Book).join(BookCopy,BookCopy.book_id==Book.id).join(Loan,Loan.copy_id==BookCopy.id).filter(Book.active==True,Loan.requested_at>=since).group_by(Book.id).order_by(func.count(Loan.id).desc()).first()
    if not row: row=db.query(Book).filter_by(active=True,featured=True).order_by(Book.id.desc()).first()
    if not row: row=db.query(Book).filter_by(active=True).order_by(Book.id.desc()).first()
    if not row: return None
    return {'id':row.id,'title':row.title,'author':row.author,'description':row.description,'cover':row.cover,'available_copies':available_count(row),'purchase_url':row.purchase_url}

@app.get('/api/categories')
def public_categories(db:Session=Depends(get_db)):
    return [{'id':c.id,'name':c.name,'parent_id':c.parent_id} for c in db.query(Category).order_by(Category.name).all()]
