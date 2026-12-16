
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

# -------------------- HOME AND AUTHENTICATION --------------------

# Redirect the home page to login
@app.route('/')
def index():
    return redirect(url_for('login'))

# Login for students and administrators
@app.route('/login', methods=['GET', 'POST'])
def login():

    role = request.values.get('role', 'student')

    if request.method == 'POST':

        identifier = request.form.get('identifier', '').strip()
        password = request.form.get('password', '')

        if not identifier or password in ('', 'wrong'):

            flash(
                'Invalid credentials. Check your ' +
                ('username' if role == 'admin' else 'email') +
                ' and password.',
                'error'
            )

            return render_template(
                'auth/login.html',
                role=role,
                identifier=identifier
            )

        if role == 'admin':
            return redirect(url_for('admin_dashboard'))

        return redirect(url_for('student_attendance'))

    return render_template('auth/login.html', role=role)

# Logout and return to login page
@app.route('/logout')
def logout():
    return redirect(url_for('login'))

# Send password reset confirmation
@app.route('/forgot-password', methods=['GET', 'POST'])
def forgot_password():

    if request.method == 'POST':
        email = request.form.get('email', '').strip()
        if not email:
            return render_template(
                'auth/forgot.html',
                email=email,
                errors={'email': 'Please enter your email address.'}
            )
        return render_template(
            'auth/reset_sent.html',
            email=email
        )

    return render_template('auth/forgot.html')

# Reset the user's password
@app.route('/reset-password/<token>', methods=['GET', 'POST'])
def reset_password(token):

    if token == 'expired':
        return render_template(
            'auth/reset_password.html',
            expired=True
        )

    if request.method == 'POST':
        password = request.form.get('password', '')
        confirm_password = request.form.get('confirm_password', '')
        errors = {}

        if len(password) < 6:
            errors['password'] = 'Use at least 6 characters.'
        if password != confirm_password:
            errors['confirm_password'] = 'Passwords do not match.'

        if errors:
            return render_template('auth/reset_password.html', errors=errors)

        flash('Password updated. Please sign in.', 'success')

        return redirect(url_for('login'))

    return render_template('auth/reset_password.html')

# -------------------- ADMIN DASHBOARD --------------------

@app.route('/admin/dashboard')
def admin_dashboard():

    return render_template(
        'admin/dashboard.html',
        stats=STATS,
        recent=LOGS,
        today='27 Nov 2026',
        live_active=LIVE['on']
    )

# -------------------- STUDENT REGISTRATION --------------------

@app.route('/admin/register', methods=['GET', 'POST'])
def admin_register():

    if request.method == 'POST':

        data = request.get_json(silent=True) or {}
        roll_no = (data.get('roll_no') or '').strip()

        # Check whether the roll number already exists
        if roll_no.upper() == 'MCA001':

            return jsonify(
                status='error',
                errors={
                    'roll_no': 'This roll number is already registered.'
                }
            )

        return jsonify(
            status='ok',
            user=dict(
                name=(data.get('name') or '').strip(),
                roll_no=roll_no,
                division=data.get('division') or DIVISIONS[0],
                email=(data.get('email') or '').strip()
            )
        )

    return render_template(
        'admin/register.html',
        divisions=DIVISIONS
    )

# Capture a student's face and return a sample encoding
@app.route('/admin/capture-face', methods=['POST'])
def admin_capture_face():

    return jsonify(
        status='ok',
        encoding=[0.0] * 128
    )

# Save the captured face encoding
@app.route('/admin/save-encoding', methods=['POST'])
def admin_save_encoding():

    return jsonify(status='ok')

# -------------------- STUDENT MANAGEMENT --------------------

# Display all students with search and pagination
@app.route('/admin/users')
def admin_users():

    raw_query = request.args.get('q', '').strip()
    query = raw_query.lower()
    division = request.args.get('division', '').strip()
    try:
        page = max(1, int(request.args.get('page', 1)))
    except ValueError:
        page = 1

    users = [
        user for user in USERS
        if (not query or query in (
            user['name'] +
            user['roll_no'] +
            user['email']
        ).lower())
        and (not division or user['division'] == division)
    ]

    filtered = bool(query or division)

    return render_template(
        'admin/users.html',
        users=users,
        total=len(users) if filtered else 120,
        page=1 if filtered else page,
        pages=1 if filtered else 24,
        q=raw_query,
        division=division,
        divisions=DIVISIONS
    )

# Display individual student details
@app.route('/admin/users/<int:user_id>')
def admin_user_detail(user_id):

    user = next(
        (x for x in USERS if x['id'] == user_id),
        None
    ) or abort(404)

    logs = [
        dict(
            date='27 Nov 2026',
            time=TIMES[0],
            status='present'
        ),
        dict(
            date='26 Nov 2026',
            time=TIMES[3],
            status='late'
        )
    ]

    return render_template(
        'admin/user_detail.html',
        u=user,
        logs=logs,
        divisions=DIVISIONS
    )

# Update student details
@app.route('/admin/users/<int:user_id>/edit', methods=['POST'])
def admin_user_edit(user_id):

    flash('Student details updated.', 'success')

    return redirect(
        url_for('admin_user_detail', user_id=user_id)
    )

# Activate or deactivate a student
@app.route('/admin/users/<int:user_id>/toggle', methods=['POST'])
def admin_user_toggle(user_id):

    flash('Status changed.', 'success')

    return redirect(
        url_for('admin_user_detail', user_id=user_id)
    )

# -------------------- ATTENDANCE REPORTS --------------------

# Display attendance reports
@app.route('/admin/reports')
def admin_reports():

    date_from = request.args.get('from', '2026-11-01')
    date_to = request.args.get('to', '2026-11-27')
    division = request.args.get('division', '').strip()

    rows = [
        row for row in LOGS
        if not division or row['division'] == division
    ]

    return render_template(
        'admin/reports.html',
        rows=rows,
        total=len(rows),
        date_from=date_from,
        date_to=date_to,
        division=division,
        divisions=DIVISIONS
    )

# Download attendance report
@app.route('/admin/reports/download/<format>')
def admin_reports_download(format):

    return 'Backend: return the .xlsx/.pdf file here', 501

# -------------------- LIVE ATTENDANCE SESSION --------------------

# Display the live attendance page
@app.route('/admin/live')
def admin_live():

    session = None

    if LIVE['on']:
        session = dict(
            division='MCA-A',
            date='27 Nov 2026',
            started='09:00 AM'
        )

    return render_template(
        'admin/live.html',
        live_session=session,
        checkins=LOGS[:4],
        stats=STATS
    )

# Start live attendance
@app.route('/admin/live/start', methods=['POST'])
def admin_live_start():

    LIVE['on'] = True

    return redirect(url_for('admin_live'))

# Stop live attendance
@app.route('/admin/live/stop', methods=['POST'])
def admin_live_stop():

    LIVE['on'] = False

    flash('Session ended.', 'success')

    return redirect(url_for('admin_dashboard'))

# -------------------- FACE RECOGNITION PREVIEW --------------------

# Generate sample responses to simulate face recognition
_seq = itertools.cycle([
    'no_face',
    'waiting_for_blink',
    'marked',
    'no_face',
    'waiting_for_blink',
    'unknown',
    'waiting_for_blink',
    'already_marked'
])

_who = itertools.cycle(NAMES)

# Process webcam frames and return simulated attendance results
@app.route('/attendance/process-frame', methods=['POST'])
def process_frame():

    status = next(_seq)

    if status in ('marked', 'already_marked'):

        if status == 'marked':
            name = next(_who)
        else:
            name = NAMES[0]

        return jsonify(
            status=status,
            name=name,
            roll_no='MCA001',
            division='MCA-A',
            time='09:12 AM',
            match=99.2,
            attendance='present',
            present_count=99,
            late_count=6
        )

    return jsonify(status=status)

# -------------------- STUDENT ATTENDANCE --------------------

# Display the student's monthly attendance calendar
@app.route('/student/attendance')
def student_attendance():

    # Get selected month and year
    year_month = request.args.get('month', '2026-11')
    try:
        year, month = map(int, year_month.split('-'))
        if not (1 <= month <= 12):
            raise ValueError
    except ValueError:
        year_month = '2026-11'
        year, month = 2026, 11

    first_day, total_days = calendar.monthrange(year, month)

    # Sample absent and late attendance dates
    absent_days = {5, 18}
    late_days = {12, 24}

    cells = [None] * first_day

    # Generate attendance status for each day
    for day in range(1, total_days + 1):

        is_weekday = calendar.weekday(year, month, day) < 5

        if (
            not is_weekday
            or ((year, month) == (2026, 11) and day > 27)
            or (year, month) > (2026, 11)
        ):
            status = None

        elif day in absent_days:
            status = 'absent'

        elif day in late_days:
            status = 'late'

        else:
            status = 'present'

        cells.append(
            dict(
                day=day,
                status=status
            )
        )

    # Complete the last calendar row
    cells += [None] * (-len(cells) % 7)

    # Calculate attendance summary
    attendance_statuses = [
        cell['status']
        for cell in cells
        if cell and cell['status']
    ]

    total_attendance_days = len(attendance_statuses)

    attended = (
        attendance_statuses.count('present') +
        attendance_statuses.count('late')
    )

    summary = dict(
        total=total_attendance_days,
        attended=attended,
        present=attended,
        absent=attendance_statuses.count('absent'),
        late=attendance_statuses.count('late'),
        pct=round(
            attended / total_attendance_days * 100
        ) if total_attendance_days else 0
    )

    # Available months in the attendance calendar
    months = [
        dict(value=value, label=label)
        for value, label in [
            ('2026-11', 'November 2026'),
            ('2026-10', 'October 2026'),
            ('2026-09', 'September 2026')
        ]
    ]

    return render_template(
        'student/attendance.html',
        user=USERS[0],
        month=year_month,
        months=months,
        month_label=calendar.month_name[month] + f' {year}',
        cells=cells,
        summary=summary,
        requirement=75
    )


# -------------------- ERROR PAGES --------------------

@app.errorhandler(404)
def page_not_found(_err):
    return render_template(
        'errors/error.html',
        code=404,
        title='Page not found',
        message='The page you are looking for does not exist or has been moved.',
        home_url=url_for('index')
    ), 404


@app.errorhandler(500)
def server_error(_err):
    return render_template(
        'errors/error.html',
        code=500,
        title='Something went wrong',
        message='An unexpected error occurred. Please try again.',
        home_url=url_for('index')
    ), 500


if __name__ == '__main__':
    app.run(debug=True)
