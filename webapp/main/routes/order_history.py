"""Archive of the current user: past orders and documented observations.

Routes::

    GET  /user_order_history  user_order_history()  -> orders_history.html
"""
from flask import render_template
from flask_login import current_user, login_required
from sqlalchemy import and_, or_
from sqlalchemy.orm import aliased

from webapp import db
from webapp.main import main  # blueprint object
from webapp.model.db import ObservationRequest, ObservatoryReservation, User
from webapp.orders.constants import ORDER_STATUS_DOCUMENTED, ORDER_STATUS_STATISTICS_OPEN, USER_ROLE_USER
from webapp.orders.feedbackservice import can_edit_feedback, copy_due_feedback
from webapp.orders.orderservices import archive_cutoff
from webapp.users.utils import role_required


def archived_orders(user_id):
    """Return the archived orders of a user, newest first.

    An order is archived once it is too old for the overview (see
    :func:`~webapp.orders.orderservices.archive_cutoff`) or its feedback is completed.
    While the feedback is open, the order is only reachable from there.

    Parameters
    ----------
    user_id : int
        The requester.

    Returns
    -------
    list of ObservationRequest
        Orders without feedbacks.
    """
    feedback = aliased(ObservationRequest)

    def has_feedback(status):
        """Condition: the order has a feedback with this status."""
        return (
            db.session.query(feedback.id)
            .filter(feedback.source_request_id == ObservationRequest.id, feedback.status == status)
            .exists()
        )

    return (
        ObservationRequest.query
        .filter(
            ObservationRequest.user_id == user_id,
            ObservationRequest.source_request_id.is_(None),
            # dokumentiert ohne Antrag: alte Beobachtung, siehe archived_observations
            ObservationRequest.status.not_in([ORDER_STATUS_DOCUMENTED, ORDER_STATUS_STATISTICS_OPEN]),
            or_(
                and_(
                    ObservationRequest.request_date < archive_cutoff(),
                    ~has_feedback(ORDER_STATUS_STATISTICS_OPEN),
                ),
                has_feedback(ORDER_STATUS_DOCUMENTED),
            ),
        )
        .order_by(ObservationRequest.request_date.desc(), ObservationRequest.id.desc())
        .all()
    )


def archived_observations(user_id):
    """Return the documented observations (completed feedbacks) of a user, newest first.

    Parameters
    ----------
    user_id : int
        The requester.

    Returns
    -------
    list of ObservationRequest
        Feedbacks in status documented, failed observations included.
    """
    return (
        ObservationRequest.query
        .filter_by(user_id=user_id, status=ORDER_STATUS_DOCUMENTED)
        .order_by(ObservationRequest.request_date.desc(), ObservationRequest.id.desc())
        .all()
    )


# --------------------------------------------------------------------
# Archiv: eigene Anträge und Beobachtungen
# --------------------------------------------------------------------
@main.route("/user_order_history")
@login_required
@role_required(USER_ROLE_USER)
def user_order_history():
    """Show the archive of the current user: past orders and documented observations.

    Orders are read-only here and can be copied into a new order; observations can be
    corrected (see :func:`~webapp.orders.feedbackservice.can_edit_feedback`).
    For the template, each entry gets ``date_info`` and ``poweruser_name``, orders
    also ``date_is_reserved`` and observations ``can_edit``.

    :return: rendered ``orders_history.html``.
    """
    # Fällige Rückmeldungen anlegen, sonst stünden ihre Anträge schon im Archiv.
    copy_due_feedback(user_id=current_user.id)

    user_orders = archived_orders(current_user.id)
    observations = archived_observations(current_user.id)

    for entry in user_orders + observations:
        entry.date_info = entry.request_date.strftime('%d.%m.%Y')
        poweruser = db.session.get(User, entry.request_poweruser_id) if entry.request_poweruser_id else None
        entry.poweruser_name = poweruser.display_name() if poweruser else None
    for order in user_orders:
        order.date_is_reserved = (
            ObservatoryReservation.query.filter_by(observation_request_id=order.id).first() is not None
        )
    for observation in observations:
        observation.can_edit = can_edit_feedback(observation, current_user)

    return render_template("orders_history.html", title="Archiv", orders=user_orders, observations=observations)
