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


class FaceEncoding(db.Model):
    """Stores one 128-number face vector for one pose of a student."""

    __tablename__ = "face_encodings"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    pose_name = db.Column(db.String(50), nullable=False, default="Look straight")
    # We save the 128 numbers as JSON text; at startup we load them into fast RAM
    vector_json = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)

    def set_vector(self, values):
        self.vector_json = json.dumps([round(float(x), 6) for x in values])

    def get_vector(self):
        return json.loads(self.vector_json)


class AttendanceLog(db.Model):
    """Stores one attendance entry per student per day."""

    __tablename__ = "attendance_logs"
    __table_args__ = (
        # Safety net: the database itself blocks duplicate attendance on the same day
        db.UniqueConstraint("user_id", "attendance_date", name="uq_user_attendance_date"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    attendance_date = db.Column(db.Date, default=date.today, nullable=False, index=True)
    check_in_time = db.Column(db.Time, nullable=False)
    status = db.Column(db.String(16), nullable=False, default="present")  # 'present' or 'late'
    match_confidence = db.Column(db.Float, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)


class LiveSession(db.Model):
    """Tracks whether the admin has turned ON the live camera kiosk."""

    __tablename__ = "live_sessions"

    id = db.Column(db.Integer, primary_key=True)
    division = db.Column(db.String(32), nullable=False, default="All Divisions")
    session_date = db.Column(db.Date, default=date.today, nullable=False)
    started_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    ended_at = db.Column(db.DateTime, nullable=True)
    is_active = db.Column(db.Boolean, default=True, nullable=False, index=True)
