"""Static page that explains the order statuses and their flow.

Linked from the "Status" column header in orders.html.

Routes::

    GET   /orders/status  status_flow()  -> status_flow.html
"""
from flask import render_template
from flask_login import login_required

from webapp.orders import orders  # blueprint object
from webapp.orders.constants import USER_ROLE_USER
from webapp.users.utils import role_required


# --------------------------------------------------------------------
# Ablauf der Antragsstati anzeigen
# --------------------------------------------------------------------
@orders.route("/orders/status", methods=["GET"])
@login_required
@role_required(USER_ROLE_USER)
def status_flow():
    """Show the flow diagram and the description of the order statuses.

    :return: rendered ``status_flow.html``.
    """
    return render_template("status_flow.html", title="Ablauf eines Antrags")
