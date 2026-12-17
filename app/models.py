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


