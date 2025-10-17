from datetime import datetime, date
from typing import Optional

from sqlalchemy import (
    Column,
    Integer,
    String,
    Float,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Text,
    UniqueConstraint,
    Index,
)
from sqlalchemy.orm import relationship
from werkzeug.security import generate_password_hash, check_password_hash
from flask_login import UserMixin

from database import Base


class Student(UserMixin, Base):
    __tablename__ = "students"

    id = Column(Integer, primary_key=True)
    name = Column(String(120), nullable=False)
    email = Column(String(120), nullable=False, unique=True, index=True)
    password_hash = Column(String(255), nullable=False)

    gender = Column(String(20), nullable=True)
    marks_percentage = Column(Float, nullable=True)

    tenth_doc = Column(String(255), nullable=True)
    inter_doc = Column(String(255), nullable=True)

    # Overall verification (both docs verified)
    verified = Column(Boolean, default=False, nullable=False)

    # Per-document verification state (practical for UX/workflow)
    tenth_verified = Column(Boolean, default=False, nullable=False)
    inter_verified = Column(Boolean, default=False, nullable=False)

    applications = relationship("Application", back_populates="student", cascade="all, delete-orphan")
    verifications = relationship("DocumentVerification", back_populates="student", cascade="all, delete-orphan")
    reminders = relationship("ReminderLog", back_populates="student", cascade="all, delete-orphan")

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    def get_id(self):  # Flask-Login
        return str(self.id)


class Scholarship(Base):
    __tablename__ = "scholarships"

    id = Column(Integer, primary_key=True)
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=False)
    eligibility = Column(Text, nullable=False)
    deadline = Column(Date, nullable=False)
    benefit = Column(String(200), nullable=False)

    min_percent = Column(Float, nullable=False, default=0.0)
    gender_restriction = Column(String(20), nullable=True)  # e.g., "Female" or None

    applications = relationship("Application", back_populates="scholarship", cascade="all, delete-orphan")


class Application(Base):
    __tablename__ = "applications"
    __table_args__ = (
        UniqueConstraint("student_id", "scholarship_id", name="uq_student_scholarship"),
        Index("ix_applications_student", "student_id"),
    )

    id = Column(Integer, primary_key=True)
    student_id = Column(Integer, ForeignKey("students.id"), nullable=False)
    scholarship_id = Column(Integer, ForeignKey("scholarships.id"), nullable=False)
    applied_on = Column(DateTime, nullable=False, default=datetime.utcnow)
    status = Column(String(50), nullable=False, default="applied")
    notes = Column(Text, nullable=True)

    student = relationship("Student", back_populates="applications")
    scholarship = relationship("Scholarship", back_populates="applications")


class DocumentVerification(Base):
    __tablename__ = "document_verifications"

    id = Column(Integer, primary_key=True)
    student_id = Column(Integer, ForeignKey("students.id"), nullable=False)
    doc_type = Column(String(20), nullable=False)  # "tenth" or "inter"

    valid = Column(Boolean, default=False, nullable=False)
    name_match = Column(Boolean, default=False, nullable=False)

    extracted_name = Column(String(255), nullable=True)
    document_title = Column(String(255), nullable=True)
    board = Column(String(120), nullable=True)
    year = Column(String(20), nullable=True)
    confidence = Column(String(20), nullable=True)

    notes = Column(Text, nullable=True)
    raw_text = Column(Text, nullable=True)

    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    student = relationship("Student", back_populates="verifications")


class ReminderLog(Base):
    __tablename__ = "reminder_logs"
    __table_args__ = (
        UniqueConstraint("student_id", "scholarship_id", name="uq_reminder_student_scholarship"),
        Index("ix_reminders_student", "student_id"),
    )

    id = Column(Integer, primary_key=True)
    student_id = Column(Integer, ForeignKey("students.id"), nullable=False)
    scholarship_id = Column(Integer, ForeignKey("scholarships.id"), nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    student = relationship("Student", back_populates="reminders")
