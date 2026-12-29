import uuid
from smtplib import SMTPException
from subprocess import Popen
from unittest.mock import MagicMock, patch

from django.conf import settings
from django.core import mail
from django.core.cache import cache
from django.test import RequestFactory, TestCase
from django_rq.jobs import get_job_class
from django_rq.queues import get_connection
from rq import Queue, SimpleWorker
from rq.registry import StartedJobRegistry

from accounts.models import HierarchicUser
from common.utils.cache import (
    get_user_lock_cache_key, has_running_export, lock_exports,
    unlock_exports,
)
from common.utils.export import launch_export
from common.utils.export_job import LockAwareJob
from dossiers.jobs import dossier_to_pdf, dossier_to_xlsx
from dossiers.models import Dossier
from dossiers.rest import DossierViewSet
from libretto.admin import split_pdf as split_pdf_action
from libretto.jobs import (
    events_to_csv, events_to_json, events_to_pdf, events_to_xlsx, split_pdf,
)
from libretto.models import Source, TypeDeSource


class ExportLockTestCase(TestCase):
    def setUp(self):
        self.user = HierarchicUser.objects.create_user(
            'export-lock', 'export-lock@example.com', 'password')
        # The test cache is the one of the dev site: only remove our key.
        key = get_user_lock_cache_key(self.user.pk)
        cache.delete(key)
        self.addCleanup(cache.delete, key)


class JobTest(ExportLockTestCase):
    def setUp(self):
        super().setUp()
        # A queue of our own, that the worker of the dev site ignores.
        self.queue = Queue(
            f'test-export-lock-{uuid.uuid4().hex}',
            connection=get_connection('default'), job_class=LockAwareJob)
        self.addCleanup(self.delete_queue)

    def delete_queue(self):
        connection = self.queue.connection
        for job_id in self.queue.failed_job_registry.get_job_ids():
            LockAwareJob.fetch(job_id, connection=connection).delete()
            # RQ keeps the results for a year.
            connection.delete(f'rq:results:{job_id}')
        self.queue.delete(delete_jobs=True)
        connection.delete(self.queue.failed_job_registry.key,
                          self.queue.finished_job_registry.key,
                          self.queue.started_job_registry.key)

    def run_job(self, func, *args, **kwargs):
        lock_exports(self.user.pk)
        mail.outbox = []
        job = self.queue.enqueue(func, args=args, **kwargs)
        SimpleWorker(
            [self.queue], connection=self.queue.connection,
            job_class=LockAwareJob,
        ).work(burst=True)
        return job

    def sent(self):
        # Leaves out the mail that the logging of RQ sends to the admins.
        error = f'{settings.EMAIL_SUBJECT_PREFIX}ERROR'
        return [m for m in mail.outbox if not m.subject.startswith(error)]

    def assertFailureReported(self, job):
        self.assertFalse(has_running_export(self.user.pk))
        self.assertIn(job.id, self.queue.failed_job_registry)
        self.assertEqual(
            sorted(m.to for m in self.sent()),
            sorted([[self.user.email], [a[1] for a in settings.ADMINS]]))

    def user_mail(self):
        return next(m for m in mail.outbox if m.to == [self.user.email])

    def testWorkerUsesOurJobClass(self):
        self.assertIs(get_job_class(), LockAwareJob)

    def testErrorBeforeSending(self):
        # None of these objects exist.
        cases = (
            (dossier_to_pdf, (0, self.user.pk, 1, 'fr')),
            (dossier_to_xlsx, ({'dossier': 0}, self.user.pk, 1, 'fr')),
            (split_pdf, (0, self.user.pk)),
        )
        for func, args in cases:
            with self.subTest(func.__name__):
                self.assertFailureReported(self.run_job(func, *args))

    def testErrorWhileExporting(self):
        for func, extension in ((events_to_json, 'json'),
                                (events_to_csv, 'csv'),
                                (events_to_xlsx, 'xlsx')):
            with self.subTest(extension), patch(
                    f'libretto.export.EvenementExporter.to_{extension}',
                    side_effect=ValueError('boom')):
                job = self.run_job(func, [], self.user.pk, 1, 'fr')
                self.assertFailureReported(job)
                self.assertIn('de 0 événements', self.user_mail().subject)
                self.assertIn('ValueError: boom',
                              job.latest_result().exc_string)

    def testTimeoutInXelatex(self):
        # A real XeLaTeX that never ends.
        processes = []

        def popen(*args, **kwargs):
            processes.append(Popen(*args, **kwargs))
            return processes[-1]

        with patch('common.utils.export.render_to_string',
                   return_value=r'\def\x{\x}\x'), \
                patch('common.utils.export.Popen', popen):
            job = self.run_job(events_to_pdf, [], self.user.pk, 1, 'fr',
                               job_timeout=3)
        self.assertFailureReported(job)
        self.assertIn('JobTimeoutException', job.latest_result().exc_string)
        # Killed and reaped.
        self.assertEqual(processes[0].returncode, -9)

    def testSuccess(self):
        # RQ skips its own success step when the result is not kept.
        for result_ttl in (None, 0):
            with self.subTest(result_ttl=result_ttl), patch(
                    'common.utils.export.xelatex_to_pdf') as xelatex:
                xelatex.return_value.read.return_value = b'%PDF'
                job = self.run_job(events_to_pdf, [], self.user.pk, 1, 'fr',
                                   result_ttl=result_ttl)
                self.assertFalse(has_running_export(self.user.pk))
                self.assertEqual([m.to for m in mail.outbox],
                                 [[self.user.email]])
                if result_ttl is None:
                    self.assertTrue(job.get_meta()['done'])

    def admin_subject(self):
        admins = [a[1] for a in settings.ADMINS]
        subject, = [m.subject for m in self.sent() if m.to == admins]
        return subject.removeprefix(settings.EMAIL_SUBJECT_PREFIX)

    def testAdminSubject(self):
        user = f'failed for user {self.user.pk}'
        source = Source.objects.create(
            titre='Le Figaro',
            type=TypeDeSource.objects.create(nom='journal',
                                             nom_pluriel='journaux'))
        # This source is not a PDF, and the other objects do not exist.
        cases = (
            (split_pdf, (source.pk, self.user.pk),
             f'PDF split of source {source.pk} ({source}) {user}'),
            (split_pdf, (0, self.user.pk), f'PDF split of source 0 {user}'),
            (dossier_to_pdf, (0, self.user.pk, 1, 'fr'), f'Export {user}'),
        )
        for func, args, expected in cases:
            with self.subTest(expected):
                self.run_job(func, *args)
                self.assertEqual(self.admin_subject(), expected)

    def testSplitFailureMail(self):
        self.run_job(split_pdf, 0, self.user.pk)
        user_mail = self.user_mail()
        self.assertEqual(user_mail.subject, 'Échec de la séparation du PDF')
        self.assertIn('La séparation du PDF', user_mail.body)
        self.assertNotIn('L’export', user_mail.body)

    def testAbandonedJob(self):
        for done in (False, True):
            with self.subTest(done=done):
                lock_exports(self.user.pk)
                mail.outbox = []
                job = self.queue.enqueue(
                    events_to_json, args=([], self.user.pk, 1, 'fr'),
                    meta={'done': done})
                self.queue.remove(job)
                registry = StartedJobRegistry(
                    queue=self.queue, job_class=LockAwareJob)
                self.queue.connection.zadd(registry.key, {f'{job.id}:x': 1})
                registry.cleanup()
                self.assertEqual(has_running_export(self.user.pk), done)
                self.assertEqual(len(mail.outbox), 0 if done else 2)

    def testOtherJobIsIgnored(self):
        job = self.run_job('operator.truediv', 'x', self.user.pk)
        self.assertIn(job.id, self.queue.failed_job_registry)
        self.assertTrue(has_running_export(self.user.pk))
        self.assertEqual(self.sent(), [])

    def testXelatexError(self):
        error = RuntimeError('XeLaTeX')
        error.body = 'log'
        with patch('common.utils.export.xelatex_to_pdf', side_effect=error):
            self.run_job(events_to_pdf, [], self.user.pk, 1, 'fr')
        self.assertFalse(has_running_export(self.user.pk))
        self.assertEqual(len(mail.outbox), 2)

    def testMailServerDown(self):
        failure_mail = MagicMock()
        failure_mail.return_value.send.side_effect = SMTPException('down')
        with patch('common.utils.export_job.mail_admins',
                   side_effect=SMTPException('down')), \
                patch.object(events_to_json, 'failure_mail', failure_mail), \
                patch('libretto.export.EvenementExporter.to_json',
                      side_effect=ValueError('boom')), \
                self.assertLogs('common.utils.export_job', 'ERROR'):
            job = self.run_job(events_to_json, [], self.user.pk, 1, 'fr')
        self.assertFalse(has_running_export(self.user.pk))
        failure_mail.return_value.send.assert_called_once()
        self.assertIn('ValueError: boom', job.latest_result().exc_string)


class EnqueueTest(ExportLockTestCase):
    def request(self):
        request = RequestFactory().get('/')
        request.user = self.user
        request.LANGUAGE_CODE = 'fr'
        return request

    def testLockExpiresWithTheJobTimeout(self):
        lock_exports(self.user.pk)
        timeout = settings.RQ_QUEUES['default']['DEFAULT_TIMEOUT']
        ttl = cache.ttl(get_user_lock_cache_key(self.user.pk))
        self.assertTrue(timeout - 60 < ttl <= timeout, ttl)

    def testLaunchExport(self):
        with patch.object(events_to_json, 'delay',
                          side_effect=ConnectionError), \
                self.assertRaises(ConnectionError):
            launch_export(events_to_json, self.request(), [], 'JSON', '')
        self.assertFalse(has_running_export(self.user.pk))

    def testSplitPdfAction(self):
        queryset = MagicMock()
        queryset.published.return_value.filter.return_value = [Source(pk=1)]
        with patch('libretto.admin.split_pdf_job.delay',
                   side_effect=ConnectionError), \
                self.assertRaises(ConnectionError):
            split_pdf_action(None, self.request(), queryset)
        self.assertFalse(has_running_export(self.user.pk))


class ApiEnqueueTest(ExportLockTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.user)
        # The action only needs the key of the dossier.
        patcher = patch.object(DossierViewSet, 'get_object',
                               return_value=Dossier(pk=1))
        patcher.start()
        self.addCleanup(patcher.stop)

    def cases(self):
        return (
            (events_to_json, '/api/evenements/export/', {'format': 'json'}),
            (dossier_to_pdf, '/api/public/dossiers/1/export_pdf/', {}),
        )

    def testSuccess(self):
        for job, url, data in self.cases():
            with self.subTest(url), patch.object(job, 'delay') as delay:
                unlock_exports(self.user.pk)
                response = self.client.post(url, data)
                self.assertEqual(response.status_code, 202)
                delay.assert_called_once()
                self.assertTrue(has_running_export(self.user.pk))

    def testAlreadyRunning(self):
        lock_exports(self.user.pk)
        for job, url, data in self.cases():
            with self.subTest(url), patch.object(job, 'delay') as delay:
                response = self.client.post(url, data)
                self.assertEqual(response.status_code, 409)
                delay.assert_not_called()

    def testEnqueueError(self):
        for job, url, data in self.cases():
            with self.subTest(url), patch.object(
                    job, 'delay', side_effect=ConnectionError):
                with self.assertRaises(ConnectionError):
                    self.client.post(url, data)
                self.assertFalse(has_running_export(self.user.pk))
