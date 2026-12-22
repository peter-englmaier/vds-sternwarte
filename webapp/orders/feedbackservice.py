from datetime import date, datetime, timezone

from sqlalchemy import null
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import aliased

from webapp import db
from webapp.model.db import (
    ObservationRequest,
    ObservationRequestPosition,
)

from webapp.orders.constants import (
    ORDER_STATUS_PU_ASSIGNED,
    ORDER_STATUS_PU_ACCEPTED,
    ORDER_STATUS_CONFIRMED,
    ORDER_STATUS_EXECUTED,
    ORDER_STATUS_PICURES_READY,
    ORDER_STATUS_STATISTICS_OPEN,
    ORDER_STATUS_DOCUMENTED,
    USER_ROLE_ADMIN,
)

def can_edit_feedback(feedback, user, is_admin=None):
    """Darf ``user`` die abgeschlossene Rückmeldung korrigieren?

    Gilt für die Bearbeiten-Route und den Stift in der Beobachtungsdatenbank.

    Parameters
    ----------
    feedback : ObservationRequest
        Rückmeldung.
    user : User
        Angemeldeter Benutzer.
    is_admin : bool, optional
        Admin-Status von ``user``, falls schon bekannt. Listen ermitteln ihn einmal
        statt je Zeile (has_role fragt die Datenbank).

    Returns
    -------
    bool
        True für Rückmeldungen zu einem Antrag (mit source_request_id) im Status
        dokumentiert, wenn ``user`` Antragsteller oder Admin ist.
    """
    if feedback.source_request_id is None or feedback.status != ORDER_STATUS_DOCUMENTED:
        return False
    if feedback.user_id == user.id:
        return True
    return user.has_role(USER_ROLE_ADMIN) if is_admin is None else is_admin


# Geeignete vergangene Anträge werden in die Beobachtungsrückmeldung übernommen.
# Abarbeitung der Anträge

HEAD_COLUMNS = tuple(
    column.name
    for column in ObservationRequest.__table__.columns
    if column.name not in (
        'id',
        'status',
        'source_request_id',
        'copied_at',
        'completed_at',
        'completed_by_id',
        'matches_request',
        'deviations',
    )
)

POSITION_COLUMNS = tuple(
    column.name
    for column in ObservationRequestPosition.__table__.columns
    if column.name != 'id'
)


def copy_due_feedback(user_id=None, poweruser_id=None):
    """Fällige vergangene Anträge als offene Beobachtungsrückmeldung kopieren.

    Parameters
    ----------
    user_id : int, optional
        Nur Anträge dieses Antragstellers.
    poweruser_id : int, optional
        Nur Anträge, bei denen dieser Benutzer als PowerUser eingetragen ist.

    Returns
    -------
    int
        Anzahl der angelegten Rückmeldungen.
    """
    feedback_copy = aliased(ObservationRequest)
    query = ObservationRequest.query.filter(
        ObservationRequest.source_request_id.is_(None),
        ObservationRequest.request_date < date.today(),

        ObservationRequest.request_type.in_(
            ('B', 'F', 'S', 'G')
        ),

        ObservationRequest.status.in_([
            ORDER_STATUS_PU_ASSIGNED,
            ORDER_STATUS_PU_ACCEPTED,
            ORDER_STATUS_CONFIRMED,
            ORDER_STATUS_EXECUTED,
            ORDER_STATUS_PICURES_READY,
        ]),

        ~db.session.query(feedback_copy.id)
        .filter(
            feedback_copy.source_request_id
            == ObservationRequest.id
        )
        .exists(),
    )

    if user_id is not None:
        query = query.filter(
            ObservationRequest.user_id == user_id
        )

    if poweruser_id is not None:
        query = query.filter(
            ObservationRequest.request_poweruser_id == poweruser_id
        )

    copied = 0

    for order in query.order_by(ObservationRequest.id).all():
        try:
            with db.session.begin_nested():
                feedback = ObservationRequest(
                    source_request_id=order.id,
                    status=ORDER_STATUS_STATISTICS_OPEN,
                    copied_at=datetime.now(timezone.utc),
                    **{
                        name: getattr(order, name)
                        if getattr(order, name) is not None
                            else null()                        
                        for name in HEAD_COLUMNS
                    },
                )

                for position in order.positions:
                    feedback.positions.append(
                        ObservationRequestPosition(                            
                            **{
                                name: getattr(position, name)
                                if getattr(position, name) is not None
                                    else null()                                
                                for name in POSITION_COLUMNS
                                if name != 'observation_request_id'
                            },
                        )
                    )

                db.session.add(feedback)
                db.session.flush()

            copied += 1

        except IntegrityError:
            existing = ObservationRequest.query.filter_by(
                source_request_id=order.id
            ).first()

            if existing is None:
                raise

    db.session.commit()
    return copied