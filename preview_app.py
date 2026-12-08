"""THROWAWAY preview server.

Uses fake data so the templates can be previewed without a real backend.
The real backend should keep the same endpoint names and template variables.
"""

# Standard library imports
import calendar
import itertools

# Flask imports
from flask import (
    Flask,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)


# ---------------------------------------------------------------------------
# Application setup
# ---------------------------------------------------------------------------

app = Flask(__name__)
app.secret_key = 'preview-only'


# ---------------------------------------------------------------------------
# Preview data
# ---------------------------------------------------------------------------

DIVISIONS = ['MCA-A', 'MCA-B']

NAMES = [
    'Ayush Bhoir',
    'Viraj Deshpande',
    'Ananya Kulkarni',
    'Rohan Patil',
    'Sneha Joshi',
]

USERS = [
    dict(
        id=i + 1,
        name=n,
        email=n.lower().replace(' ', '.') + '@imcc.edu.in',
        roll_no=f'MCA{i+1:03}',
        division='MCA-A',
        samples=5 if i != 4 else 3,
        is_active=i != 3,
        registered_at='02 Aug 2026',
    )
    for i, n in enumerate(NAMES)
]

TIMES = [
    '09:02 AM',
    '09:04 AM',
    '09:06 AM',
    '09:17 AM',
    '09:08 AM',
]

LOGS = [
    dict(
        name=n,
        roll_no=f'MCA{i+1:03}',
        division='MCA-A',
        date='27 Nov 2026',
        time=TIMES[i],
        status='late' if i == 3 else 'present',
    )
    for i, n in enumerate(NAMES)
]

LIVE = {'on': False}

STATS = dict(
    total=120,
    present=98,
    absent=22,
    late=6,
    division='MCA-A',
)


