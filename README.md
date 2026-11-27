# Walk-In Face Attendance System

A web-based attendance management system designed to identify registered students through a camera and record their attendance automatically using facial recognition.

**Academic Project:** MCA Semester I — MES IMCC  
**Group:** WebX Group 22  
**Contributors:** Ayush A. Bhoir (Roll No. 20) and Viraj A. Deshpande (Roll No. 46)

---

## Table of Contents

- [Overview](#overview)
- [Objectives](#objectives)
- [Key Features](#key-features)
- [System Architecture](#system-architecture)
- [Technology Stack](#technology-stack)
- [How the System Works](#how-the-system-works)
- [Database Design](#database-design)
- [Project Structure](#project-structure)
- [Getting Started](#getting-started)
- [Configuration](#configuration)
- [Application Routes](#application-routes)
- [Security Considerations](#security-considerations)
- [Limitations and Important Notes](#limitations-and-important-notes)
- [Development Roadmap](#development-roadmap)
- [Contributors](#contributors)

---

## Overview

The Walk-In Face Attendance System aims to simplify classroom attendance by replacing manual roll calls and paper-based registers with a camera-assisted process.

A registered student stands in front of the camera. The system detects the face, performs a liveness check, compares the face with stored face encodings, and records attendance when a valid match is found. Students can log in to view their attendance history, while administrators can manage registrations and generate attendance reports.

The application is designed around four main layers:

1. **Frontend:** Browser-based pages and camera interaction.
2. **Backend:** Flask application, authentication, business logic, and routes.
3. **Face engine:** Face detection, face recognition, and blink-based liveness checking.
4. **Database:** MySQL storage for users, administrators, face encodings, and attendance records.

> **Project status:** This README documents the system design described in the supplied architecture guide. It does not verify that every listed feature, route, or module has already been implemented in the codebase. Update this section as implementation progresses.

## Objectives

- Reduce the time and manual effort involved in recording attendance.
- Identify registered students using facial recognition.
- Discourage basic photo-based attendance spoofing through blink-based liveness checking.
- Prevent multiple attendance entries for the same student on the same date.
- Provide students with access to their own attendance records.
- Give administrators tools to manage users and review or export attendance reports.

## Key Features

### Student

- Walk-in attendance through a camera.
- Face matching against registered face encodings.
- Attendance confirmation after a successful match.
- Duplicate attendance prevention for the same date.
- Login to view personal attendance history.
- Month-based attendance filtering.

### Administrator

- Secure administrator login.
- Register students with personal details and face samples.
- View, edit, deactivate, and manage registered users.
- Re-capture face samples when recognition needs to be updated.
- Start and stop a live attendance session.
- View attendance reports using date filters.
- Export reports in Excel and PDF formats.

### Face Recognition and Liveness

- Face detection using OpenCV / the face-recognition pipeline.
- 128-dimensional face encodings using the `face_recognition` library.
- Face matching using an encoding-distance threshold.
- Blink detection using facial landmarks from MediaPipe and Eye Aspect Ratio (EAR).

---

## System Architecture

```text
┌───────────────────────────────────────────────────────┐
│                    FRONTEND                           │
│          HTML · CSS · Bootstrap · JavaScript          │
│                                                       │
│  Login | Admin Dashboard | Registration | Live Camera │
│                 Student Attendance                    │
└──────────────────────────┬────────────────────────────┘
                           │ HTTP requests / responses
                           ▼
┌───────────────────────────────────────────────────────┐
│                 FLASK BACKEND                          │
│                                                       │
│  Authentication · User Management · Attendance Routes │
│  Report Generation · Session Management               │
└───────────────────┬───────────────────┬───────────────┘
                    │                   │
          Python calls                   │ SQL / ORM
                    ▼                   ▼
┌────────────────────────────┐  ┌────────────────────────┐
│         FACE ENGINE        │  │      MYSQL DATABASE    │
│                            │  │                        │
│  Face Detection            │  │  admins                │
│  Face Encoding             │  │  users                 │
│  Face Matching             │  │  face_encodings        │
│  Blink / Liveness Check    │  │  attendance_logs       │
│  Camera Frame Processing   │  │                        │
└────────────────────────────┘  └────────────────────────┘
```

### Layer responsibilities

| Layer | Technologies | Responsibility |
|---|---|---|
| Frontend | HTML5, CSS3, Bootstrap, JavaScript | User interface, forms, webcam access, and status messages |
| Backend | Python, Flask | Routes, authentication, sessions, database operations, and reports |
| Face engine | OpenCV, `face_recognition`, MediaPipe, NumPy | Frame processing, face detection, encoding, matching, and blink detection |
| Database | MySQL | Persistent storage of accounts, face encodings, and attendance logs |

---

## Technology Stack

| Technology | Purpose |
|---|---|
| Python | Main programming language |
| Flask | Web application framework |
| HTML5 / CSS3 | Page structure and styling |
| Bootstrap | Responsive UI components |
| JavaScript | Browser webcam access and communication with Flask |
| MySQL | Relational database |
| Flask-SQLAlchemy | Database ORM |
| Flask-Login | Login/session management |
| Flask-Bcrypt | Password hashing |
| OpenCV | Image and camera-frame processing |
| `face_recognition` | Face encoding and comparison |
| MediaPipe | Facial landmarks used for blink detection |
| NumPy | Numerical operations on face encodings |
| openpyxl | Excel report generation |
| fpdf2 | PDF report generation |
| Flask-WTF | Form handling and CSRF protection |

---

## How the System Works

### 1. Student registration

1. An administrator opens the registration page.
2. The administrator enters the student's name, roll number, email, division, and initial password.
3. The browser requests camera access.
4. Multiple face samples are captured from different angles.
5. The face-recognition library converts valid samples into numerical face encodings.
6. The student's details and face encoding are stored in MySQL.

The architecture guide proposes capturing five samples and averaging their encodings. The final implementation should validate that each sample contains exactly one usable face before calculating the stored representation.

### 2. Walk-in attendance

1. The administrator starts the live attendance page.
2. The browser obtains camera access using JavaScript's `getUserMedia()` API.
3. Frames are sent to the Flask backend at regular intervals.
4. The face engine checks whether a face is present.
5. The liveness component checks for a blink.
6. The face is encoded and compared with registered encodings.
7. If a registered user is identified, the system checks whether attendance already exists for that date.
8. If no record exists, the system saves the attendance date and time.
9. The interface displays the result.

Possible outcomes include:

- `marked` — attendance was recorded.
- `already_marked` — attendance already exists for that date.
- `unknown` — no registered identity matched.
- `no_face` — no face was detected.
- `waiting_for_blink` — the liveness check has not yet passed.

### 3. Student attendance viewing

1. The student opens the login page.
2. The student signs in using their credentials.
3. Flask verifies the credentials.
4. The student is directed to their attendance page.
5. The student can view attendance records and filter them by month.

### 4. Administrator reports

1. The administrator opens the reports page.
2. A date range is selected.
3. The backend retrieves matching attendance records by joining users and attendance logs.
4. Results are displayed in a table.
5. The administrator can export the filtered records to Excel or PDF.

---

## Face Recognition Approach

### Face encoding

The `face_recognition` library represents a detected face as a 128-value numerical encoding. The system stores a registered user's encoding and compares it with encodings extracted from incoming camera frames.

### Face matching

The system calculates the distance between the live encoding and known encodings. A smaller distance indicates a closer match.

The architecture guide uses **0.5** as an initial matching threshold. This is a configuration value, not a guarantee of accuracy. It must be tested with the actual camera, lighting, users, and registration samples before being relied upon.

### Blink-based liveness check

MediaPipe facial landmarks are used to locate eye points. The Eye Aspect Ratio (EAR) is calculated across frames. A blink is inferred when the EAR falls below a configured threshold and then rises again.

> Blink detection is a basic liveness measure. It should not be treated as strong anti-spoofing protection: a sufficiently sophisticated replay or presentation attack may bypass it.

---

## Database Design

The proposed MySQL database is named `face_attendance` and contains four main tables.

### `admins`

Stores administrator account details.

| Column | Description |
|---|---|
| `id` | Primary key |
| `username` | Unique administrator username |
| `password_hash` | Hashed password |
| `email` | Administrator email |
| `created_at` | Account creation timestamp |

### `users`

Stores student or employee details.

| Column | Description |
|---|---|
| `id` | Primary key |
| `full_name` | Full name |
| `roll_no` | Unique roll number / employee ID |
| `email` | Unique email address |
| `password_hash` | Hashed password |
| `division` | Division or department |
| `registered_at` | Registration timestamp |
| `is_active` | Whether the account is active |

### `face_encodings`

Stores the face representation associated with a user.

| Column | Description |
|---|---|
| `id` | Primary key |
| `user_id` | Foreign key referencing `users.id` |
| `encoding` | Binary or serialized face encoding |
| `captured_at` | Face sample capture timestamp |

### `attendance_logs`

Stores attendance events.

| Column | Description |
|---|---|
| `id` | Primary key |
| `user_id` | Foreign key referencing `users.id` |
| `date` | Attendance date |
| `time_in` | Time attendance was recorded |
| `status` | `present` or `late` |
| `created_at` | Record creation timestamp |

A unique constraint on `(user_id, date)` is proposed to prevent more than one attendance record per user per day. The database constraint should be the final safeguard against duplicate records, rather than relying only on an application-level check.

### Database creation

The following is the database schema outline from the architecture design. Run it in MySQL when setting up a fresh development database:

```sql
CREATE DATABASE face_attendance;
USE face_attendance;

CREATE TABLE admins (
    id INT PRIMARY KEY AUTO_INCREMENT,
    username VARCHAR(50) UNIQUE NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    email VARCHAR(100),
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE users (
    id INT PRIMARY KEY AUTO_INCREMENT,
    full_name VARCHAR(100) NOT NULL,
    roll_no VARCHAR(20) UNIQUE NOT NULL,
    email VARCHAR(100) UNIQUE NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    division VARCHAR(20),
    registered_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    is_active BOOLEAN DEFAULT TRUE
);

CREATE TABLE face_encodings (
    id INT PRIMARY KEY AUTO_INCREMENT,
    user_id INT NOT NULL,
    encoding MEDIUMBLOB NOT NULL,
    captured_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE attendance_logs (
    id INT PRIMARY KEY AUTO_INCREMENT,
    user_id INT NOT NULL,
    date DATE NOT NULL,
    time_in TIME NOT NULL,
    status ENUM('present', 'late') DEFAULT 'present',
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id),
    UNIQUE KEY unique_attendance (user_id, date)
);
```

---

## Project Structure

The following is the proposed folder organization from the architecture guide. Actual filenames may differ depending on the current implementation.

```text
face_attendance/
│
├── app.py
├── config.py
├── requirements.txt
│
├── face_engine/
│   ├── __init__.py
│   ├── recognition.py
│   ├── liveness.py
│   └── camera.py
│
├── models/
│   ├── __init__.py
│   ├── user.py
│   ├── attendance.py
│   └── admin.py
│
├── templates/
│   ├── base.html
│   ├── login.html
│   ├── admin/
│   │   ├── dashboard.html
│   │   ├── register.html
│   │   ├── users.html
│   │   └── reports.html
│   └── student/
│       └── my_attendance.html
│
├── static/
│   ├── css/
│   │   └── style.css
│   ├── js/
│   │   ├── camera.js
│   │   └── attendance.js
│   └── img/
│       └── logo.png
│
├── uploads/
│   └── faces/
│
└── reports/
```

---

## Getting Started

The steps below describe a local development setup based on the proposed architecture. They may need adjustment to match the dependencies and configuration in the actual source code.

### Prerequisites

- Python installed.
- MySQL Server installed and running.
- Git installed.
- A webcam.
- A modern browser with camera access enabled.

**Windows note:** `face_recognition` depends on `dlib`. Installing `dlib` can require additional build tools or a compatible pre-built wheel. Use a Python version for which compatible wheels are available, or follow the installation instructions for your environment.

### 1. Clone the repository

```bash
git clone <your-repository-url>
cd face_attendance
```

Replace `<your-repository-url>` with the repository's actual URL.

### 2. Create and activate a virtual environment

```bash
python -m venv venv
```

On Windows:

```bash
venv\Scripts\activate
```

On macOS / Linux:

```bash
source venv/bin/activate
```

### 3. Install dependencies

If the repository contains a `requirements.txt` file:

```bash
pip install -r requirements.txt
```

The architecture guide proposes the following package versions:

```text
flask==3.0.3
flask-sqlalchemy==3.1.1
flask-bcrypt==1.0.1
flask-login==0.6.3
flask-wtf==1.2.1
pymysql==1.1.1
opencv-python==4.10.0.84
face-recognition==1.3.0
mediapipe==0.10.14
numpy==1.26.4
openpyxl==3.1.5
fpdf2==2.7.9
pillow==10.4.0
```

Install only the packages actually required by the implementation. In particular, verify Python-version compatibility for `dlib`, `face_recognition`, MediaPipe, and NumPy.

### 4. Create the database

1. Start the MySQL service.
2. Open MySQL Workbench or a MySQL command-line client.
3. Create the `face_attendance` database.
4. Execute the schema SQL shown in [Database Design](#database-design).

### 5. Configure the application

Create or update the project's configuration file with the local database connection details and a secure Flask secret key. See [Configuration](#configuration).

### 6. Run the application

If the Flask entry point is `app.py`, a typical development command is:

```bash
python app.py
```

Open the local URL printed by Flask in your browser. The exact URL and startup command depend on how the application is configured.

---

## Configuration

Keep credentials and secret keys out of source control. A local configuration may need values such as:

```python
# Example only — adapt names to your application's config.py

SECRET_KEY = "replace-with-a-long-random-secret"
SQLALCHEMY_DATABASE_URI = (
    "mysql+pymysql://DB_USER:DB_PASSWORD@localhost/face_attendance"
)
SQLALCHEMY_TRACK_MODIFICATIONS = False
```

Do not commit real credentials. Add local configuration files and generated/private data to `.gitignore`, for example:

```gitignore
venv/
__pycache__/
.env
config.py
uploads/faces/
reports/
*.pyc
```

If the project uses environment variables or a different configuration mechanism, follow the implementation rather than copying this example verbatim.

---

## Application Routes

The architecture guide proposes the following Flask routes. These are design references; confirm the actual route names and HTTP methods in the application source.

| Route | Method | Access | Purpose |
|---|---|---|---|
| `/` | GET | Public | Redirect to login |
| `/login` | GET, POST | Public | Display and process login |
| `/logout` | GET | Authenticated users | End the session |
| `/admin/dashboard` | GET | Admin | Admin dashboard |
| `/admin/users` | GET | Admin | List registered users |
| `/admin/register` | GET, POST | Admin | Register a user |
| `/admin/capture-face` | POST | Admin | Receive a face sample |
| `/admin/save-encoding` | POST | Admin | Save a face encoding |
| `/admin/users/<id>/edit` | GET, POST | Admin | Edit user details |
| `/admin/users/<id>/deactivate` | POST | Admin | Deactivate a user |
| `/admin/reports` | GET | Admin | View filtered attendance |
| `/admin/reports/download` | GET | Admin | Download an attendance report |
| `/admin/live` | GET | Admin | Open live attendance |
| `/attendance/process-frame` | POST | Authorized camera page | Process a camera frame |
| `/attendance/mark` | POST | Internal / protected | Record attendance |
| `/student/attendance` | GET | Student | View personal attendance |
| `/student/attendance/filter` | GET | Student | Filter personal attendance |

---

## Security Considerations

Because the application processes account credentials and biometric data, security must be considered from the beginning.

- **Password storage:** Store password hashes, never plain-text passwords. Use a suitable password-hashing library such as Flask-Bcrypt.
- **Authorization:** Protect every administrator route with server-side role checks. Students must only be able to access their own attendance records.
- **Database safety:** Use SQLAlchemy or parameterized queries. Do not build SQL statements by concatenating user input.
- **Session protection:** Use a strong secret key, secure cookie settings, and a sensible session lifetime.
- **CSRF protection:** Enable CSRF protection for state-changing browser forms.
- **Input validation:** Validate form fields, uploaded image types, image sizes, and request payloads.
- **Biometric privacy:** Restrict access to face encodings, avoid exposing them in API responses, and define how biometric data is retained and deleted.
- **Camera access:** Browsers generally require a secure context (HTTPS) for camera access outside localhost.
- **Attendance integrity:** Enforce duplicate prevention at the database level and record timestamps consistently.

---

## Limitations and Important Notes

- Recognition quality depends on camera quality, lighting, face angle, and the quality of registration samples.
- The proposed `0.5` face-distance threshold is only an initial value and requires real-world testing.
- Blink detection is not a complete anti-spoofing solution.
- The proposed architecture describes a single daily attendance entry per user. It does not define multiple sessions, check-out time, or attendance correction workflows.
- The architecture guide does not specify deployment infrastructure, production hosting, automated tests, or a biometric-data retention policy.
- The folder structure, route list, and package versions are proposed design details and should be reconciled with the actual repository before release.

---

## Development Roadmap

The architecture guide recommends building the system in the following order:

1. **Foundation:** Set up Python, Flask, MySQL, database models, and authentication.
2. **User management:** Implement student registration, listing, editing, and deactivation.
3. **Face registration:** Add webcam capture, face encoding, and storage.
4. **Live attendance:** Process camera frames, match faces, and add liveness checks.
5. **Reports:** Add date filters and Excel/PDF downloads.
6. **Student portal and polish:** Add student attendance views, improve the UI, and test the full workflow.

---

## Contributors

**WebX Group 22 — MES IMCC, MCA Semester I**

- **Ayush A. Bhoir** — Roll No. 20
- **Viraj A. Deshpande** — Roll No. 46

---

*Walk-In Face Attendance System — Academic Project Documentation*
