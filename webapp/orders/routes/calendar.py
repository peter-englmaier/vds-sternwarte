"""Occupancy calendar.

Routes::

    GET  /orders/show_calendar  show_calendar()  -> calendar.html, _calendar.html (HTMX)
"""
from datetime import date, datetime

from flask import render_template, request
from flask_login import login_required

from webapp.orders import orders  # blueprint object
from webapp.model.db import Observatory
from webapp.orders.constants import USER_ROLE_USER
from webapp.orders.orderservices import calendar_service
from webapp.users.utils import role_required



class ValidHTMLId(str):
    """str-like class, but only accepts valid chars"""
    VALID_SET = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-")

    def __init__(self, id: str=""):
        if set(id) - self.VALID_SET != set():       # chars not in VALID_SET
            raise ValueError("illegal id string")
        super().__init__()
        self = id



# --------------------------------------------------------------------
# Belegungskalender anzeigen
# --------------------------------------------------------------------
@orders.route("/orders/show_calendar", methods=["GET"])
@login_required
@role_required(USER_ROLE_USER)
def show_calendar():
    """Show the occupancy calendar of one month.

    Shows planned and approved days and the moon phases. Query parameters:

    * ``selected``: date (``YYYY-MM-DD``) the user has chosen before. It is
      highlighted, and its month is shown unless ``year``/``month`` are given.
      Invalid values are ignored.
    * ``year``, ``month``: month to show, default is the month of ``selected``
      or else the current month.
    * ``observatory_id``: only show reservations of this observatory. Without
      it, the first observatory by name is shown; ``0`` or an invalid value
      shows the reservations of all observatories.
    * ``picker``: show the calendar as date picker.
    * ``target_id``, ``display_id``: ids of the input and display elements the
      date picker fills.

    For HTMX requests, only the partial ``_calendar.html`` is rendered.

    :return: rendered ``calendar.html`` or ``_calendar.html``.
    """
    selected = request.args.get("selected", type=date.fromisoformat)  # None if missing or invalid
    shown = selected or datetime.now()
    year = request.args.get("year", default=shown.year, type=int)
    month = request.args.get("month", default=shown.month, type=int)
    picker = request.args.get("picker", default=False, type=bool)
    target_id = request.args.get("target_id", default="request_date", type=ValidHTMLId)
    display_id = request.args.get("display_id", default="selected_date_display", type=ValidHTMLId)
    observatories = Observatory.query.order_by(Observatory.name).all()
    default_observatory_id = observatories[0].id if observatories else 0
    observatory_id = request.args.get("observatory_id", default=default_observatory_id, type=int) or 0
    if observatory_id not in {o.id for o in observatories}:
        observatory_id = 0  # 0: all observatories
    (cal, planned_days, approved_days,
     new_moon_days, phase1_moon_days, phase2_moon_days, phase3_moon_days,
     full_moon_days, phase5_moon_days, phase6_moon_days, phase7_moon_days) = calendar_service(year, month, observatory_id or None)
    today = date.today()

    template = "_calendar.html" if request.headers.get("HX-Request") else "calendar.html"
    month_name = [ "Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember" ]
    return render_template(
        template,
        datetime=datetime,
        cal=cal,
        planned_days=planned_days,
        approved_days=approved_days,
        full_moon_days=full_moon_days,
        phase1_moon_days=phase1_moon_days,
        phase2_moon_days=phase2_moon_days,
        phase3_moon_days=phase3_moon_days,
        new_moon_days=new_moon_days,
        phase5_moon_days=phase5_moon_days,
        phase6_moon_days=phase6_moon_days,
        phase7_moon_days=phase7_moon_days,
        month=month,
        year=year,
        selected_day=selected.day if selected and (selected.year, selected.month) == (year, month) else None,
        today_day=today.day,
        today_month=today.month,
        today_year=today.year,
        picker=picker,
        target_id=target_id,
        display_id=display_id,
        month_name=month_name,
        observatories=observatories,
        observatory_id=observatory_id,
    )
