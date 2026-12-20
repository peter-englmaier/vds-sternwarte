from flask_wtf import FlaskForm
from wtforms import StringField, IntegerField, FloatField, SubmitField, FieldList, FormField, SelectField, BooleanField
from wtforms.fields.datetime import DateField, TimeField
from wtforms.fields.simple import HiddenField, TextAreaField
from wtforms.validators import DataRequired, InputRequired, NumberRange, Optional, ValidationError
from datetime import date
from .constants import REQUEST_CHOICES

from webapp.model.db import  Telescope, Filterset, Observatory, \
    ObjectTypes, MotivationTypes, User


def telescope_query(observatory_id):
    if observatory_id is None:
        return []
    return (
        Telescope.query
        .filter_by(observatory_id=observatory_id)
        .order_by(Telescope.name)
        .all()
    )

def observatory_query():  # Im Kopfsatz
    return(
        Observatory.query
        .order_by(Observatory.name)
        .all()
    )

def poweruser_query():  # Im Kopfsatz
    return User.by_role('poweruser')



def objecttype_query():
    return (
        ObjectTypes.query
        .order_by(ObjectTypes.Objecttype)
        .all()
    )

def motivation_query():
    return MotivationTypes.query.order_by(MotivationTypes.Motivation).all()

def filterset_query(telescope_id):
    return (
        Filterset.query
        .filter_by(telescope_id=int(telescope_id))
        .order_by(Filterset.priority)
        .all()
    )


def date_in_future(form, field):
    if field.data is not None and field.data <= date.today():
        raise ValidationError('Das Datum muss in der Zukunft liegen.')

# Kopfsatz eines Antrags
class ObservationRequestHead(FlaskForm):
    class Meta:
        csrf = False

    status_label = HiddenField()
    request_date = DateField('Datum', format='%Y-%m-%d', validators=[DataRequired() ])
    requester_name = StringField('Beteiligte', validators=[DataRequired()])
    observatory_name = SelectField('Observatorium', choices=[], validators=[DataRequired()])
    #request_purpose = SelectField('Motivation', choices=[])
    poweruser_name = SelectField('Wunsch Poweruser', choices=[])
    request_type = SelectField('Type', choices=REQUEST_CHOICES)
    remark = TextAreaField('Anmerkungen')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # Wenn nur ein Eintrag existiert → automatisch diesen Eintrag setzen, kein „Auswählen“
        # Wenn mehr als ein Eintrag existiert → Dropdown
        observatories = observatory_query()
        if len(observatories) == 1:
            # Nur ein Eintrag → direkt setzen
            single = observatories[0]
            self.observatory_name.choices = [
            (str(single.id), single.name)
            ]
            self.observatory_name.data = str(single.id)
        else:
            # Mehrere Einträge → normale Auswahl mit "Auswählen"
            self.observatory_name.choices = [
               ('', 'Auswählen')
               ] + [
            (str(x.id), x.name) for x in observatories
            ]

        self.poweruser_name.choices = [('', 'Auswählen oder leer lassen')] + [
            (str(x.id), x.display_name()) for x in poweruser_query()
        ]


def int_or_none(value):
    """Coerce a select value to ``int``; empty values become ``None``.

    Needed for the placeholder option ``("", "Auswählen")``: with plain
    ``int`` rendering the select raises ``ValueError``.

    :param value: posted or stored value of the select field.
    :return: the value as ``int`` or ``None``.
    """
    if value in ("", None):
        return None
    return int(value)


# Positionen des Antrags
class ObservationRequestPositionForm(FlaskForm):
    class Meta:
        csrf = False
    telescope_id = SelectField('Teleskop', choices=[], coerce=int_or_none, validators=[DataRequired()])
    filterset_id = SelectField('Filterset', choices=[], coerce=int_or_none, validators=[DataRequired()])
    target = StringField('Objekt-Name', validators=[DataRequired()])
    target_objecttype = SelectField('Objekttyp', choices=[], validators=[DataRequired()])
    target_coordinates = StringField('Target_coordinates')
    target_coordinates_lock = BooleanField('target_coordinates_lock')
    # target_coordinates zerlegt; nur zur Anzeige in den Koordinatenfeldern des Blocks
    # (position_block.html). Gespeichert wird aus target_coordinates (save_positions_service).
    ra_h = IntegerField('ra_h', validators=[Optional()])
    ra_m = IntegerField('ra_m', validators=[Optional()])
    ra_s = FloatField('ra_s', validators=[Optional()])
    dec_sign = StringField('dec_sign', validators=[Optional()])
    dec_d = IntegerField('dec_d', validators=[Optional()])
    dec_m = IntegerField('dec_m', validators=[Optional()])
    dec_s = FloatField('dec_s', validators=[Optional()])
    # Herkunft der gespeicherten Koordinaten (COORDINATE_SOURCE_*); nur zur Anzeige des
    # Hakens "Eigene Koordinaten", wird nicht gerendert. save_positions_service bestimmt
    # die Herkunft beim Speichern selbst.
    coordinate_source = StringField('coordinate_source', validators=[Optional()])
    exposure_starttime = TimeField('exposure_starttime', format='%H:%M')
    exposure_count  = IntegerField('Menge', validators=[InputRequired(), NumberRange(min=1)])
    exposure_time   = IntegerField('exposure_time', validators=[InputRequired(), NumberRange(min=1)])
    mosaic = BooleanField('Mosaik')
    # Panelnummer gilt für den ganzen Block; > 0 macht den Block zum Mosaik
    mosaic_panel = IntegerField('Panel', validators=[Optional(), NumberRange(min=1, max=999)])
    exposure_gain   = IntegerField('exposure_gain', validators=[InputRequired(), NumberRange(min=0)])
    exposure_offset = IntegerField('exposure_offset', validators=[InputRequired(), NumberRange(min=0)])
    exposure_focus  = IntegerField('exposure_focus', validators=[InputRequired(), NumberRange(min=0)])
    exposure_dither = IntegerField('exposure_dither', validators=[InputRequired(), NumberRange(min=0)])

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.target_objecttype.choices = [('-1', 'Auswählen oder leerlassen')] + [
            (x.Objecttype, x.Objecttype) for x in objecttype_query()
        ]
        self.filterset_id.choices = [('-2', 'Auswählen')] + [
            (x.name, x.name) for x in filterset_query(-1)
        ]


# Kopf und Positionen
class ObservationRequestPositionsForm(FlaskForm):
    order_id = HiddenField()
    head = FormField(ObservationRequestHead)
    positions = FieldList(FormField(ObservationRequestPositionForm), min_entries=0)
    submit = SubmitField('Speichern')

# Reject Order
class RejectOrderForm(FlaskForm):
    order_id = HiddenField()
    info = TextAreaField('Begründung für Ablehnung')
    submit = SubmitField('Ablehnen und Mail versenden')
    cancel = SubmitField('Zurück zur Approver Seite')
