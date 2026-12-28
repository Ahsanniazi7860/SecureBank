"""Public landing site."""
from flask import Blueprint, redirect, render_template, url_for
from flask_login import current_user

bp = Blueprint("main", __name__)


@bp.route("/")
def index():
    if current_user.is_authenticated:
        return redirect(url_for("admin.dashboard" if current_user.is_admin else "banking.dashboard"))
    return render_template("index.html")


@bp.route("/privacy")
def privacy():
    return render_template("privacy.html")
