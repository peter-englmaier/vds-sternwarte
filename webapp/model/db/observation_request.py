from datetime import datetime, timezone
from typing import Optional
from sqlalchemy import Time
from sqlalchemy.orm import Mapped, mapped_column, relationship
from webapp import db
from webapp.orders.constants import COORDINATE_SOURCE_USER, ORDER_STATUS_LABELS
from webapp.orders.coordinates import (
    format_coordinates, format_dec_units, format_ra_units, target_with_marker,
)


# ---------------------------------------------------------------
# ObservationRequest Kopfsatz
# ---------------------------------------------------------------
class ObservationRequest(db.Model):
    __tablename__ = 'observation_request'
    __table_args__ = {'sqlite_autoincrement': True}
    id: Mapped[int] = mapped_column(db.Integer, primary_key=True)
    name: Mapped[str] = mapped_column(db.String(100), unique=False, nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    date_created: Mapped[datetime] = mapped_column(db.DateTime, nullable=False, default=datetime.now(timezone.utc))
    request_date: Mapped[datetime] = mapped_column(db.DateTime, nullable=False)
    request_observatory_id: Mapped[int] = mapped_column(db.Integer, db.ForeignKey('observatory.id'), nullable=False)
    request_type: Mapped[str] = mapped_column(db.String(10), unique=False, nullable=False)  # Beobachtung, Führung, Wartung ...
    #request_purpose: Mapped[str] = mapped_column(db.String(100), unique=False, nullable=False)  # Pritty pictures, Wissenschaft, Forschung ...
    request_poweruser_id: Mapped[str] = mapped_column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    remark: Mapped[str] = mapped_column(db.String(2000), nullable=True)
    status: Mapped[str] = mapped_column(db.String(10), nullable=False, default='0')
        # Nur Rückmeldungskopien verweisen auf ihren Originalantrag.
    source_request_id: Mapped[Optional[int]] = mapped_column(
        db.Integer,
        db.ForeignKey('observation_request.id'),
        nullable=True,
        unique=True,
    )
    # Rückmeldungsangaben; bei Originalanträgen bleibt leer
    copied_at = db.Column(db.DateTime(timezone=True))
    completed_at = db.Column(db.DateTime(timezone=True))

    completed_by_id = db.Column(
        db.Integer,
        db.ForeignKey('user.id'),
    )

# Dies zeigt, ob die Rückmeldung hinsichtlich Objekten, Bildanzahl und Filtern mit dem Originalantrag übereinstimmt.

# True = Übereinstimmung, False = Abweichung, None = noch nicht bewertet.

    matches_request = db.Column(db.Boolean)

# Dies ist als Kommentarfeld für Abweichungen der tatsächlichen Beobachtung vom Originalantrag, z. B. weniger Aufnahmen oder andere Filter gedacht.

    deviations = db.Column(db.String(2000))
    
    positions = relationship(
        'ObservationRequestPosition',
        backref='observationrequest',
        cascade="all, delete-orphan",
        lazy='joined'
    )
    observatory_name = relationship('Observatory', backref='observation_request')

    @property
    def status_label(self):
        """Status as text for display (``ORDER_STATUS_LABELS``), ``"??"`` if unknown."""
        return ORDER_STATUS_LABELS.get(self.status, "??")

# ---------------------------------------------------------------
#  observationRequestPosition zum Kopfsatz gehörende Positionen
# ---------------------------------------------------------------
class ObservationRequestPosition(db.Model):
    __tablename__ = 'observation_request_position'
    __table_args__ = {'sqlite_autoincrement': True}
    id: Mapped[int] = mapped_column(db.Integer, primary_key=True)
    observation_request_id: Mapped[int] = mapped_column(db.Integer, db.ForeignKey('observation_request.id'), nullable=False)
    row_no: Mapped[int] = mapped_column(db.Integer, nullable=False)
    telescope_id: Mapped[int] = mapped_column(db.Integer, db.ForeignKey('telescope.id'), nullable=False)
    filterset_id: Mapped[int] = mapped_column(db.Integer, db.ForeignKey('filterset.id'), nullable=True)
    target_objecttype: Mapped[str] = mapped_column(db.String(200), unique=False, nullable=True)
    target: Mapped[str] = mapped_column(db.String(200), unique=False, nullable=True)
    target_coordinates: Mapped[str] = mapped_column(db.String(200), unique=False, nullable=True)
    target_coordinates_lock: Mapped[str] = mapped_column(db.String(1), unique=False, nullable=True, default='0')
    exposure_count: Mapped[int] = mapped_column(db.Integer, unique=False, nullable=True)
    exposure_time: Mapped[int] = mapped_column(db.Integer, unique=False, nullable=True)
    mosaic: Mapped[bool] = mapped_column(db.Boolean, nullable=False, default=False)
    exposure_gain: Mapped[int] = mapped_column(db.Integer, unique=False, nullable=True, default='0')
    exposure_offset: Mapped[int] = mapped_column(db.Integer, unique=False, nullable=True, default='0')
    exposure_dither: Mapped[int] = mapped_column(db.Integer, unique=False, nullable=True, default='1')
    exposure_focus: Mapped[int] = mapped_column(db.Integer, unique=False, nullable=True, default='1')
    exposure_starttime = mapped_column(Time, nullable=True)

    # --- Koordinaten-Spalten (existieren in SQLite) ---
    ra_h: Mapped[Optional[int]] = mapped_column(db.Integer, nullable=True)
    ra_m: Mapped[Optional[int]] = mapped_column(db.Integer, nullable=True)
    ra_s: Mapped[Optional[float]] = mapped_column(db.Float, nullable=True)

    dec_sign: Mapped[Optional[str]] = mapped_column(db.String(1), nullable=True)
    dec_d: Mapped[Optional[int]] = mapped_column(db.Integer, nullable=True)
    dec_m: Mapped[Optional[int]] = mapped_column(db.Integer, nullable=True)
    dec_s: Mapped[Optional[float]] = mapped_column(db.Float, nullable=True)

    # --- Block + Zeile im Block (existieren in SQLite) ---
    block_no: Mapped[int] = mapped_column(db.Integer, nullable=False, default=1)
    row_in_block: Mapped[int] = mapped_column(db.Integer, nullable=False, default=1)

    # Relativer Pfad zum Lights-Verzeichnis auf dem Share.
    lights_path: Mapped[Optional[str]] = mapped_column(db.String(500), nullable=True)

    # Nummer des Mosaik-Panels (nur bei Mosaik)
    mosaic_panel: Mapped[Optional[int]] = mapped_column(db.Integer, nullable=True)

    # Koordinaten J2000 in Grad, wie im Objektkatalog; ersetzen künftig
    # target_coordinates und ra_h … dec_s. Ohne bekannte Koordinaten NULL.
    ra_deg: Mapped[Optional[float]] = mapped_column(db.Float, nullable=True)
    dec_deg: Mapped[Optional[float]] = mapped_column(db.Float, nullable=True)
    # Herkunft der Koordinaten: COORDINATE_SOURCE_* (orders/constants.py); ohne Koordinaten NULL
    coordinate_source: Mapped[Optional[str]] = mapped_column(db.String(20), nullable=True)

    telescope = relationship('Telescope', backref='observation_request_position')
    filterset = relationship('Filterset', backref='observation_request_position')

    @property
    def has_own_coordinates(self):
        """Tell whether the coordinates were entered or changed by the requester."""
        return self.coordinate_source == COORDINATE_SOURCE_USER

    @property
    def target_label(self):
        """Object name for display; ``" (*)"`` marks own coordinates."""
        return target_with_marker(self.target, self.has_own_coordinates)

    @property
    def coordinates_text(self):
        """Coordinates as ``"HH:MM:SS.ss ±DD:MM:SS.ss"``; older rows fall back to ``target_coordinates``."""
        return format_coordinates(self.ra_deg, self.dec_deg) or (self.target_coordinates or '')

    @property
    def coordinates_lines(self):
        """Coordinates with units for display, one line each for RA and Dec.

        Returns
        -------
        list of (str, str)
            ``[("RA", "05h 35m 16.80s"), ("Dec", "-05° 23′ 24.00″")]``; without
            ``ra_deg``/``dec_deg`` (older rows) ``[("", target_coordinates)]``, or
            an empty list if no coordinates are known.
        """
        if self.ra_deg is not None and self.dec_deg is not None:
            return [("RA", format_ra_units(self.ra_deg)), ("Dec", format_dec_units(self.dec_deg))]
        return [("", self.target_coordinates)] if self.target_coordinates else []


class ObservationRequestLog(db.Model):
    __table_args__ = {'sqlite_autoincrement': True}
    id: Mapped[int] = mapped_column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('observation_request.id'))
    timestamp: Mapped[datetime] = mapped_column(db.DateTime, nullable=True, default=datetime.now(timezone.utc))
    type = db.Column(db.String(10))
    subtype = db.Column(db.String(10))
    text = db.Column(db.String(500))
