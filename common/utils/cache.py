from contextlib import contextmanager

from django.conf import settings
from django.core.cache import cache


def get_user_lock_cache_key(user_pk):
    # A job must be able to release the lock when the database is down,
    # so the key only needs what the job receives.
    return f'dossiers__export_en_cours__{user_pk}'


def has_running_export(user_pk):
    return cache.get(get_user_lock_cache_key(user_pk), False)


def lock_exports(user_pk):
    # If no worker comes back to handle a killed job, only expiry unlocks.
    cache.set(get_user_lock_cache_key(user_pk), True,
              timeout=settings.RQ_QUEUES['default']['DEFAULT_TIMEOUT'])


def unlock_exports(user_pk):
    cache.delete(get_user_lock_cache_key(user_pk))


@contextmanager
def lock_exports_to_enqueue(user_pk):
    """
    Locks the user. The job releases the lock, so we only do it here
    when the job cannot be enqueued.
    """
    lock_exports(user_pk)
    try:
        yield
    except BaseException:
        unlock_exports(user_pk)
        raise
