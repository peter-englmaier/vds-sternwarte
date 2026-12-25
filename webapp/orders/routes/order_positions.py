"""Show an order with all positions and download it as iCalendar.

Routes::

    GET  /orders/<int:order_id>/positions        show_order_positions()       -> order_positions.html
    GET  /orders/<int:order_id>/reservation.ics  download_reservation_ical()  -> iCalendar file (.ics)
"""
from datetime import datetime, timedelta
from datetime import timezone

from flask import render_template, abort, Response
from flask_login import current_user, login_required
from icalendar import Calendar, Event

from webapp.errors.handlers import error_404
from webapp.model.db import ObservationRequest, ObservationRequestPosition, ObservatoryReservation, Observatory
from webapp.orders import orders  # blueprint object
from webapp.orders.constants import ORDER_STATUS_LABELS, USER_ROLE_USER
from webapp.users.utils import role_required
from webapp.orders.orderservices import can_copy_order, can_edit_order, order_header, position_blocks


# --------------------------------------------------------------------
# Beobachtungsantrag mit allen Positionen anzeigen
# --------------------------------------------------------------------
@orders.route("/orders/<int:order_id>/positions", methods=["GET"])
@login_required
@role_required(USER_ROLE_USER)
def show_order_positions(order_id):
    """Show an order with all its positions, users, observatory and reservation.

    :param order_id: id of the order.
    The header data come from :func:`~webapp.orders.orderservices.order_header`.
    The positions are shown one table row per block (see
    :func:`~webapp.orders.orderservices.position_blocks`). The page offers an
    edit button if the current user may edit the order
    (see :func:`~webapp.orders.orderservices.can_edit_order`) and a button to
    start a new order from a copy if the user may copy it
    (see :func:`~webapp.orders.orderservices.can_copy_order`).

    :return: rendered ``order_positions.html``, or the 404 page if the order
        does not exist.
    """
    user_order = ObservationRequest.query.get(order_id)
    if not user_order:
        return error_404("Order does not exist")
    header = order_header(user_order)
    positions = ObservationRequestPosition.query.filter_by(observation_request_id=order_id).all()
    return render_template("order_positions.html", order=user_order, header=header,
                           can_edit=can_edit_order(user_order, current_user),
                           can_copy=can_copy_order(user_order, current_user),
                           position_blocks=position_blocks(positions))

# --------------------------------------------------------------------
# iCalendar-Download für Anträge
# --------------------------------------------------------------------
@orders.route("/orders/<int:order_id>/reservation.ics", methods=["GET"])
@login_required
@role_required(USER_ROLE_USER)
def download_reservation_ical(order_id):
    """Download the reservation of an order as iCalendar file.

    The all-day event gets the status ``CONFIRMED`` for a booked reservation,
    ``CANCELLED`` for an expired one and ``TENTATIVE`` otherwise.

    :param order_id: id of the order.
    :return: ``text/calendar`` response as attachment ``reservierung-<order_id>.ics``.
    :raises NotFound: if the order or its reservation does not exist.
    """
    order = ObservationRequest.query.get_or_404(order_id)
    reservation = ObservatoryReservation.query.filter_by(observation_request_id=order_id).first()
    # Which other options are to be expected?
    # However, let's be conservative.
    if not reservation:
        abort(404)

    positions = ObservationRequestPosition.query.filter_by(observation_request_id=order_id).all()
    targets = list(dict.fromkeys(
        position.target.strip()
        for position in positions
        if position.target and position.target.strip()
    ))
    observatory = Observatory.query.get(order.request_observatory_id)
    reservation_date = reservation.date.date() if isinstance(reservation.date, datetime) else reservation.date

    calendar = Calendar()
    calendar.add("prodid", "-//VdS Sternwarte//Observatory Reservation//DE")
    calendar.add("version", "2.0")

    event = Event()
    event.add("uid", f"reservation-{reservation.id}@vds-sternwarte")
    event.add("dtstamp", datetime.now(timezone.utc))
    event.add("dtstart", reservation_date)
    event.add("dtend", reservation_date + timedelta(days=1))
    event.add("summary", f"Sternwartenreservierung: {observatory.name if observatory else 'Observatorium'}")
    event.add("description", "\n".join((
        f"Antrag zum {order.request_date.strftime('%d.%m.%Y')}",
        f"Antragsstatus: {ORDER_STATUS_LABELS.get(order.status, 'Unbekannt')}",
        f"Reservierungsstatus: {reservation}",
        f"Objekt(e): {', '.join(targets) if targets else 'Kein Objekt angegeben'}",
    )))
    if observatory:
        location = observatory.name
        if observatory.site:
            location = f"{location}, {observatory.site.name}"
        event.add("location", location)

    if reservation.status == ObservatoryReservation.Status.BOOKED.name:
        event.add("status", "CONFIRMED")
    elif reservation.status == ObservatoryReservation.Status.EXPIRED.name:
        event.add("status", "CANCELLED")
    else:
        event.add("status", "TENTATIVE")
    calendar.add_component(event)

    return Response(
        calendar.to_ical(),
        mimetype="text/calendar",
        headers={"Content-Disposition": f"attachment; filename=reservierung-{order_id}.ics"},
    )
