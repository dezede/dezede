"""
Shows and guards the revisions imported from the old django-reversion history.

The History screen words their comments and marks the doubtful ones, and
nothing may restore a doubtful revision. This stays needed for as long as
imported revisions exist, so it does not belong to the one-off import command.
"""
import json
import re

from wagtail.models import ModelLogEntry

DOUBTFUL_MESSAGE = (
    'Cette version vient de l’ancien historique et elle est incomplète ou '
    'douteuse (%s). On peut la consulter et la comparer, mais pas la '
    'restaurer.'
)

REASON_LABELS = {
    'lost': 'données perdues',
    'deleted_unknown': 'lignes supprimées à une date inconnue',
    'unknown_row': 'lignes liées introuvables',
    'child_unreadable': 'lignes liées illisibles',
    'lost:target': 'objet lié perdu ou non pris en charge',
    'lost:image': 'image introuvable',
}


def reason_label(reason):
    # The full reason first: ``lost`` has a general label and special ones.
    return REASON_LABELS.get(
        reason, REASON_LABELS.get(reason.split(':')[0], reason))


def doubtful_entry(revision_id):
    """The log entry that marks an imported revision as doubtful, if any."""
    return ModelLogEntry.objects.filter(
        revision_id=revision_id, data__doubtful=True).first()


def doubtful_message(entry):
    reasons = {reason_label(r) for r in entry.data.get('doubtful_reasons', [])}
    return DOUBTFUL_MESSAGE % ', '.join(sorted(reasons))


ACTION_EDIT = 'libretto.reversion.edit'
ACTION_CREATE = 'libretto.reversion.create'
ACTION_TODAY = 'libretto.reversion.today'


INITIAL_COMMENTS = {'initial version', 'version initiale'}


def is_initial(comment):
    """reversion's comment for the first version it made of an object."""
    return (comment or '').strip().rstrip('.').lower() in INITIAL_COMMENTS


def readable_comment(comment, limit=160):
    """
    Django wrote change messages as JSON, such as ``[{"added": {}}]``. They
    become a short French text. Object names in the old texts say nothing.
    """
    comment = (comment or '').strip()
    if is_initial(comment):
        return 'Version initiale'
    if comment.startswith('['):
        try:
            changes = json.loads(comment)
        except ValueError:
            changes = None
        if isinstance(changes, list):
            comment = '. '.join(_change_text(c) for c in changes)
            comment = comment or 'Aucun champ modifié'
    comment = re.sub(r' « \w+ object(?: \(\d+\))? »', '', comment)
    # Django's text for a change with no field name: « de  pour l’objet X ».
    comment = re.sub(r'\bde\s+pour l’objet\s+', 'de ', comment)
    comment = elide(comment).rstrip('.')
    if len(comment) > limit:
        comment = comment[:limit].rstrip() + '…'
    return comment


_ELIDES = re.compile(r'\b([Dd])e (?=[aeiouyhàâäéèêëîïôöùûüœæ])', re.IGNORECASE)


def elide(text):
    """« de élément » becomes « d’élément », outside the quoted names."""
    parts = re.split(r'(«[^»]*»)', text)
    for i in range(0, len(parts), 2):
        parts[i] = _ELIDES.sub(r'\1’', parts[i])
    return ''.join(parts)


def _change_text(change):
    texts = []
    for kind, label in (
            ('added', 'Ajout'), ('changed', 'Modification'),
            ('deleted', 'Suppression')):
        detail = change.get(kind) if isinstance(change, dict) else None
        if detail is None:
            continue
        name = detail.get('name', '')
        fields = ', '.join(f.replace('_', ' ') for f in detail.get('fields', []))
        text = label + (' de %s' % name if name else '')
        texts.append(text + (' (%s)' % fields if fields else ''))
    return ' ; '.join(texts)
