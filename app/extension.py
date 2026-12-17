"""
Step 3: Shared Flask helper objects (extensions).
We create them here without attaching them to an app yet so any file
can import `db`, `bcrypt`, `login_manager`, or `csrf` without circular import errors.
"""

from flask_bcrypt import Bcrypt
from flask_login import LoginManager
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect

# Database manager (talks to SQLite or MySQL)
db = SQLAlchemy()

# Password hasher (turns plain passwords into safe hashes)
bcrypt = Bcrypt()

# Login session manager (remembers who is signed in)
login_manager = LoginManager()
login_manager.login_view = "login"
login_manager.login_message = "Please sign in to continue."
login_manager.login_message_category = "error"

# Form and AJAX security guard (checks CSRF tokens)
csrf = CSRFProtect()
