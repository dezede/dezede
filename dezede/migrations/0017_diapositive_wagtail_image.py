import os

from django.core.files.images import get_image_dimensions
from django.core.files.storage import default_storage
from django.db import migrations, models
import django.db.models.deletion

SLIDER_LG_WIDTH = 1140
SLIDER_HEIGHT = 450
HALF_THRESHOLD = 0.6


def parse_crop(cropping):
    try:
        x1, y1, x2, y2 = (int(value) for value in cropping.split(','))
    except ValueError:
        return None
    return (x1, y1, x2, y2) if x1 < x2 and y1 < y2 else None


def read_size(path):
    try:
        with default_storage.open(path) as file:
            size = get_image_dimensions(file)
            file_size = file.size
    except OSError:
        return None
    return (*size, file_size) if size[0] and size[1] else None


def slide_images(apps, schema_editor):
    Diapositive = apps.get_model('dezede', 'Diapositive')
    Image = apps.get_model('wagtailimages', 'Image')
    Collection = apps.get_model('wagtailcore', 'Collection')
    slides = Diapositive.objects.all()
    # A fresh database has no root collection yet.
    if not slides:
        return
    root = Collection.objects.get(depth=1)
    images = {}

    for slide in slides:
        path = slide.image.name
        crop = parse_crop(slide.cropping)
        measured = read_size(path)
        if measured is None:
            print(f'Diapositive {slide.pk}: file {path!r} is missing or '
                  f'unreadable, the size comes from its crop.')
            width, height = (crop[2], crop[3]) if crop else (0, 0)
            file_size = 0
        else:
            width, height, file_size = measured

        box = None
        if crop:
            x1, y1 = max(crop[0], 0), max(crop[1], 0)
            x2, y2 = min(crop[2], width), min(crop[3], height)
            if x1 < x2 and y1 < y2:
                box = (x1, y1, x2, y2)

        key = (path, box)
        if key not in images:
            image = Image(
                title=os.path.basename(path), width=width, height=height,
                file_size=file_size, collection=root)
            # Set around the field: assigning it would read the file again,
            # and fail when it is missing.
            image.__dict__['file'] = path
            if box:
                x1, y1, x2, y2 = box
                image.focal_point_x = (x1 + x2) // 2
                image.focal_point_y = (y1 + y2) // 2
                image.focal_point_width = x2 - x1
                image.focal_point_height = y2 - y1
            image.save()
            images[key] = image

        # The width the slide takes today on the large slider.
        # Without a crop, the whole image was shown.
        shown_box = box or (0, 0, width, height)
        shown_width = SLIDER_LG_WIDTH
        if shown_box[2] > shown_box[0] and shown_box[3] > shown_box[1]:
            shown_width = min(
                (shown_box[2] - shown_box[0]) * SLIDER_HEIGHT
                / (shown_box[3] - shown_box[1]),
                SLIDER_LG_WIDTH)
        slide.image_new = images[key]
        slide.image_width = (
            'half' if shown_width / SLIDER_LG_WIDTH <= HALF_THRESHOLD
            else 'full')
        slide.save(update_fields=['image_new', 'image_width'])

    # PostgreSQL refuses the following ALTER TABLE while deferred foreign key
    # checks are pending from the rows written above.
    schema_editor.execute('SET CONSTRAINTS ALL IMMEDIATE')


class Migration(migrations.Migration):

    dependencies = [
        ('wagtailcore', '0097_baselogentry_uuid_action_timestamp_indexes'),
        ('wagtailimages', '0027_image_description'),
        ('dezede', '0016_add_revisions_to_diapositive'),
    ]

    operations = [
        migrations.AddField(
            model_name='diapositive',
            name='image_new',
            field=models.ForeignKey(
                null=True, on_delete=django.db.models.deletion.PROTECT,
                related_name='+', to='wagtailimages.image',
                verbose_name='image'),
        ),
        migrations.AddField(
            model_name='diapositive',
            name='image_width',
            field=models.CharField(
                choices=[('full', 'Toute la diapositive'),
                         ('half', 'Moitié de la diapositive')],
                default='full', max_length=4,
                verbose_name='largeur de l’image'),
        ),
        migrations.RunPython(slide_images, migrations.RunPython.noop),
        migrations.RemoveField(model_name='diapositive', name='image'),
        migrations.RemoveField(model_name='diapositive', name='cropping'),
        migrations.RenameField(
            model_name='diapositive', old_name='image_new', new_name='image'),
        migrations.AlterField(
            model_name='diapositive',
            name='image',
            field=models.ForeignKey(
                help_text='Le cadrage se règle avec la zone d’intérêt, sur '
                          'la page de modification de l’image elle-même.',
                on_delete=django.db.models.deletion.PROTECT,
                related_name='+', to='wagtailimages.image',
                verbose_name='image'),
        ),
    ]
