"""Customer routes: support."""
from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user
from ...extensions import db, limiter
from ...models import Complaint
from ...services import catalog
from ...services.notifications import notify
from ...utils.decorators import user_only
from ...utils.helpers import new_reference
from .common import bp


@bp.route("/support")
@user_only
def support():
    mine = Complaint.query.filter_by(user_id=current_user.id).order_by(Complaint.created_at.desc()).all()
    return render_template("user/support.html", faq=catalog.FAQ, categories=catalog.COMPLAINT_CATEGORIES, complaints=mine)


@bp.post("/support/complaint")
@limiter.limit("5 per hour")
@user_only
def support_complaint():
    cat, subj, msg = (request.form.get(k, "").strip() for k in ("category", "subject", "message"))
    if cat not in catalog.COMPLAINT_CATEGORIES or not 4 <= len(subj) <= 120 or not 10 <= len(msg) <= 2000:
        flash("Choose a category, add a subject (4+ characters) and describe the issue (10+ characters).", "danger")
        return redirect(url_for("banking.support"))
    c = Complaint(user_id=current_user.id, reference=new_reference("CMP"), category=cat, subject=subj, message=msg)
    db.session.add(c)
    notify(current_user.id, "system", "Complaint received", f"Reference {c.reference}. We will review it shortly (simulated).")
    db.session.commit()
    flash(f"Complaint submitted. Your reference is {c.reference}.", "success")
    return redirect(url_for("banking.support"))
