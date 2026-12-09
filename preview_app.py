
"""
THROWAWAY PREVIEW SERVER

Fake data so you can click through every template.
Your real backend replaces this file.

It must provide the same endpoint names and pass the same
template variables (see the comment at the top of each template).
"""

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


# ==========================================================
# 1. APPLICATION CONFIGURATION
# ==========================================================

app = Flask(__name__)
app.secret_key = 'preview-only'


# ==========================================================
# 2. SAMPLE DATA
# ==========================================================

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

# Student records
USERS = [
    dict(
        id=i + 1,
        name=n,
        email=n.lower().replace(' ', '.') + '@imcc.edu.in',
        roll_no=f'MCA{i + 1:03}',
        division='MCA-A',
        samples=5 if i != 4 else 3,
        is_active=i != 3,
        registered_at='02 Aug 2026'
    )
    for i, n in enumerate(NAMES)
]

# Attendance records
LOGS = [
    dict(
        name=n,
        roll_no=f'MCA{i + 1:03}',
        division='MCA-A',
        date='27 Nov 2026',
        time=TIMES[i],
        status='late' if i == 3 else 'present'
    )
    for i, n in enumerate(NAMES)
]

LIVE = {'on': False}

STATS = dict(
    total=120,
    present=98,
    absent=22,
    late=6,
    division='MCA-A'
)


# ==========================================================
# 3. GLOBAL TEMPLATE VARIABLES
# ==========================================================

@app.context_processor
def ctx():
    return dict(
        session_user={'name': 'Administrator'},
        academic_year='2026–27'
    )



