from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.formats import number_format
from django.utils.text import capfirst
from django.utils.translation import ngettext
from wagtail.admin.panels import Panel


def selection_count_label(count):
    return ngettext('%(n)s élément sélectionné.', '%(n)s éléments sélectionnés.',
                    count) % {'n': number_format(count, force_grouping=True)}


PREVIEW_SIZE = 5


def selection_preview(dossier, field_name):
    """The first names of a selection, in the target model's ordering, and
    whether more follow.

    Fetches one row more than shown, so that « … » needs no count query.
    """
    objects = list(getattr(dossier, field_name).all()[:PREVIEW_SIZE + 1])
    names = [str(obj) for obj in objects[:PREVIEW_SIZE]]
    return names, len(objects) > PREVIEW_SIZE


def render_selection_totals(dossier):
    """The whole « Total » panel: the container, the lines and the help. The
    edit page and the toggle response both use it, so the numbers and wording
    are never written twice."""
    return render_to_string('wagtailadmin/dossiers/panels/selection_totals.html', {
        'rows': [{**row, 'label': capfirst(row['label']),
                  'count': number_format(row['count'], force_grouping=True)}
                 for row in dossier.selection_totals()],
    })


class SelectionTotalsPanel(Panel):
    """How many objects the dossier presents per kind. The script swaps the
    whole output after each tick.

    Shows no lines for an unsaved dossier. Without an active kind,
    ``kind_rules`` on the panel keeps it hidden."""

    class BoundPanel(Panel.BoundPanel):
        # The shared template is the whole output, so no panel template wraps it.
        def render_html(self, parent_context=None):
            if self.instance is None:
                return ''
            return render_selection_totals(self.instance)


class LargeSelectionPanel(Panel):
    """A selection (dynamic filter or manual selection) that can hold
    thousands of related objects: a count, a preview and a button opening the
    chooser modal.

    An inline chooser per row exhausts the server's memory and exceeds
    ``DATA_UPLOAD_MAX_NUMBER_FIELDS`` on save. Keeping the selection out of
    the dossier form also means saving the dossier never touches it.
    """

    def __init__(self, field_name, **kwargs):
        super().__init__(**kwargs)
        self.field_name = field_name

    def clone_kwargs(self):
        return {**super().clone_kwargs(), 'field_name': self.field_name}

    class BoundPanel(Panel.BoundPanel):
        template_name = 'wagtailadmin/dossiers/panels/large_selection.html'

        class Media:
            js = ['wagtailadmin/js/modal-workflow.js',
                  'wagtailadmin/js/chooser-modal.js',
                  'js/dossier_selection_chooser.js']
            css = {'all': ['css/dossier_selection_chooser.css']}

        def get_context_data(self, parent_context=None):
            context = super().get_context_data(parent_context)
            instance = self.instance
            context['field_name'] = self.panel.field_name
            if instance is not None and instance.pk:
                context['count_label'] = selection_count_label(
                    getattr(instance, self.panel.field_name).count())
                context['preview'], context['more'] = selection_preview(
                    instance, self.panel.field_name)
                context['dossier_pk'] = instance.pk
                context['chooser_url'] = reverse(
                    f'dossier_selection_{self.panel.field_name}:choose')
            return context
