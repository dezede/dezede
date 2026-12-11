from django.contrib.admin import register, HORIZONTAL
from django.utils.translation import gettext_lazy as _
from reversion.admin import VersionAdmin
from libretto.admin import PublishedAdmin
from .models import Diapositive


@register(Diapositive)
class DiapositiveAdmin(VersionAdmin, PublishedAdmin):
    list_display = ('content_object', 'title', 'subtitle', 'thumbnail',
                    'position')
    raw_id_fields = ('image',)
    list_editable = ('title', 'subtitle', 'position',)
    related_lookup_fields = {
        'generic': (('content_type', 'related_object_id'),),
    }
    radio_fields = {
        'text_align': HORIZONTAL,
        'image_width': HORIZONTAL,
        'image_align': HORIZONTAL,
        'opacity': HORIZONTAL,
    }
    fieldsets = (
        (_('Objet lié'), {
            'fields': (('content_type', 'related_object_id'),),
            'description': _('La diapositive renverra à l’objet '
                             'que vous devez choisir de lier ici.'),
        }),
        (_('Texte'), {
            'fields': ('title', 'subtitle', 'text_align', 'text_background'),
        }),
        (_('Arrière-plan'), {
            'fields': ('image', 'image_width', 'image_align', 'opacity'),
        }),
        (None, {
            'fields': ('position',),
        }),
    )
