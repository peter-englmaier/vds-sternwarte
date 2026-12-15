# mail_steps.py
# Steps that capture outgoing mails (flask-mail) in @db scenarios.
# Celery tasks are run eagerly, so that mails queued with .delay() are sent
# inside the scenario without a worker.

from behave import given, then
from webapp import mail


@given(u'outgoing mails are captured')
def capture_mails(context):
    celery_conf = context._flask_app.extensions['celery'].conf
    old_eager = celery_conf.task_always_eager
    celery_conf.task_always_eager = True
    context.add_cleanup(setattr, celery_conf, 'task_always_eager', old_eager)

    recorder = mail.record_messages()
    context.outbox = recorder.__enter__()
    context.add_cleanup(recorder.__exit__, None, None, None)


def _mails_to(context, address):
    return [m for m in context.outbox if address in m.recipients]


@then(u'a mail with subject "{subject}" was sent to "{address}"')
def mail_with_subject_sent(context, subject, address):
    subjects = [m.subject for m in _mails_to(context, address)]
    assert subject in subjects, \
        f'No mail "{subject}" to {address}; subjects sent to it: {subjects}'


@then(u'the mail to "{address}" contains "{text}"')
def mail_contains(context, address, text):
    mails = _mails_to(context, address)
    assert mails, f'No mail sent to {address}'
    assert any(text in m.body for m in mails), \
        f'"{text}" not found in mails to {address}'


@then(u'no mail was sent to "{address}"')
def no_mail_to(context, address):
    assert not _mails_to(context, address), \
        f'Unexpected mail to {address}'


@then(u'exactly {count:d} mail was sent')
@then(u'exactly {count:d} mails were sent')
def mail_count(context, count):
    assert len(context.outbox) == count, \
        f'Expected {count} mails, got {len(context.outbox)}: {[m.subject for m in context.outbox]}'


@then(u'no mail was sent')
def no_mail(context):
    assert not context.outbox, \
        f'Unexpected mails: {[m.subject for m in context.outbox]}'
