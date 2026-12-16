
import calendar
import itertools

from flask import (
    Flask,
    render_template,
    request,
    redirect,
    url_for,
    flash,
    jsonify,
    abort
)

app = Flask(__name__)
app.secret_key = 'preview-only'

# -------------------- SAMPLE DATA --------------------

DIVISIONS = ['MCA-A', 'MCA-B']

NAMES = [
    'Ayush Bhoir',
    'Viraj Deshpande',
    'Ananya Kulkarni',
    'Rohan Patil',
    'Sneha Joshi'
]

TIMES = [
    '09:02 AM',
    '09:04 AM',
    '09:06 AM',
    '09:17 AM',
    '09:08 AM'
]

# Sample student records
USERS = [
    dict(
        id=i + 1,
        name=name,
        email=name.lower().replace(' ', '.') + '@imcc.edu.in',
        roll_no=f'MCA{i + 1:03}',
        division='MCA-A',
        samples=5 if i != 4 else 3,
        is_active=i != 3,
        registered_at='02 Aug 2026'
    )
    for i, name in enumerate(NAMES)
]

# Sample attendance records
LOGS = [
    dict(
        name=name,
        roll_no=f'MCA{i + 1:03}',
        division='MCA-A',
        date='27 Nov 2026',
        time=TIMES[i],
        status='late' if i == 3 else 'present'
    )
    for i, name in enumerate(NAMES)
]

# Dashboard statistics
STATS = dict(
    total=120,
    present=98,
    absent=22,
    late=6,
    division='MCA-A'
)

# Stores the live attendance session status
LIVE = {'on': False}

# -------------------- COMMON TEMPLATE DATA --------------------

# These variables are available in all HTML templates
@app.context_processor
def ctx():
    return dict(
        session_user={'name': 'Administrator'},
        academic_year='2026–27'
    )

