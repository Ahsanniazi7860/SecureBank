"""Customer routes: notifications (HTMX)."""
from flask import redirect, render_template, request, url_for
from flask_login import current_user
from ...extensions import db
from ...models import Notification
from ...utils.decorators import user_only
from .common import bp


@bp.route("/notifications")
@user_only
def notifications():
    kind = request.args.get("kind")
    q = Notification.query.filter_by(user_id=current_user.id)
    if kind in ("transaction", "login", "security", "receipt", "system"):
        q = q.filter_by(kind=kind)
    items = q.order_by(Notification.created_at.desc()).limit(100).all()
    if request.headers.get("HX-Request"):
        return render_template("partials/notification_list.html", items=items)
    return render_template("user/notifications.html", items=items, kind=kind)


@bp.get("/notifications/badge")
@user_only
def notification_badge():
    n = Notification.query.filter_by(user_id=current_user.id, is_read=False).count()
    return render_template("partials/badge.html", n=n)


@bp.post("/notifications/read-all")
@user_only
def notifications_read_all():
    Notification.query.filter_by(user_id=current_user.id, is_read=False).update({"is_read": True})
    db.session.commit()
    if request.headers.get("HX-Request"):
        items = (Notification.query.filter_by(user_id=current_user.id)
                 .order_by(Notification.created_at.desc()).limit(100).all())
        resp = render_template("partials/notification_list.html", items=items)
        return resp, 200, {"HX-Trigger": "notifications-read"}
    return redirect(url_for("banking.notifications"))
