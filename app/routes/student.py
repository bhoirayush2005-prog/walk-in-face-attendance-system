"""
Step 13: Student portal route (/student/attendance).
Shows the signed-in student's monthly attendance calendar and summary percentage.
"""

import calendar
from datetime import date

from flask import current_app, render_template, request
from flask_login import current_user

from app.models import AttendanceLog, User
from app.utils.decorators import student_required


def register_student_routes(app):
    @app.route("/student/attendance")
    @student_required
    def student_attendance():
        today = date.today()
        default_ym = today.strftime("%Y-%m")
        year_month = request.args.get("month", default_ym)

        try:
            year, month = map(int, year_month.split("-"))
            if not (1 <= month <= 12):
                raise ValueError
        except ValueError:
            year_month = default_ym
            year, month = today.year, today.month

        # Fetch this student's attendance logs for the selected month
        month_start = date(year, month, 1)
        _, total_days = calendar.monthrange(year, month)
        month_end = date(year, month, total_days)

        logs = AttendanceLog.query.filter(
            AttendanceLog.user_id == current_user.id,
            AttendanceLog.attendance_date >= month_start,
            AttendanceLog.attendance_date <= month_end,
        ).all()
        day_status_map = {log.attendance_date.day: log.status for log in logs}

        # Find weekdays in this month where any class ran for this student's division
        class_dates_rows = (
            AttendanceLog.query.with_entities(AttendanceLog.attendance_date)
            .join(User, User.id == AttendanceLog.user_id)
            .filter(
                User.division == current_user.division,
                AttendanceLog.attendance_date >= month_start,
                AttendanceLog.attendance_date <= month_end,
            )
            .distinct()
            .all()
        )
        class_days = {row[0].day for row in class_dates_rows}

        # Build calendar grid cells (None = empty padding cell before day 1)
        first_weekday, _ = calendar.monthrange(year, month)
        cells = [None] * first_weekday

        for day in range(1, total_days + 1):
            current_day = date(year, month, day)
            is_weekday = current_day.weekday() < 5

            if current_day > today or not is_weekday:
                status = None
            elif day in day_status_map:
                status = day_status_map[day]
            elif day in class_days:
                # A class happened on this day, and the student did not check in -> absent
                status = "absent"
            else:
                status = None

            cells.append({"day": day, "status": status})

        # Pad the final week row so the 7-column calendar grid is complete
        cells += [None] * (-len(cells) % 7)

        # Compute monthly totals
        statuses = [c["status"] for c in cells if c and c["status"]]
        total_class_days = len(statuses)
        attended = statuses.count("present") + statuses.count("late")
        late_count = statuses.count("late")
        absent_count = statuses.count("absent")

        summary = {
            "total": total_class_days,
            "attended": attended,
            "present": attended,
            "absent": absent_count,
            "late": late_count,
            "pct": round(attended / total_class_days * 100) if total_class_days else 0,
        }

        # Build dropdown of the last 6 months
        months = []
        y, m = today.year, today.month
        for _ in range(6):
            months.append(
                {
                    "value": f"{y:04d}-{m:02d}",
                    "label": f"{calendar.month_name[m]} {y}",
                }
            )
            m -= 1
            if m == 0:
                m = 12
                y -= 1

        return render_template(
            "student/attendance.html",
            user={
                "name": current_user.name,
                "roll_no": current_user.roll_no,
                "division": current_user.division,
            },
            month=year_month,
            months=months,
            month_label=f"{calendar.month_name[month]} {year}",
            cells=cells,
            summary=summary,
            requirement=current_app.config["ATTENDANCE_REQUIREMENT_PCT"],
        )
