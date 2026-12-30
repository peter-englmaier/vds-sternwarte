"""Order overview of the current user.

Routes::

    GET   /orders                              show_orders()   -> orders.html
    POST  /orders/<int:order_id>/delete_order  delete_order()  -> redirect to /orders
"""

from flask import render_template, flash, redirect, abort
from flask_login import current_user, login_required
from sqlalchemy.orm import aliased

from webapp.model.db import User, ObservationRequest, ObservatoryReservation
from webapp.orders import orders  # blueprint object
from webapp.orders.constants import (
    ORDER_STATUS_CANCELLED,
    ORDER_STATUS_CREATED,
    ORDER_STATUS_FAILED,
    ORDER_STATUS_REJECTED,
    ORDER_STATUS_STATISTICS_OPEN,
    USER_ROLE_POWERUSER,
    USER_ROLE_USER,
)
from webapp.orders.orderservices import archive_cutoff, delete_order_service, is_archived
from webapp.users.utils import role_required
from webapp.orders.feedbackservice import copy_due_feedback

from webapp import db

# Stati der Anträge, aus denen nichts mehr wird. "PU abgelehnt" gehört nicht dazu: der
# Approver kann noch einen anderen Poweruser zuweisen.
CLOSED_STATUS = {ORDER_STATUS_REJECTED, ORDER_STATUS_CANCELLED, ORDER_STATUS_FAILED}


def group_orders(user_orders):
    """Split the orders of the overview into sections.

    Parameters
    ----------
    user_orders : list of ObservationRequest
        Orders in the sequence they are shown.

    Returns
    -------
    list of tuple
        Title and orders of each section that is not empty.
    """
    drafts, running, closed = [], [], []
    for order in user_orders:
        if order.status == ORDER_STATUS_CREATED:
            drafts.append(order)
        elif order.status in CLOSED_STATUS:
            closed.append(order)
        else:
            running.append(order)
    sections = [('Entwürfe', drafts), ('Einreichungen', running), ('Abgelehnt oder ausgefallen', closed)]
    return [(title, group) for title, group in sections if group]


# --------------------------------------------------------------------
# Beobachtungsantrag bearbeiten
# --------------------------------------------------------------------
@orders.route("/orders", methods=["GET"])
@login_required
@role_required(USER_ROLE_USER)
def show_orders():
    """Show the orders of the current user.

    Only orders whose request date is at most three days in the past are listed,
    split into sections (see :func:`group_orders`). Orders with a feedback are left
    out: an open one is listed above, a completed one is in the archive.
    For the template, each order gets ``date_info``, ``reservation_info`` and,
    if a poweruser is assigned, ``poweruser_name``; the status text comes from
    ``ObservationRequest.status_label``.

    :return: rendered ``orders.html``.
    """
    # Beim Seitenaufruf passende vergangene Anträge einmalig übernehmen; vor der Abfrage der
    # Anträge, weil diese dann in den Rückmeldungen stehen.
    copy_due_feedback(user_id=current_user.id)

    # Ein PowerUser meldet Ausfälle auch für die Anträge, die er betreut hat.
    is_poweruser = current_user.has_role(USER_ROLE_POWERUSER)
    if is_poweruser:
        copy_due_feedback(poweruser_id=current_user.id)

    feedback = aliased(ObservationRequest)
    user_orders = (
        ObservationRequest.query
        .filter(
            ObservationRequest.user_id == current_user.id,
            ObservationRequest.source_request_id.is_(None),
            ObservationRequest.request_date >= archive_cutoff(),
            ~db.session.query(feedback.id)
            .filter(feedback.source_request_id == ObservationRequest.id)
            .exists(),
        )
        .order_by(ObservationRequest.request_date.desc())
        .all()
    )
    for order in user_orders:
        reservation = ObservatoryReservation.query.filter_by(observation_request_id=order.id).first();
        order.date_info = order.request_date.strftime('%d.%m.%Y')
        order.reservation_info = reservation.status_text if reservation else 'nicht reserviert'
        pwuser = User.query.get(order.request_poweruser_id)
        if pwuser:
            order.poweruser_name = pwuser.display_name()
    
    # Alle noch offenen Rückmeldungen des angemeldeten Nutzers laden.
    pending_feedback_orders = get_pending_feedback_orders()

    return render_template(
        "orders.html",
        title="Teleskopzeit Beantragung",
        order_groups=group_orders(user_orders),
        pending_feedback_orders=pending_feedback_orders,
        poweruser_feedback_orders=get_poweruser_feedback_orders() if is_poweruser else [],
    )


# --------------------------------------------------------------------
# Beobachtungsantrag löschen
# --------------------------------------------------------------------
@orders.route("/orders/<int:order_id>/delete_order", methods=["POST"])
@login_required
@role_required(USER_ROLE_USER)
def delete_order(order_id):
    """Delete an order of the current user.

    Only orders in status created or rejected can be deleted, and only until they
    are archived (see :func:`~webapp.orders.orderservices.is_archived`).

    :param order_id: id of the order to delete.
    :return: redirect to the order overview; the result is shown as flash message.
    :raises NotFound: if the order does not exist.
    :raises Forbidden: if the order belongs to another user, has another status
        or is archived.
    """
    order = ObservationRequest.query.get_or_404(order_id)
    if order.user_id != current_user.id:
        abort(403)
    if order.status not in {ORDER_STATUS_CREATED, ORDER_STATUS_REJECTED} or is_archived(order):
        abort(403)

    rc, message = delete_order_service(order_id)
    flash(message, "success" if rc == 0 else "danger")
    return redirect("/orders")

def get_poweruser_feedback_orders():
    """Offene Rückmeldungen fremder Anträge, bei denen der angemeldete Benutzer PowerUser ist.

    Eigene Anträge stehen schon in ``get_pending_feedback_orders`` und fehlen hier.
    Für das Template bekommt jede Rückmeldung ``applicant_name``; das Observatorium
    liefert die Beziehung ``observatory_name``.

    Returns
    -------
    list of ObservationRequest
        Neueste zuerst.
    """
    feedback_orders = (
        ObservationRequest.query
        .filter(
            ObservationRequest.request_poweruser_id == current_user.id,
            ObservationRequest.user_id != current_user.id,
            ObservationRequest.status == ORDER_STATUS_STATISTICS_OPEN,
        )
        .order_by(
            ObservationRequest.request_date.desc(),
            ObservationRequest.id.desc(),
        )
        .all()
    )

    for feedback in feedback_orders:
        applicant = db.session.get(User, feedback.user_id)
        feedback.applicant_name = applicant.display_name() if applicant else None

    return feedback_orders


def get_pending_feedback_orders():
    feedback_orders = (
        ObservationRequest.query
        .filter(
            ObservationRequest.user_id == current_user.id,
            ObservationRequest.status
            == ORDER_STATUS_STATISTICS_OPEN,
        )
        .order_by(
            ObservationRequest.request_date.desc(),
            ObservationRequest.id.desc(),
        )
        .all()
    )

    for feedback in feedback_orders:
        poweruser = (
            db.session.get(User, feedback.request_poweruser_id)
            if feedback.request_poweruser_id is not None
            else None
        )

        feedback.poweruser_name = (
            poweruser.display_name()
            if poweruser
            else None
        )

    return feedback_orders