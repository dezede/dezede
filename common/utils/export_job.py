import inspect
import logging
from functools import partial

from django.conf import settings
from django.core.mail import mail_admins
from django.db import connection
from django.utils import translation
from django_rq import job
from rq import get_current_job
from rq.job import Job

from accounts.models import HierarchicUser
from .cache import unlock_exports
from .export import get_failure_mail


logger = logging.getLogger(__name__)


def get_export_admin_title(arguments, subject):
    return f'Export {subject}'


def export_job(func=None, *, failure_mail=get_failure_mail,
               admin_title=get_export_admin_title):
    """
    Like `@job`, for a job that runs while the exports of its user are locked.
    It must have a `user_pk` parameter, and may have a `language_code` one.
    """
    if func is None:
        return partial(export_job, failure_mail=failure_mail,
                       admin_title=admin_title)
    # Also tells these jobs apart from the other ones.
    func.failure_mail = failure_mail
    func.admin_title = admin_title
    return job(func)


def get_job_arguments(job):
    return inspect.signature(job.func).bind(*job.args, **job.kwargs).arguments


def set_export_subject(subject):
    # Kept in Redis: the failure may be handled by another process.
    job = get_current_job()
    if job is not None:
        job.meta['subject'] = str(subject)
        job.save_meta()


def release_after_success(job):
    unlock_exports(get_job_arguments(job)['user_pk'])
    # A worker killed from now on must not report a failure.
    job.meta['done'] = True
    job.save_meta()


def close_db_connection():
    # A connection left open in the worker process would be shared
    # with the next work horses it forks.
    if not connection.in_atomic_block:
        connection.close()


def handle_export_failure(job, error):
    failure_mail = getattr(job.func, 'failure_mail', None)
    if failure_mail is None:
        return
    meta = job.get_meta()
    if meta.get('done'):
        return
    arguments = get_job_arguments(job)
    user_pk = arguments['user_pk']
    language_code = arguments.get('language_code', settings.LANGUAGE_CODE)
    unlock_exports(user_pk)
    subject = meta.get('subject', '')
    # A mail that cannot be sent must not prevent the other one.
    close_db_connection()
    try:
        title = job.func.admin_title(arguments, subject)
        # A mail subject cannot hold a newline, and `subject` may be empty.
        mail_admins(' '.join(f'{title} failed for user {user_pk}'.split()),
                    error)
    except Exception:
        logger.exception('Could not warn the admins of a failed export.')
    try:
        close_db_connection()
        with translation.override(language_code):
            user = HierarchicUser.objects.get(pk=user_pk)
            failure_mail(subject, user).send()
    except Exception:
        logger.exception('Could not warn the user of a failed export.')
    finally:
        close_db_connection()


class LockAwareJob(Job):
    def perform(self):
        result = super().perform()
        # Only reached on success. RQ’s `_handle_success` would not do,
        # as it is skipped when the result is not kept.
        if getattr(self.func, 'failure_mail', None) is not None:
            release_after_success(self)
        return result

    def _handle_failure(self, exc_string, pipeline, worker_name=''):
        # Private, but it is the only step RQ runs for every failure:
        # exception, timeout, killed work horse and abandoned job.
        # `on_failure` and exception handlers each miss some of these.
        try:
            handle_export_failure(self, exc_string)
        except Exception:
            # Raising here would stop the worker.
            logger.exception('Could not handle a failed export.')
        super()._handle_failure(exc_string, pipeline, worker_name=worker_name)
