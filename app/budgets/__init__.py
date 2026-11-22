from flask import Blueprint

bp = Blueprint("budgets", __name__)

from . import routes  # noqa: E402,F401
