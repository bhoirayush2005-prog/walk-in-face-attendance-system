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


@app.route('/admin/users/<int:user_id>/edit', methods=['POST'])
def admin_user_edit(user_id):
    # Confirm an edit and return to the edited student's detail page.
    flash('Student details updated.', 'success')
    return redirect(
        url_for('admin_user_detail', user_id=user_id)
    )


@app.route('/admin/users/<int:user_id>/toggle', methods=['POST'])
def admin_user_toggle(user_id):
    # Confirm a status change and return to the student's detail page.
    flash('Status changed.', 'success')
    return redirect(
        url_for('admin_user_detail', user_id=user_id)
    )


@app.route('/admin/reports')
def admin_reports():
    # Display the preview report rows and selected filters.
    return render_template(
        'admin/reports.html',
        rows=LOGS,
        total=len(LOGS),
        date_from='2026-11-01',
        date_to='2026-11-27',
        division=request.args.get('division'),
        divisions=DIVISIONS,
    )


@app.route('/admin/reports/download/<format>')
def admin_reports_download(format):
    # This preview endpoint indicates that export is implemented by the backend.
    return 'Backend: return the .xlsx/.pdf file here', 501


# ---------------------------------------------------------------------------
# Live attendance routes
# ---------------------------------------------------------------------------

@app.route('/admin/live')
def admin_live():
    # Include live-session details only when a session is active.
    s = (
        dict(
            division='MCA-A',
            date='27 Nov 2026',
            started='09:00 AM',
        )
        if LIVE['on']
        else None
    )

    return render_template(
        'admin/live.html',
        live_session=s,
        checkins=LOGS[:4],
        stats=STATS,
    )


@app.route('/admin/live/start', methods=['POST'])
def admin_live_start():
    LIVE['on'] = True
    return redirect(url_for('admin_live'))


@app.route('/admin/live/stop', methods=['POST'])
def admin_live_stop():
    LIVE['on'] = False
    flash('Session ended.', 'success')
    return redirect(url_for('admin_dashboard'))


# ---------------------------------------------------------------------------
# Face-processing preview endpoint
# ---------------------------------------------------------------------------

_seq = itertools.cycle(
    [
        'no_face',
        'waiting_for_blink',
        'marked',
        'no_face',
        'waiting_for_blink',
        'unknown',
        'waiting_for_blink',
        'already_marked',
    ]
)
_who = itertools.cycle(NAMES)


@app.route('/attendance/process-frame', methods=['POST'])
def process_frame():
    s = next(_seq)

    # A successful or duplicate match includes the mock attendance details.
    if s in ('marked', 'already_marked'):
        n = next(_who) if s == 'marked' else NAMES[0]
        return jsonify(
            status=s,
            name=n,
            roll_no='MCA001',
            division='MCA-A',
            time='09:12 AM',
            match=99.2,
            attendance='present',
            present_count=99,
            late_count=6,
        )

    # Intermediate states such as no face or unknown face use only status.
    return jsonify(status=s)


# ---------------------------------------------------------------------------
# Student attendance route
# ---------------------------------------------------------------------------

@app.route('/student/attendance')
def student_attendance():
    ym = request.args.get('month', '2026-11')
    y, m = map(int, ym.split('-'))

    # Determine the number of cells needed for the selected month.
    first, days = calendar.monthrange(y, m)
    miss, late = {5, 18}, {12, 24}
    cells = [None] * first

    for d in range(1, days + 1):
        wd = calendar.weekday(y, m, d) < 5
        st = (
            None
            if not wd
            or (
                (y, m) == (2026, 11)
                and d > 27
            )
            or (y, m) > (2026, 11)
            else (
                'absent'
                if d in miss
                else (
                    'late'
                    if d in late
                    else 'present'
                )
            )
        )
        cells.append(dict(day=d, status=st))

    # Complete the calendar grid and calculate the preview summary.
    cells += [None] * (-len(cells) % 7)
    c = [
        x['status']
        for x in cells
        if x and x['status']
    ]
    att = c.count('present') + c.count('late')

    summary = dict(
        total=len(c),
        attended=att,
        present=att,
        absent=c.count('absent'),
        late=c.count('late'),
        pct=(
            round(att / len(c) * 100)
            if c
            else 0
        ),
    )

    months = [
        dict(value=v, label=l)
        for v, l in [
            ('2026-11', 'November 2026'),
            ('2026-10', 'October 2026'),
            ('2026-09', 'September 2026'),
        ]
    ]

    return render_template(
        'student/attendance.html',
        user=USERS[0],
        month=ym,
        months=months,
        month_label=calendar.month_name[m] + f' {y}',
        cells=cells,
        summary=summary,
        requirement=75,
    )


# ---------------------------------------------------------------------------
# Custom HTTP error pages
# ---------------------------------------------------------------------------

for code, title, msg in [
    (
        403,
        'Access denied',
        'You don’t have permission to view this page.',
    ),
    (
        404,
        'Page not found',
        'The page you’re looking for doesn’t exist or was moved.',
    ),
    (
        500,
        'Something went wrong',
        'An unexpected error occurred. Please try again.',
    ),
]:
    app.register_error_handler(
        code,
        lambda e, c=code, t=title, m=msg: (
            render_template(
                'errors/error.html',
                code=c,
                title=t,
                message=m,
            ),
            c,
        ),
    )


# ---------------------------------------------------------------------------
# Development server entry point
# ---------------------------------------------------------------------------

if __name__ == '__main__':
    app.run(debug=True)