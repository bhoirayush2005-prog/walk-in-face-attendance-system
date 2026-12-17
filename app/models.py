"""
Step 4: Database tables (models).
Each class below becomes one table in SQLite (or MySQL).
"""

from datetime import date, datetime
import json

from flask_login import UserMixin

from app.extensions import bcrypt, db


class Admin(UserMixin, db.Model):
    """Stores administrator accounts who manage students and live sessions."""

    __tablename__ = "admins"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, nullable=False, index=True)
    name = db.Column(db.String(120), nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)

    @property
    def role(self):
        return "admin"

    def get_id(self):
        # Prefix with "admin:" so Flask-Login never mixes up Admin ID 1 and Student ID 1
        return f"admin:{self.id}"

    def set_password(self, raw_password):
        self.password_hash = bcrypt.generate_password_hash(raw_password).decode("utf-8")

    def check_password(self, raw_password):
        return bcrypt.check_password_hash(self.password_hash, raw_password)


"""
Step 4: Database tables (models).
Each class below becomes one table in SQLite (or MySQL).
"""

from datetime import date, datetime
import json

from flask_login import UserMixin

from app.extensions import bcrypt, db


class Admin(UserMixin, db.Model):
    """Stores administrator accounts who manage students and live sessions."""

    __tablename__ = "admins"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, nullable=False, index=True)
    name = db.Column(db.String(120), nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)

    @property
    def role(self):
        return "admin"

    def get_id(self):
        # Prefix with "admin:" so Flask-Login never mixes up Admin ID 1 and Student ID 1
        return f"admin:{self.id}"

    def set_password(self, raw_password):
        self.password_hash = bcrypt.generate_password_hash(raw_password).decode("utf-8")

    def check_password(self, raw_password):
        return bcrypt.check_password_hash(self.password_hash, raw_password)


class User(UserMixin, db.Model):
    """Stores registered students."""

    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    roll_no = db.Column(db.String(32), unique=True, nullable=False, index=True)
    email = db.Column(db.String(150), unique=True, nullable=False, index=True)
    division = db.Column(db.String(32), nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    is_active_student = db.Column(db.Boolean, default=True, nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)

    # Link to this student's face vectors and attendance records
    encodings = db.relationship(
        "FaceEncoding",
        backref="user",
        lazy="select",
        cascade="all, delete-orphan",
    )
    attendance_logs = db.relationship(
        "AttendanceLog",
        backref="user",
        lazy="dynamic",
        cascade="all, delete-orphan",
    )

    @property
    def role(self):
        return "student"

    @property
    def is_active(self):
        # Required by Flask-Login; keep students able to log in to view history
        return True

    def get_id(self):
        # Prefix with "student:" so Flask-Login knows this is a student
        return f"student:{self.id}"

    def set_password(self, raw_password):
        self.password_hash = bcrypt.generate_password_hash(raw_password).decode("utf-8")

    def check_password(self, raw_password):
        return bcrypt.check_password_hash(self.password_hash, raw_password)



