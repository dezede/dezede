from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.formats import number_format
from django.utils.text import capfirst
from django.utils.translation import gettext, ngettext
from wagtail.admin.panels import Panel


def count_wording(count):
    # The one place of this wording, so that the server-rendered count and the
    # script's use the same translated strings.
    return ngettext('%(n)s élément sélectionné.', '%(n)s éléments sélectionnés.',
                    count)


def selection_count_label(count):
    return count_wording(count) % {
        'n': number_format(count, force_grouping=True)}


def pending_labels():
    """The count and pending-changes wordings, for the script to fill in as
    ticks happen. ``{n}`` and ``{parts}`` are placeholders; each wording is
    given for 0, 1 and 2 so the plural rule stays gettext's. Every string is a
    literal ``ngettext`` argument so that ``makemessages`` extracts it."""
    def plural_forms(translate, counts=(0, 1, 2)):
        return {n: translate(n).replace('%(n)s', '{n}').replace(
            '%(parts)s', '{parts}') for n in counts}
    return {
        'count': plural_forms(count_wording),
        'added': plural_forms(lambda n: ngettext(
            '%(n)s ajout', '%(n)s ajouts', n)),
        'removed': plural_forms(lambda n: ngettext(
            '%(n)s retrait', '%(n)s retraits', n)),
        'unsaved': plural_forms(lambda n: ngettext(
            '%(parts)s non enregistré.', '%(parts)s non enregistrés.', n),
            counts=(1, 2)),
        'limit': gettext(
            'Trop de changements non enregistrés dans cette sélection. '
            'Enregistrez le dossier avant de continuer.'),
    }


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
    edit page renders it from this one place."""
    return render_to_string('wagtailadmin/dossiers/panels/selection_totals.html', {
        # Once per page, here, rather than in each selection panel: the
        # script reads it for every selection.
        'labels': pending_labels(),
        'rows': [{**row, 'label': capfirst(row['label']),
                  'count': number_format(row['count'], force_grouping=True)}
                 for row in dossier.selection_totals()],
    })


class SelectionTotalsPanel(Panel):
    """How many objects the dossier presents per kind, as saved: the numbers
    do not follow the pending ticks.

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
    ``DATA_UPLOAD_MAX_NUMBER_FIELDS`` on save, so the selection is not a form
    field and the panel renders no input of its own. Wagtail already renders
    every hidden field of the form, and a second copy would shadow the first.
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
                  'js/dossier_selection.js']
            css = {'all': ['css/dossier_selection.css']}

        def get_context_data(self, parent_context=None):
            context = super().get_context_data(parent_context)
            instance = self.instance
            context['field_name'] = self.panel.field_name
            if instance is not None and instance.pk:
                saved_count = getattr(instance, self.panel.field_name).count()
                context['saved_count'] = saved_count
                context['count_label'] = selection_count_label(saved_count)
                context['preview'], context['more'] = selection_preview(
                    instance, self.panel.field_name)
                context['dossier_pk'] = instance.pk
                context['chooser_url'] = reverse(
                    f'dossier_selection_{self.panel.field_name}:choose')
            return context
