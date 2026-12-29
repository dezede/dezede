import io
import os
from subprocess import Popen, PIPE

from django.conf import settings
from django.contrib import messages
from django.contrib.sites.models import Site
from django.core.mail import EmailMessage, mail_admins
from django.http import HttpRequest
from django.template.loader import render_to_string
from django.utils import translation
from django.utils.translation import gettext_lazy as _
from rq.timeouts import JobTimeoutException

from accounts.models import HierarchicUser
from .cache import has_running_export, lock_exports_to_enqueue
from .text import remove_windows_newlines


def xelatex_to_pdf(source_code):
    """
    :param source_code: XeLaTeX source
    :type source_code: unicode
    :param sleep_step: Seconds between checks whether XeLaTeX has finished
    :type sleep_step: float
    :returns: file object
    :raises ValueError: When an error is found in XeLaTeX
                        or if it takes too much time.
    """
    source_code = remove_windows_newlines(source_code)

    tmp_dir = getattr(settings, 'TMP_DIR', str(settings.BASE_DIR / 'tmp'))
    if not os.path.exists(tmp_dir):
        os.makedirs(tmp_dir)

    tmp_filename = 'tmp.%s'
    file_abspath = os.path.join(tmp_dir, tmp_filename)
    with io.open(file_abspath % 'tex', 'w', encoding='utf-8') as f:
        f.write(source_code)

    p = Popen(['xelatex', tmp_filename % 'tex'],
              stdout=PIPE, stdin=PIPE, cwd=tmp_dir)

    try:
        out, err = p.communicate()
    except JobTimeoutException:
        p.kill()
        # Reaps the process, so none is left when the job ends.
        p.communicate()
        raise

    if p.returncode:
        e = RuntimeError('Error while generating PDF using XeLaTeX.')
        e.body = out.decode()
        raise e

    return open(file_abspath % 'pdf', 'rb')


def launch_export(job, request, data, file_extension, subject):
    if has_running_export(request.user.pk):
        messages.error(request,
                       _('Un export de votre part est déjà en cours. '
                         'Veuillez attendre la fin de celui-ci avant d’en '
                         'lancer un autre.'))
    else:
        with lock_exports_to_enqueue(request.user.pk):
            site = Site.objects.get_current(request)
            job.delay(data, request.user.pk, site.pk, request.LANGUAGE_CODE)
        messages.info(request,
                      _('La génération de l’export %s %s est en cours. '
                        'Un courriel le contenant vous sera envoyé d’ici '
                        'quelques minutes.') % (file_extension, subject))


def get_success_mail(subject, user, filename, file_content, content_type):
    body = _("""
        <p>Bonjour,</p>

        <p>
            Vous pouvez trouver en pièce jointe l’export %s
            que vous venez de demander.
        </p>

        <p>
            Bien cordialement,<br />
            L’équipe Dezède
        </p>
    """) % subject

    mail = EmailMessage(_('Export %s') % subject,
                        body=body, to=(user.email,))
    mail.content_subtype = 'html'
    mail.attach(filename, file_content, content_type)
    return mail


def get_failure_mail(subject, user):
    body = _("""
        <p>Bonjour,</p>

        <p>
            L’export %s que vous venez de demander
            a échoué.  Le développeur de Dezède a été averti par mail et
            va tenter de corriger cela dans les plus brefs délais.
        </p>

        <p>
            Bien cordialement,<br />
            L’équipe Dezède
        </p>
    """) % subject

    mail = EmailMessage(_('Échec de l’export %s')
                        % subject, body=body, to=(user.email,))
    mail.content_subtype = 'html'
    return mail


def get_split_failure_mail(subject, user):
    body = _("""
        <p>Bonjour,</p>

        <p>
            La séparation du PDF que vous venez de demander
            a échoué.  Le développeur de Dezède a été averti par mail et
            va tenter de corriger cela dans les plus brefs délais.
        </p>

        <p>
            Bien cordialement,<br />
            L’équipe Dezède
        </p>
    """)

    mail = EmailMessage(_('Échec de la séparation du PDF'),
                        body=body, to=(user.email,))
    mail.content_subtype = 'html'
    return mail


def send_pdf(context, template_name, subject, filename, user_pk, site_pk,
             language_code):
    translation.activate(language_code)
    user = HierarchicUser.objects.get(pk=user_pk)
    request = HttpRequest()
    request.user = user
    context.update(
        request=request,
        user=user,
        SITE=Site.objects.get(pk=site_pk),
        source_dict={})
    # Le document XeLaTeX est toujours composé avec l’option « french »
    # de babel : son contenu (données musicologiques, mise en forme)
    # doit donc toujours être rendu en français, quelle que soit la
    # langue de l’utilisateur ayant demandé l’export.
    with translation.override('fr'):
        tex = render_to_string(template_name, context)

    try:
        pdf_content = xelatex_to_pdf(tex).read()
    except RuntimeError as e:
        mail = get_failure_mail(subject, user)
        mail_admins(f'Error while generating `{filename}`', e.body)
    else:
        mail = get_success_mail(subject, user, f'{filename}.pdf', pdf_content,
                                'application/pdf')

    mail.send()


def send_export(exporter_instance, extension, subject, filename, user_pk,
                language_code):
    translation.activate(language_code)
    user = HierarchicUser.objects.get(pk=user_pk)
    request = HttpRequest()
    request.user = user
    file_content = getattr(exporter_instance, f'to_{extension}')()
    if isinstance(file_content, tuple):
        extension, file_content = file_content
    filename += f'.{extension}'
    get_success_mail(subject, user, filename, file_content,
                     exporter_instance.CONTENT_TYPES[extension]).send()
