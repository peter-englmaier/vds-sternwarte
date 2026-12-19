"""Details of one occupied calendar day, shown as popup in the calendar.

Routes::

    GET  /orders/calendar_day  calendar_day()  -> _calendar_day.html (HTMX fragment)
"""
from datetime import date

from flask import abort, render_template, request
from flask_login import login_required

from webapp.model.db import Observatory
from webapp.orders import orders  # blueprint object
from webapp.orders.constants import USER_ROLE_USER
from webapp.orders.orderservices import calendar_day_service
from webapp.users.utils import role_required


# --------------------------------------------------------------------
# Details eines belegten Tages (Popup im Belegungskalender)
# --------------------------------------------------------------------
@orders.route("/orders/calendar_day", methods=["GET"])
@login_required
@role_required(USER_ROLE_USER)
def calendar_day():
    """Show who occupies one day: owner, power user, objects and comment.

    Query parameters:

    * ``day``: the date (``YYYY-MM-DD``); missing or invalid values give 400.
    * ``observatory_id``: only this observatory; ``0`` or missing shows all
      observatories.

    :return: rendered ``_calendar_day.html`` fragment.
    """
    day = request.args.get("day", type=date.fromisoformat, default=None) # None if missing or invalid
    if day is None:
        abort(400)
    observatory_id = request.args.get("observatory_id", default=0, type=int)
    if observatory_id: # if non zero, must be valid
        Observatory.query.get_or_404(observatory_id)
    entries = calendar_day_service(day, observatory_id or None)
    return render_template(
        "_calendar_day.html",
        entries=entries,
        show_observatory=not observatory_id,
    )
