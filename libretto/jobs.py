import re
from datetime import datetime
from pathlib import Path
from subprocess import Popen, check_output
from tempfile import TemporaryDirectory

from django.core.files.base import ContentFile
from django.db import transaction
from django.utils.translation import gettext_lazy as _
from tqdm import trange

from common.utils.export import (
    get_split_failure_mail, send_export, send_pdf,
)
from common.utils.export_job import export_job, set_export_subject
from common.utils.file import FileAnalyzer
from libretto.export import EvenementExporter, Source
from libretto.models import Evenement


def create_image_from_pdf(pdf_path, page_index, image_path: Path):
    assert image_path.suffix == '.jpg'
    p = Popen([
        'pdftoppm',
        '-r', '300',  # Utilise une densité de 300 dpi pour assurer une
                      # haute qualité.
        '-scale-to', '3000',  # S’assure que la taille de l’image finale ne
                              # dépasse pas 3000 pixels de largeur ou hauteur.
        '-cropbox',  # Utilise la CropBox du PDF pour déterminer les dimensions
                     # de la partie affichée de la page.
        '-jpeg',
        # Progressive JPEGs reduce the size while making a nicer browser load.
        '-jpegopt', 'quality=85,progressive=y',
        # Only the current page.
        '-f', str(page_index + 1), '-l', str(page_index + 1), '-singlefile',
        pdf_path, str(image_path.with_suffix('')),
    ])
    p.wait()


def get_pdf_num_pages(path):
    return int(
        re.search(
            r'^Pages:\s+(\d+)$',
            check_output(['pdfinfo', path]).decode(),
            flags=re.MULTILINE
        ).group(1)
    )


def get_split_pdf_admin_title(arguments, subject):
    source_pk = arguments['source_pk']
    title = f'PDF split of source {source_pk}'
    # The name is a bonus: the admins must be warned even if it fails.
    try:
        return f'{title} ({Source.objects.get(pk=source_pk)})'
    except Exception:
        return title


@export_job(failure_mail=get_split_failure_mail,
            admin_title=get_split_pdf_admin_title)
@transaction.atomic
def split_pdf(source_pk, user_pk):
    source = Source.objects.get(pk=source_pk)
    assert source.is_pdf()
    assert not source.children.exists()
    f = source.fichier
    num_pages = get_pdf_num_pages(f.path)

    with TemporaryDirectory() as tmp:
        for i in trange(num_pages):
            image_path = Path(tmp) / f'{Path(f.name).stem}_{i}.jpg'
            create_image_from_pdf(f.path, i, image_path)
            cf = ContentFile(image_path.read_bytes(), image_path.name)
            page = i + 1
            source_page = Source.objects.create(
                parent=source, position=page, page=page, type=source.type,
                fichier=cf, type_fichier=FileAnalyzer.IMAGE,
                owner=source.owner,
            )
            # Generates thumbnails.
            source_page.small_thumbnail
            source_page.medium_thumbnail


@export_job
def events_to_pdf(pk_list, user_pk, site_pk, language_code):
    evenements = Evenement.objects.filter(pk__in=pk_list)
    context = {'evenements': evenements.prefetch_all}
    template_name = 'libretto/evenement_list.tex'
    n = len(pk_list)
    subject = _('de %s événements') % n
    set_export_subject(subject)
    filename = '%s-evenements_%s' % (n, datetime.today().date().isoformat())
    send_pdf(context, template_name, subject, filename, user_pk, site_pk,
             language_code)


def export_events(extension):
    def inner(pk_list, user_pk, site_pk, language_code):
        exporter = EvenementExporter(Evenement.objects.filter(pk__in=pk_list))
        n = len(pk_list)
        subject = _('de %s événements') % n
        set_export_subject(subject)
        filename = f'{n}-evenements_{datetime.today().date().isoformat()}'
        send_export(exporter, extension, subject, filename, user_pk,
                    language_code)
    return inner


@export_job
def events_to_json(pk_list, user_pk, site_pk, language_code):
    export_events('json')(pk_list, user_pk, site_pk, language_code)


@export_job
def events_to_csv(pk_list, user_pk, site_pk, language_code):
    export_events('csv')(pk_list, user_pk, site_pk, language_code)


@export_job
def events_to_xlsx(pk_list, user_pk, site_pk, language_code):
    export_events('xlsx')(pk_list, user_pk, site_pk, language_code)
