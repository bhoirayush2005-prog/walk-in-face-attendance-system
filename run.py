"""
Main entry point to run the Walk-In Face Attendance System backend.

Why we use Waitress (1 process, 4 threads):
- Flask's built-in `app.run()` is only for quick debugging.
- Waitress runs fast on Windows, handles concurrent camera/page requests with threads,
  and keeps everything in ONE process so our RAM face cache stays 100% shared!
"""

import os

from waitress import serve

from app import create_app

app = create_app()

if __name__ == "__main__":
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "5000"))

    print(f"Walk-In Face Attendance System running at http://{host}:{port}")
    print(
        f"Default admin login -> username: {app.config['DEFAULT_ADMIN_USERNAME']} "
        f"| password: {app.config['DEFAULT_ADMIN_PASSWORD']}"
    )

    # 1 process + 16 threads keeps shared state in RAM while supporting MJPEG streams
    serve(app, host=host, port=port, threads=16)
