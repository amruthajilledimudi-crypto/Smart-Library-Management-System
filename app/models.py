from datetime import datetime, date
from sqlalchemy import String, Integer, Float, Boolean, DateTime, Date, ForeignKey, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database import Base

class User(Base):
    __tablename__='users'
    id: Mapped[int]=mapped_column(primary_key=True)
    name: Mapped[str]=mapped_column(String(120))
    email: Mapped[str]=mapped_column(String(180), unique=True, index=True)
    password_hash: Mapped[str]=mapped_column(String(255))
    role: Mapped[str]=mapped_column(String(20), default='user')
    status: Mapped[str]=mapped_column(String(20), default='pending')
    phone: Mapped[str]=mapped_column(String(30), default='')
    created_at: Mapped[datetime]=mapped_column(DateTime, default=datetime.utcnow)
    password_changed_at: Mapped[datetime|None]=mapped_column(DateTime, nullable=True)

class Category(Base):
    __tablename__='categories'
    id: Mapped[int]=mapped_column(primary_key=True)
    name: Mapped[str]=mapped_column(String(80), unique=True)
    description: Mapped[str]=mapped_column(Text, default='')
    parent_id: Mapped[int|None]=mapped_column(ForeignKey('categories.id'), nullable=True)

class Book(Base):
    __tablename__='books'
    id: Mapped[int]=mapped_column(primary_key=True)
    title: Mapped[str]=mapped_column(String(220), index=True)
    author: Mapped[str]=mapped_column(String(160), index=True)
    isbn: Mapped[str]=mapped_column(String(30), unique=True, index=True)
    publisher: Mapped[str]=mapped_column(String(160), default='')
    year: Mapped[int]=mapped_column(Integer, default=2024)
    description: Mapped[str]=mapped_column(Text, default='')
    cover: Mapped[str]=mapped_column(String(255), default='')
    price: Mapped[float]=mapped_column(Float, default=0)
    purchase_url: Mapped[str]=mapped_column(String(600), default='')
    genre: Mapped[str]=mapped_column(String(100), default='')
    category_id: Mapped[int|None]=mapped_column(ForeignKey('categories.id'), nullable=True)
    active: Mapped[bool]=mapped_column(Boolean, default=True)
    featured: Mapped[bool]=mapped_column(Boolean, default=False)
    category: Mapped[Category|None]=relationship()
    copies: Mapped[list['BookCopy']]=relationship(back_populates='book', cascade='all, delete-orphan')

class BookCopy(Base):
    __tablename__='book_copies'
    id: Mapped[int]=mapped_column(primary_key=True)
    book_id: Mapped[int]=mapped_column(ForeignKey('books.id'))
    barcode: Mapped[str]=mapped_column(String(60), unique=True)
    status: Mapped[str]=mapped_column(String(20), default='available')
    condition: Mapped[str]=mapped_column(String(30), default='good')
    book: Mapped[Book]=relationship(back_populates='copies')

class Loan(Base):
    __tablename__='loans'
    id: Mapped[int]=mapped_column(primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey('users.id'))
    copy_id: Mapped[int]=mapped_column(ForeignKey('book_copies.id'))
    requested_at: Mapped[datetime]=mapped_column(DateTime, default=datetime.utcnow)
    issued_at: Mapped[date|None]=mapped_column(Date, nullable=True)
    due_date: Mapped[date|None]=mapped_column(Date, nullable=True)
    returned_at: Mapped[date|None]=mapped_column(Date, nullable=True)
    status: Mapped[str]=mapped_column(String(20), default='requested')
    extension_requested: Mapped[bool]=mapped_column(Boolean, default=False)
    extension_count: Mapped[int]=mapped_column(Integer, default=0)
    copy: Mapped[BookCopy]=relationship()
    user: Mapped[User]=relationship()

class Reservation(Base):
    __tablename__='reservations'
    id: Mapped[int]=mapped_column(primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey('users.id'))
    book_id: Mapped[int]=mapped_column(ForeignKey('books.id'))
    created_at: Mapped[datetime]=mapped_column(DateTime, default=datetime.utcnow)
    expires_at: Mapped[date|None]=mapped_column(Date, nullable=True)
    status: Mapped[str]=mapped_column(String(20), default='waiting')
    user: Mapped[User]=relationship(); book: Mapped[Book]=relationship()

class Fine(Base):
    __tablename__='fines'
    id: Mapped[int]=mapped_column(primary_key=True)
    loan_id: Mapped[int]=mapped_column(ForeignKey('loans.id'))
    user_id: Mapped[int]=mapped_column(ForeignKey('users.id'))
    amount: Mapped[float]=mapped_column(Float)
    status: Mapped[str]=mapped_column(String(20), default='unpaid')
    reason: Mapped[str]=mapped_column(String(250), default='Overdue')
    created_at: Mapped[datetime]=mapped_column(DateTime, default=datetime.utcnow)

class Wishlist(Base):
    __tablename__='wishlist'; __table_args__=(UniqueConstraint('user_id','book_id'),)
    id: Mapped[int]=mapped_column(primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey('users.id'))
    book_id: Mapped[int]=mapped_column(ForeignKey('books.id'))
    book: Mapped[Book]=relationship()

class Review(Base):
    __tablename__='reviews'; __table_args__=(UniqueConstraint('user_id','book_id'),)
    id: Mapped[int]=mapped_column(primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey('users.id'))
    book_id: Mapped[int]=mapped_column(ForeignKey('books.id'))
    rating: Mapped[int]=mapped_column(Integer)
    body: Mapped[str]=mapped_column(Text, default='')
    created_at: Mapped[datetime]=mapped_column(DateTime, default=datetime.utcnow)
    user: Mapped[User]=relationship()

class Notification(Base):
    __tablename__='notifications'
    id: Mapped[int]=mapped_column(primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey('users.id'))
    title: Mapped[str]=mapped_column(String(160))
    message: Mapped[str]=mapped_column(Text)
    read: Mapped[bool]=mapped_column(Boolean, default=False)
    created_at: Mapped[datetime]=mapped_column(DateTime, default=datetime.utcnow)

class ReadingGoal(Base):
    __tablename__='reading_goals'
    id: Mapped[int]=mapped_column(primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey('users.id'))
    year: Mapped[int]=mapped_column(Integer)
    target: Mapped[int]=mapped_column(Integer)

class ReadingActivity(Base):
    __tablename__='reading_activities'
    id: Mapped[int]=mapped_column(primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey('users.id'))
    book_id: Mapped[int]=mapped_column(ForeignKey('books.id'))
    completed_on: Mapped[date]=mapped_column(Date, default=date.today)

class Announcement(Base):
    __tablename__='announcements'
    id: Mapped[int]=mapped_column(primary_key=True)
    title: Mapped[str]=mapped_column(String(180))
    message: Mapped[str]=mapped_column(Text)
    created_at: Mapped[datetime]=mapped_column(DateTime, default=datetime.utcnow)

class AuditLog(Base):
    __tablename__='audit_logs'
    id: Mapped[int]=mapped_column(primary_key=True)
    actor_id: Mapped[int|None]=mapped_column(Integer, nullable=True)
    action: Mapped[str]=mapped_column(String(160))
    detail: Mapped[str]=mapped_column(Text, default='')
    created_at: Mapped[datetime]=mapped_column(DateTime, default=datetime.utcnow)

class Setting(Base):
    __tablename__='settings'
    id: Mapped[int]=mapped_column(primary_key=True)
    key: Mapped[str]=mapped_column(String(100), unique=True)
    value: Mapped[str]=mapped_column(String(500))

# Extended specification models
class ReviewReport(Base):
    __tablename__='review_reports'
    id: Mapped[int]=mapped_column(primary_key=True)
    review_id: Mapped[int]=mapped_column(ForeignKey('reviews.id'))
    reporter_id: Mapped[int]=mapped_column(ForeignKey('users.id'))
    reason: Mapped[str]=mapped_column(String(500))
    status: Mapped[str]=mapped_column(String(20), default='open')
    created_at: Mapped[datetime]=mapped_column(DateTime, default=datetime.utcnow)

class UserPreference(Base):
    __tablename__='user_preferences'
    id: Mapped[int]=mapped_column(primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey('users.id'), unique=True)
    email_notifications: Mapped[bool]=mapped_column(Boolean, default=False)
    in_app_notifications: Mapped[bool]=mapped_column(Boolean, default=True)
    theme: Mapped[str]=mapped_column(String(10), default='light')
    preferred_categories: Mapped[str]=mapped_column(Text, default='')

class RecentlyViewed(Base):
    __tablename__='recently_viewed'
    id: Mapped[int]=mapped_column(primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey('users.id'))
    book_id: Mapped[int]=mapped_column(ForeignKey('books.id'))
    viewed_at: Mapped[datetime]=mapped_column(DateTime, default=datetime.utcnow)

class ReadingGoalPeriod(Base):
    __tablename__='reading_goal_periods'
    id: Mapped[int]=mapped_column(primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey('users.id'))
    year: Mapped[int]=mapped_column(Integer)
    month: Mapped[int]=mapped_column(Integer, default=0) # 0 = yearly
    target: Mapped[int]=mapped_column(Integer)
    __table_args__=(UniqueConstraint('user_id','year','month'),)

class LoginAttempt(Base):
    __tablename__='login_attempts'
    id: Mapped[int]=mapped_column(primary_key=True)
    email: Mapped[str]=mapped_column(String(180), index=True)
    attempted_at: Mapped[datetime]=mapped_column(DateTime, default=datetime.utcnow)
    succeeded: Mapped[bool]=mapped_column(Boolean, default=False)

class PasswordResetToken(Base):
    __tablename__='password_reset_tokens'
    id: Mapped[int]=mapped_column(primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey('users.id'))
    token_hash: Mapped[str]=mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime]=mapped_column(DateTime)
    used: Mapped[bool]=mapped_column(Boolean, default=False)

class RevokedToken(Base):
    __tablename__='revoked_tokens'
    id: Mapped[int]=mapped_column(primary_key=True)
    jti: Mapped[str]=mapped_column(String(64), unique=True, index=True)
    expires_at: Mapped[datetime]=mapped_column(DateTime)

class ContactEnquiry(Base):
    __tablename__='contact_enquiries'
    id: Mapped[int]=mapped_column(primary_key=True)
    name: Mapped[str]=mapped_column(String(120))
    email: Mapped[str]=mapped_column(String(180))
    message: Mapped[str]=mapped_column(Text)
    status: Mapped[str]=mapped_column(String(20), default='open')
    created_at: Mapped[datetime]=mapped_column(DateTime, default=datetime.utcnow)

class DailyJobRun(Base):
    __tablename__='daily_job_runs'
    id: Mapped[int]=mapped_column(primary_key=True)
    job_name: Mapped[str]=mapped_column(String(80))
    run_date: Mapped[date]=mapped_column(Date)
    completed_at: Mapped[datetime]=mapped_column(DateTime, default=datetime.utcnow)
    __table_args__=(UniqueConstraint('job_name','run_date'),)
