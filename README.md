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
