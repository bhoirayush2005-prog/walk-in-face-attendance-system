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


# ---------------------------------------------------------------------------
# Shared template context
# ---------------------------------------------------------------------------

@app.context_processor
def ctx():
    # Make these values available to every rendered template.
    return dict(
        session_user={'name': 'Administrator'},
        academic_year='2026–27',
    )


# ---------------------------------------------------------------------------
# Authentication routes
# ---------------------------------------------------------------------------

@app.route('/')
def index():
    # Send the root URL to the login page.
    return redirect(url_for('login'))


@app.route('/login', methods=['GET', 'POST'])
def login():
    role = request.values.get('role', 'student')

    if request.method == 'POST':
        if (
            not request.form['identifier']
            or request.form['password'] in ('', 'wrong')
        ):
            flash(
                'Invalid credentials. Check your '
                + (
                    'username'
                    if role == 'admin'
                    else 'email'
                )
                + ' and password.',
                'error',
            )
            return render_template(
                'auth/login.html',
                role=role,
                identifier=request.form['identifier'],
            )

        # Administrators open the dashboard; all others open student attendance.
        return redirect(
            url_for(
                'admin_dashboard'
                if role == 'admin'
                else 'student_attendance'
            )
        )

    return render_template('auth/login.html', role=role)


@app.route('/logout')
def logout():
    # Redirect the user to the login page after logout.
    return redirect(url_for('login'))


@app.route('/forgot-password', methods=['GET', 'POST'])
def forgot_password():
    if request.method == 'POST':
        # Display the reset-confirmation page using the submitted email.
        return render_template(
            'auth/reset_sent.html',
            email=request.form['email'],
        )

    return render_template('auth/forgot.html')


@app.route('/reset-password/<token>', methods=['GET', 'POST'])
def reset_password(token):
    if token == 'expired':
        # Show the expired-reset state for this preview token.
        return render_template(
            'auth/reset_password.html',
            expired=True,
        )

    if request.method == 'POST':
        flash('Password updated. Please sign in.', 'success')
        return redirect(url_for('login'))

    return render_template('auth/reset_password.html')


# ---------------------------------------------------------------------------
# Administrator dashboard routes
# ---------------------------------------------------------------------------

@app.route('/admin/dashboard')
def admin_dashboard():
    # Display attendance statistics and today's recent activity.
    return render_template(
        'admin/dashboard.html',
        stats=STATS,
        recent=LOGS,
        today='27 Nov 2026',
        live_active=LIVE['on'],
    )


@app.route('/admin/register', methods=['GET', 'POST'])
def admin_register():
    if request.method == 'POST':
        d = request.get_json()

        # Preview duplicate-roll-number validation.
        if d['roll_no'].upper() == 'MCA001':
            return jsonify(
                status='error',
                errors={
                    'roll_no': 'This roll number is already registered.'
                },
            )

        # Return the newly submitted student details for the preview UI.
        return jsonify(
            status='ok',
            user=dict(
                name=d['name'],
                roll_no=d['roll_no'],
                division=d['division'],
                email=d['email'],
            ),
        )

    return render_template(
        'admin/register.html',
        divisions=DIVISIONS,
    )


@app.route('/admin/capture-face', methods=['POST'])
def admin_capture_face():
    # Return a fixed-size placeholder face encoding.
    return jsonify(status='ok', encoding=[0.0] * 128)


@app.route('/admin/save-encoding', methods=['POST'])
def admin_save_encoding():
    # Confirm that the preview face encoding was saved.
    return jsonify(status='ok')


@app.route('/admin/users')
def admin_users():
    # Filter users using the optional search query.
    q = request.args.get('q', '').lower()
    users = [
        u
        for u in USERS
        if q in (
            u['name'] + u['roll_no'] + u['email']
        ).lower()
    ]

    return render_template(
        'admin/users.html',
        users=users,
        total=120 if not q else len(users),
        page=int(request.args.get('page', 1)),
        pages=24 if not q else 1,
        q=q,
        division=request.args.get('division'),
        divisions=DIVISIONS,
    )


@app.route('/admin/users/<int:user_id>')
def admin_user_detail(user_id):
    u = next(
        (x for x in USERS if x['id'] == user_id),
        None,
    ) or abort(404)

    # Show one student's profile and recent attendance entries.
    return render_template(
        'admin/user_detail.html',
        u=u,
        logs=[
            dict(
                date='27 Nov 2026',
                time=TIMES[0],
                status='present',
            ),
            dict(
                date='26 Nov 2026',
                time=TIMES[3],
                status='late',
            ),
        ],
        divisions=DIVISIONS,
    )

