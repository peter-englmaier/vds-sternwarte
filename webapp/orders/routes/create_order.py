"""Create a new order.

Routes::

    POST  /actionhandler             actionhandler()  -> edit_order_pos.html or redirect
    GET   /orders/<int:order_id>/copy  copy_order()     -> edit_order_pos.html (new order, not saved)
"""
import logging

from flask import render_template, url_for, flash, redirect, request, abort
from flask_login import current_user, login_required

from webapp import db
from webapp.model.db import ObservationRequest
from webapp.orders import orders  # blueprint object
from webapp.orders.orderform import ObservationRequestPositionsForm
from webapp.orders.constants import ORDER_STATUS_CREATED, ORDER_STATUS_WAITING, USER_ROLE_USER
from webapp.orders.orderservices import (
    get_user_preference_service,
    default_positions,
    filterset_quantities,
    position_data,
    group_blocks,
    posted_block_numbers,
    set_position_choices,
    apply_head,
    save_positions_service,
    submit_order_service,
    order_form_errors,
    prepare_reservation_service,
    error_reference,
    save_failed_message,
    reservation_error_message,
    can_copy_order,
    copy_order_form_data,
)
from webapp.users.utils import role_required

log = logging.getLogger(__name__)


# --------------------------------------------------------------------
# Beobachtungsantrag erstellen, abschicken, sichern oder anzeigen
# --------------------------------------------------------------------
@orders.route("/actionhandler", methods=["POST"])
@login_required
@role_required(USER_ROLE_USER)
def actionhandler():
    """Handle the buttons of the order overview and of the new-order page.

    The form field ``action`` selects what happens:

    * ``create_order``: show the page for a new order with head and positions.
    * ``submit_order``: submit the order ``order_id`` for approval
      (status waiting).
    * ``save_order``: create a new order with its positions from the form,
      reserve the requested date and continue on the edit page.
    * ``submit_new_order``: create the order like ``save_order`` and submit it
      for approval right away.

    If date, observatory or a telescope is missing, the page is shown again
    with the entered data and no order is created.

    Returns
    -------
    str or flask.Response
        Rendered ``edit_order_pos.html`` or a redirect.

    Raises
    ------
    werkzeug.exceptions.Forbidden
        If ``submit_order`` targets an order of another user.
    """
    action = request.form.get("action")
    order_id = request.form.get("order_id")
    form = None  # set below for a new order that is shown (again)
    blocks = None

    # Start with new observation request
    if action == "create_order":
        form = ObservationRequestPositionsForm()
        observatory_id = form.head.observatory_name.data  # preset if there is only one
        position_items = default_positions(observatory_id)
        form.process(data={
            "head": {
                "requester_name": current_user.display_name(),
                "observatory_name": observatory_id,
            },
            "positions": position_data(position_items),
        })
        set_position_choices(form, observatory_id)
        blocks = group_blocks([1] * len(position_items))

    # User submits order to get the approval
    if action == "submit_order":
        order_head = ObservationRequest.query.get(order_id)
        if order_head.user_id != current_user.id:
            abort(403)
        try:
            order_head.status = ORDER_STATUS_WAITING
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            flash(f"Datum wurde nicht ausgefüllt","danger")
        return redirect(url_for("orders.show_orders"))

    # Read head and positions from gui and save them as new observation request
    if action in ("save_order", "submit_new_order"):
        form = ObservationRequestPositionsForm(request.form)
        errors = order_form_errors(form)
        if errors:
            for message in errors:
                flash(message, "warning")
            set_position_choices(form, form.head.observatory_name.data)
            blocks = group_blocks(posted_block_numbers(request.form, len(form.positions)))

    # Show the page for a new order (empty, or again with missing data)
    if blocks is not None:
        return render_template(
            "edit_order_pos.html",
            expert_mode=get_user_preference_service(current_user.id, "expert_mode", "False"),
            form=form,
            order_id=None,
            blocks=blocks,
            filterset_quantities=filterset_quantities(),
        )

    if action in ("save_order", "submit_new_order"):
        try:
            order_head = ObservationRequest()
            order_head.user_id = current_user.id
            order_head.name = current_user.display_name()
            apply_head(order_head, form.head)
            order_head.status = ORDER_STATUS_CREATED
            db.session.add(order_head)
            db.session.flush()  # assigns order_head.id for the positions
            save_positions_service(form, order_head.id, request.form)
            db.session.commit()
        except Exception:
            db.session.rollback()
            reference = error_reference()
            log.exception(
                "[%s] Neuer Antrag von Benutzer %s konnte nicht gespeichert werden", reference, current_user.id)
            flash(save_failed_message("Der Antrag", reference), "danger")
            return redirect(url_for("orders.show_orders"))

        # Reservation is created after the first commit so that order_head.id
        # is already assigned and ObservatoryReservation.__init__ can store it.
        requested_date = order_head.request_date  # still readable after a rollback
        order_id_for_log = order_head.id
        reservation, message = prepare_reservation_service(order_head)
        if reservation is None:
            db.session.rollback()
            flash(message, "warning")
            return redirect(url_for("orders.edit_order_pos", order_id=order_head.id))
        try:
            db.session.commit()
        except Exception as exc:
            db.session.rollback()
            reference = error_reference()
            log.exception(
                "[%s] Reservierung für Antrag %s konnte nicht gespeichert werden", reference, order_id_for_log)
            flash(reservation_error_message(exc, requested_date, reference), "danger")
            return redirect(url_for("orders.edit_order_pos", order_id=order_head.id))

        if action == "submit_new_order":
            for message, category in submit_order_service(order_head.id):
                flash(message, category)
            return redirect(url_for("orders.show_orders"))

        flash("Deine Eingaben sind gespeichert!", "success")
        return redirect(url_for("orders.edit_order_pos", order_id=order_head.id))

    return redirect(url_for("orders.show_orders"))


# --------------------------------------------------------------------
# Antrag als Vorlage für einen neuen Antrag
# --------------------------------------------------------------------
@orders.route("/orders/<int:order_id>/copy", methods=["GET"])
@login_required
@role_required(USER_ROLE_USER)
def copy_order(order_id):
    """Show the page for a new order, filled with a copy of an order.

    Nothing is saved yet: as for a new order, the form is posted to
    :func:`actionhandler` and stored only with ``save_order`` or
    ``submit_new_order``, which also reserve the date. The copy starts without
    a date. Orders of other users can be copied once they are no longer a
    draft, with the current user as participant (see
    :func:`~webapp.orders.orderservices.can_copy_order` and
    :func:`~webapp.orders.orderservices.copy_order_form_data`).

    Parameters
    ----------
    order_id : int
        Id of the order to copy.

    Returns
    -------
    str
        Rendered ``edit_order_pos.html`` for a new order.

    Raises
    ------
    werkzeug.exceptions.NotFound
        If the order does not exist.
    werkzeug.exceptions.Forbidden
        If the order is a draft of another user.
    """
    order = ObservationRequest.query.get_or_404(order_id)
    if not can_copy_order(order, current_user):
        abort(403)

    data, block_numbers = copy_order_form_data(order, current_user)
    form = ObservationRequestPositionsForm()
    form.process(data=data)
    set_position_choices(form, order.request_observatory_id)
    return render_template(
        "edit_order_pos.html",
        expert_mode=get_user_preference_service(current_user.id, "expert_mode", "False"),
        form=form,
        order_id=None,
        blocks=group_blocks(block_numbers),
        filterset_quantities=filterset_quantities(),
    )
