"""Ordnerauswahl für die Lights einer Beobachtungsrückmeldung (htmx-Fragment).

Routes::

    GET  /feedback/lights_folders  lights_folders()  -> _lights_folders.html (HTMX)
"""
from flask import render_template, request
from flask_login import login_required

from webapp.orders import orders
from webapp.orders.constants import USER_ROLE_USER
from webapp.orders.lights_storage import LightsStorageError, list_folder, normalize_path
from webapp.users.utils import role_required


@orders.route('/feedback/lights_folders', methods=['GET'])
@login_required
@role_required(USER_ROLE_USER)
def lights_folders():
    """Unterordner eines Lights-Ordners anzeigen; Pfad relativ zum Share-Wurzelordner."""
    error = None
    listing = None
    try:
        path = normalize_path(request.args.get('path', ''))
        listing = list_folder(path)
    except LightsStorageError as exc:
        error = str(exc)
        try:
            path = normalize_path(request.args.get('path', ''))
        except LightsStorageError:
            path = ''

    parts = path.split('/') if path else []
    breadcrumbs = [('/'.join(parts[:i + 1]), part) for i, part in enumerate(parts)]
    parent = '/'.join(parts[:-1]) if parts else None

    return render_template(
        '_lights_folders.html',
        path=path,
        listing=listing,
        error=error,
        breadcrumbs=breadcrumbs,
        parent=parent,
    )
