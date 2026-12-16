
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

        identifier = request.form['identifier']
        password = request.form['password']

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
        return render_template(
            'auth/reset_sent.html',
            email=request.form['email']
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

        data = request.get_json()

        # Check whether the roll number already exists
        if data['roll_no'].upper() == 'MCA001':

            return jsonify(
                status='error',
                errors={
                    'roll_no': 'This roll number is already registered.'
                }
            )

        return jsonify(
            status='ok',
            user=dict(
                name=data['name'],
                roll_no=data['roll_no'],
                division=data['division'],
                email=data['email']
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

    query = request.args.get('q', '').lower()

    users = [
        user for user in USERS
        if query in (
            user['name'] +
            user['roll_no'] +
            user['email']
        ).lower()
    ]

    return render_template(
        'admin/users.html',
        users=users,
        total=120 if not query else len(users),
        page=int(request.args.get('page', 1)),
        pages=24 if not query else 1,
        q=query,
        division=request.args.get('division'),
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

    return render_template(
        'admin/reports.html',
        rows=LOGS,
        total=len(LOGS),
        date_from='2026-11-01',
        date_to='2026-11-27',
        division=request.args.get('division'),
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
    year, month = map(int, year_month.split('-'))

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
