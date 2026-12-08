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


