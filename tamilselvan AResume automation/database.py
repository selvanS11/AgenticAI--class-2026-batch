"""
database.py - Database models and operations
"""

import os
from datetime import datetime
from sqlalchemy import create_engine, Column, Integer, String, Text, DateTime, LargeBinary
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from werkzeug.security import generate_password_hash, check_password_hash

Base = declarative_base()

class User(Base):
    __tablename__ = 'users'
    
    id = Column(Integer, primary_key=True)
    user_name = Column(String(100), nullable=False)
    email = Column(String(100), unique=True, nullable=False)
    password = Column(String(200), nullable=False)
    phone = Column(String(20))
    user_role = Column(String(100))
    skills = Column(Text)
    resume_text = Column(Text)
    resume_pdf = Column(LargeBinary)
    job_title = Column(String(100))
    location = Column(String(100))
    created_at = Column(DateTime, default=datetime.utcnow)

class AppliedJob(Base):
    __tablename__ = 'applied_jobs'
    
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, nullable=False)
    job_title = Column(String(200), nullable=False)
    company = Column(String(200), nullable=False)
    job_link = Column(String(500))
    status = Column(String(50), default='Applied')
    applied_at = Column(DateTime, default=datetime.utcnow)

class DataBase:
    def __init__(self):
        db_url = os.getenv('DATABASE_URL', 'sqlite:///./jobapp.db')
        self.engine = create_engine(db_url)
        Base.metadata.create_all(self.engine)
        Session = sessionmaker(bind=self.engine)
        self.session = Session()
    
    def save_user(self, name, password, role, email, phone=None, pdf_bytes=None, resume_text=None, skills=None):
        """Create or update user"""
        user = self.session.query(User).filter_by(email=email).first()
        
        # Clean resume_text - remove NUL characters
        if resume_text:
            resume_text = resume_text.replace('\x00', '').strip()
        
        if user:
            print(f"[DEBUG SAVE] Updating existing user: {email}")
            user.user_name = name
            if password and ':' not in password:
                # Only hash if it's not already hashed
                user.password = generate_password_hash(password)
                print(f"[DEBUG SAVE] Password hashed: {user.password[:30]}...")
            user.user_role = role
            user.phone = phone
            if pdf_bytes:
                user.resume_pdf = pdf_bytes
            if resume_text:
                user.resume_text = resume_text
            if skills:
                user.skills = skills
        else:
            print(f"[DEBUG SAVE] Creating new user: {email}")
            hashed_pw = generate_password_hash(password)
            print(f"[DEBUG SAVE] Password hashed: {hashed_pw[:30]}...")
            user = User(
                user_name=name,
                email=email,
                password=hashed_pw,
                phone=phone,
                user_role=role,
                resume_pdf=pdf_bytes,
                resume_text=resume_text,
                skills=skills
            )
            self.session.add(user)
        
        self.session.commit()
        print(f"[DEBUG SAVE] User saved successfully: {email}")
        return user
    
    def verify_login(self, email, password):
        """Verify user login credentials"""
        user = self.session.query(User).filter_by(email=email.strip()).first()
        if not user:
            print(f"[DEBUG] User not found for email: {email}")
            return {"success": False, "error": "email_not_found"}
        
        if not user.password:
            print(f"[DEBUG] User password is empty")
            return {"success": False, "error": "invalid_password"}
        
        print(f"[DEBUG] Stored password starts with: {user.password[:20]}...")
        
        # Check if password is hashed (starts with scrypt:, pbkdf2:, etc.)
        if ':' in user.password and user.password.split(':')[0] in ['scrypt', 'pbkdf2', 'argon2']:
            # Hashed password - use check_password_hash (works with all hash types)
            result = check_password_hash(user.password, password)
            print(f"[DEBUG] Password check result: {result}")
            if result:
                return {"success": True, "user": user}
            else:
                return {"success": False, "error": "wrong_password"}
        else:
            # Plain text password (old data) - compare directly and rehash
            if user.password == password:
                user.password = generate_password_hash(password)
                self.session.commit()
                return {"success": True, "user": user}
            else:
                return {"success": False, "error": "wrong_password"}
    
    def get_user_by_email(self, email):
        """Get user by email"""
        return self.session.query(User).filter_by(email=email).first()
    
    def update_search_prefs(self, email, job_title, location):
        """Update user's search preferences"""
        user = self.session.query(User).filter_by(email=email).first()
        if user:
            user.job_title = job_title
            user.location = location
            self.session.commit()
    
    def save_applied_job(self, user_id, job_title, company, job_link, status='Applied'):
        """Save applied job"""
        job = AppliedJob(
            user_id=user_id,
            job_title=job_title,
            company=company,
            job_link=job_link,
            status=status
        )
        self.session.add(job)
        self.session.commit()
        return job
    
    def get_applied_jobs(self, user_id):
        """Get all applied jobs for a user"""
        return self.session.query(AppliedJob).filter_by(user_id=user_id).order_by(AppliedJob.applied_at.desc()).all()
    
    def update_job_status(self, job_id, status):
        """Update job application status"""
        job = self.session.query(AppliedJob).filter_by(id=job_id).first()
        if job:
            job.status = status
            self.session.commit()
    
    def reset_password(self, email, new_password):
        """Reset user password"""
        user = self.session.query(User).filter_by(email=email).first()
        if user:
            user.password = generate_password_hash(new_password)
            self.session.commit()
            return True
        return False

    def delete_user(self, email):
        """Delete user and all their associated data (applied jobs)"""
        try:
            user = self.session.query(User).filter_by(email=email).first()
            if user:
                # 1. First delete all applied jobs for this user
                self.session.query(AppliedJob).filter_by(user_id=user.id).delete()
                
                # 2. Then delete the user account
                self.session.delete(user)
                self.session.commit()
                print(f"[DEBUG DELETE] User and jobs deleted for: {email}")
                return True
            return False
        except Exception as e:
            self.session.rollback()
            print(f"[DEBUG DELETE] Error: {str(e)}")
            return False
