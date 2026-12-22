"""Order overview of the current user.

Routes::

    GET   /orders                              show_orders()   -> orders.html
    POST  /orders/<int:order_id>/copy_order    copy_order()    -> redirect to /orders
    POST  /orders/<int:order_id>/delete_order  delete_order()  -> redirect to /orders
"""
from datetime import date, timedelta

from flask import render_template, flash, redirect, abort
from flask_login import current_user, login_required

from webapp.model.db import User, ObservationRequest, ObservatoryReservation
from webapp.orders import orders  # blueprint object
from webapp.orders.constants import ORDER_STATUS_CREATED, ORDER_STATUS_REJECTED, USER_ROLE_POWERUSER, USER_ROLE_USER
from webapp.orders.orderservices import copy_order_service, delete_order_service
from webapp.users.utils import role_required
from webapp.orders.feedbackservice import copy_due_feedback
from webapp.orders.constants import ORDER_STATUS_STATISTICS_OPEN

from webapp import db

# --------------------------------------------------------------------
# Beobachtungsantrag bearbeiten
# --------------------------------------------------------------------
@orders.route("/orders", methods=["GET"])
@login_required
@role_required(USER_ROLE_USER)
def show_orders():
    """Show the orders of the current user.

    Only orders whose request date is at most three days in the past are listed.
    For the template, each order gets ``date_is_reserved``, ``date_info`` and,
    if a poweruser is assigned, ``poweruser_name``; the status text comes from
    ``ObservationRequest.status_label``.

    :return: rendered ``orders.html``.
    """
    cutoff_date = date.today() - timedelta(days=3)
    user_orders = ObservationRequest.query.filter_by(user_id=current_user.id).filter(ObservationRequest.source_request_id.is_(None), ObservationRequest.request_date >= cutoff_date).order_by(ObservationRequest.request_date.desc()).all()
    for order in user_orders:
        reservation = ObservatoryReservation.query.filter_by(observation_request_id=order.id).first();
        if reservation:
            order.date_is_reserved = True
            order.date_info = reservation
        else:
            order.date_is_reserved = False
            order.date_info = order.request_date.strftime('%d.%m.%Y')
        pwuser = User.query.get(order.request_poweruser_id)
        if pwuser:
            order.poweruser_name = pwuser.display_name()
    
    # Beim Seitenaufruf passende vergangene Anträge einmalig übernehmen.
    copy_due_feedback(user_id=current_user.id)

    # Ein PowerUser meldet Ausfälle auch für die Anträge, die er betreut hat.
    is_poweruser = current_user.has_role(USER_ROLE_POWERUSER)
    if is_poweruser:
        copy_due_feedback(poweruser_id=current_user.id)

    # Alle noch offenen Rückmeldungen des angemeldeten Nutzers laden.
    pending_feedback_orders = get_pending_feedback_orders()

    return render_template(
        "orders.html",
        title="Teleskopzeit Beantragung",
        orders=user_orders,
        pending_feedback_orders=pending_feedback_orders,
        poweruser_feedback_orders=get_poweruser_feedback_orders() if is_poweruser else [],
    )


# --------------------------------------------------------------------
# Beobachtungsantrag kopieren
# --------------------------------------------------------------------
@orders.route("/orders/<int:order_id>/copy_order", methods=["POST"])
@login_required
@role_required(USER_ROLE_USER)
def copy_order(order_id):
    """Copy an order of the current user.

    :param order_id: id of the order to copy.
    :return: redirect to the order overview; the result is shown as flash message.
    :raises NotFound: if the order does not exist.
    :raises Forbidden: if the order belongs to another user.
    """
    order = ObservationRequest.query.get_or_404(order_id)
    if order.user_id != current_user.id:
        abort(403)

    rc, message = copy_order_service(order_id)
    flash(message, "success" if rc == 0 else "danger")
    return redirect("/orders")


# --------------------------------------------------------------------
# Beobachtungsantrag löschen
# --------------------------------------------------------------------
@orders.route("/orders/<int:order_id>/delete_order", methods=["POST"])
@login_required
@role_required(USER_ROLE_USER)
def delete_order(order_id):
    """Delete an order of the current user.

    Only orders in status created or rejected can be deleted.

    :param order_id: id of the order to delete.
    :return: redirect to the order overview; the result is shown as flash message.
    :raises NotFound: if the order does not exist.
    :raises Forbidden: if the order belongs to another user or has another status.
    """
    order = ObservationRequest.query.get_or_404(order_id)
    if order.user_id != current_user.id:
        abort(403)
    if order.status not in {ORDER_STATUS_CREATED, ORDER_STATUS_REJECTED}:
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