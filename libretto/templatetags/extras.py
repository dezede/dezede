from html import unescape
import re
from bleach import clean
from bs4 import BeautifulSoup, Comment
from django.core.exceptions import EmptyResultSet
from django.contrib.gis.geos import GEOSGeometry
from django.db import connection
from django.template import Library
from django.utils.safestring import mark_safe
from common.utils.sql import get_raw_query
from common.utils.text import remove_diacritics
from ..models import Lieu
from common.utils.html import date_html as date_html_util
from common.utils.abbreviate import abbreviate as abbreviate_func


register = Library()


@register.filter
def stripchars(text):
    return unescape(text)


def fix_strange_characters(text):
    return (text
            .replace('...\x1f', '…').replace('\x1c', '').replace('\x1b', '')
            .replace('\u2500', '—'))


compact_paragraph_re = re.compile(r'(?<![\n\s ])\n+[\s\n ]*\n+(?![\n\s ])')


@register.filter
def compact_paragraph(text):
    return mark_safe(compact_paragraph_re.sub('\u00A0/ ', text.strip('\n')))


escaped_chars_re = re.compile(r'([#$%&_{}])')


def escape_latex(text):
    text = (text.replace('\\', '\\char`\\\\')
            .replace('^', '\\^{}'))
    return escaped_chars_re.sub(r'\\\1', text)


# En français, babel active « : » pour y insérer automatiquement une espace
# avant (typographie française). Ce comportement n'est pas souhaité pour les
# heures au format numérique (« 11:15 ») : on désactive donc l'activation en
# passant par \string, qui rend le caractère sans déclencher babel.
time_colon_re = re.compile(r'(?<=\d):(?=\d{2}\b)')


def protect_time_colons(text):
    return time_colon_re.sub(r'\\string:', text)


html_latex_bindings = (
    (dict(name='h1'), r'\part*{', r'}'),
    (dict(name='h2'), r'\chapter*{', r'}'),
    (dict(name='h3'), r'\section*{', r'}'),
    (dict(name='p'), '\n\n', '\n\n'),
    (dict(name='cite'), r'\textit{', r'}'),
    (dict(name='em'), r'\textit{', r'}'),
    (dict(name='i'), r'\textit{', r'}'),
    (dict(name='strong'), r'\textbf{', r'}'),
    (dict(name='b'), r'\textbf{', r'}'),
    (dict(name='small'), r'\small{', r'}'),
    (dict(name='sup'), r'\textsuperscript{', r'}'),
    (dict(name='ul'), r'\begin{itemize}', r'\end{itemize}'),
    (dict(name='ol'), r'\begin{enumerate}', r'\end{enumerate}'),
    (dict(name='li'), r'\item{', r'}'),
    (dict(class_='sc'), r'\textsc{', r'}'),
    (dict(style=re.compile(r'.*font-variant:\s*'
                           r'small-caps;.*')), r'\textsc{', r'}'),
)


@register.filter
def html_to_latex(html):
    r"""
    Permet de convertir du HTML en syntaxe LaTeX.

    Attention, ce convertisseur est parfaitement incomplet et ne devrait pas
    être utilisé en dehors d'un contexte très précis.

    >>> print(html_to_latex('<h1>Bonjour à tous</h1>'))
    \part*{Bonjour à tous}
    >>> print(html_to_latex('<span style="font-series: bold; '
    ... 'font-variant: small-caps;">Écriture romaine</span>'))
    \textsc{Écriture romaine}
    >>> print(html_to_latex('Vive les <!-- cons -->poilus !'))
    Vive les poilus !
    """
    html = protect_time_colons(escape_latex(stripchars(fix_strange_characters(html))))
    soup = BeautifulSoup(html, 'html.parser')
    for html_selectors, latex_open_tag, latex_close_tag in html_latex_bindings:
        for tag in soup.find_all(**html_selectors):
            tag.insert(0, latex_open_tag)
            tag.append(latex_close_tag)
    for comment in soup.find_all(text=lambda text: isinstance(text, Comment)):
        comment.extract()
    return mark_safe(soup.get_text())


@register.simple_tag(takes_context=True)
def get_prev_event_counter(context, source, event_counter):
    if 'source_dict' not in context:
        context['source_dict'] = {}
    source_dict = context['source_dict']
    if source.pk not in source_dict:
        source_dict[source.pk] = event_counter
    return source_dict[source.pk]


@register.filter
def date_html(date, short=False):
    return date_html_util(date, short=short)


@register.filter
def abbreviate(string, min_len=1, tags=True, enabled=True):
    return abbreviate_func(string, min_len=min_len, tags=tags, enabled=enabled)


def get_data(evenements_qs, min_places, bbox, lieu_field='debut_lieu'):
    # Despite the historical naming, this aggregates any queryset carrying a
    # place FK named ``lieu_field``: events by opening place (the default) or
    # works by world-premiere place (``creation_lieu``).
    evenements_qs = evenements_qs.order_by()

    cursor = connection.cursor()

    valid_ancestors = Lieu.objects.filter(geometry__isnull=False).order_by()
    if bbox is not None:
        valid_ancestors = valid_ancestors.filter(geometry__contained=bbox)

    valid_ancestors_query, valid_ancestors_params = get_raw_query(
        valid_ancestors.values('id', 'path'))

    lieux_query, params = get_raw_query(
        evenements_qs.values(f'{lieu_field}__path'))

    cursor.execute(f"""
    SELECT level
    FROM generate_series(1, (SELECT max(tree_level(path)) FROM libretto_lieu)) AS _(level)
    LEFT JOIN ({lieux_query}) AS lieu ON true
    INNER JOIN ({valid_ancestors_query}) AS ancetre
        ON substr(lieu.path, 1, octet_length(ancetre.path)) = ancetre.path
    WHERE tree_level(ancetre.path) = level
    GROUP BY level
    HAVING COUNT(DISTINCT ancetre.id) >= %s
    ORDER BY level ASC
    LIMIT 1;
    """, params + valid_ancestors_params + (min_places,))

    output = cursor.fetchone()
    level = None if output is None else output[0]

    if level is None:
        cursor.execute(f"""
        SELECT tree_level(ancetre.path), COUNT(DISTINCT ancetre.id)
        FROM ({lieux_query}) AS lieu
        INNER JOIN ({valid_ancestors_query}) AS ancetre
            ON substr(lieu.path, 1, octet_length(ancetre.path)) = ancetre.path
        GROUP BY tree_level(ancetre.path)
        ORDER BY tree_level(ancetre.path) ASC
        """, params + valid_ancestors_params)
        counts_to_levels = {count: level for level, count in cursor.fetchall()}
        try:
            level = counts_to_levels[max(counts_to_levels)]
        except ValueError:  # `max` got an empty dict.
            return ()

    lieux_query, params = get_raw_query(
        evenements_qs.values('pk', f'{lieu_field}_id'))

    ancestors = valid_ancestors.filter(path__level=level)
    ancestors_query, ancestors_params = get_raw_query(
        ancestors.values('id', 'nom', 'geometry', 'path')
    )

    cursor.execute(f"""
    SELECT ancetre.id, ancetre.nom, ancetre.geometry, COUNT(evenement.id) AS n
    FROM ({lieux_query}) AS evenement
    INNER JOIN libretto_lieu AS lieu ON lieu.id = evenement.{lieu_field}_id
    INNER JOIN ({ancestors_query}) AS ancetre
        ON ancetre.path = substr(lieu.path, 1, octet_length(ancetre.path))
    GROUP BY ancetre.id, ancetre.nom, ancetre.geometry
    ORDER BY n DESC;
    """, params + ancestors_params)
    return cursor.fetchall()


@register.simple_tag
def get_map_data(evenement_qs, min_places, bbox, lieu_field='debut_lieu'):
    try:
        return [(pk, nom, GEOSGeometry(geometry), n)
                for pk, nom, geometry, n in get_data(evenement_qs, min_places,
                                                     bbox, lieu_field)]
    except EmptyResultSet:
        return ()


@register.simple_tag(takes_context=True)
def map_request(context, lieu_pk=None, show_map=True):
    request = context['request']
    query_dict = request.GET.copy()
    if 'bbox' in query_dict:
        del query_dict['bbox']
    if 'min_places' in query_dict:
        del query_dict['min_places']
    if lieu_pk is not None:
        query_dict['lieu'] = '|%s|' % lieu_pk
    if show_map:
        query_dict['show_map'] = True
    else:
        del query_dict['show_map']
    return mark_safe('?' + query_dict.urlencode())


@register.simple_tag(takes_context=True)
def export_request(context, export_format):
    request = context['request']
    query_dict = request.GET.copy()
    query_dict['format'] = export_format
    return context['export_url'] + '?' + query_dict.urlencode()


@register.simple_tag(takes_context=True)
def change_results_order(context, order_by='default'):
    query_dict = context['request'].GET.copy()
    if order_by == 'default' and 'order_by' in query_dict:
        del query_dict['order_by']
    elif order_by == 'reversed':
        query_dict['order_by'] = order_by
    return '?' + query_dict.urlencode()


def _keep_end(text: str, size: int) -> str:
    tail = text[-size:]
    parts = tail.split(maxsplit=1)
    return parts[1] if len(parts) == 2 else tail


def _keep_start(text: str, size: int) -> str:
    head = text[:size]
    parts = head.rsplit(maxsplit=1)
    if len(parts) == 2:
        return parts[0]
    return head.rstrip() or head


@register.filter
def highlight(content: str, query: str, fragment_size: int = 250):
    """
    `query` must hold at least one word. With none, the pattern matches
    nothing between punctuation and spaces, and empty marks are added.
    The search page never calls this for a blank query.
    """
    highlighted = []
    words = set(query.split())
    # This handles removing diacritics from the query,
    # but not highlighting words with diacritics that are missing in the query.
    words.update({remove_diacritics(word) for word in query.split()})
    words_re = '|'.join(re.escape(word) for word in words)
    groups = re.split(
        fr'(?<=\W)({words_re})(?=\W)',
        # We add extra characters before and after, so our regexp also matches start of string and end of string.
        f' {clean(content, tags={}, strip=True)} ',
        flags=re.IGNORECASE,
    )

    # Remove extra character at the start and end of the text.
    groups[0] = groups[0][1:]
    groups[-1] = groups[-1][:-1]

    for i, group in enumerate(groups):
        if i % 2 == 0:
            if i == 0:
                if len(group) > fragment_size:
                    group = '[…] ' + _keep_end(group, fragment_size - 4)
            elif i == len(groups) - 1:
                if len(group) > fragment_size:
                    group = _keep_start(group, fragment_size - 4) + ' […]'
            elif len(group) > fragment_size * 2:
                group = (
                    _keep_start(group, fragment_size - 3) + ' […] '
                    + _keep_end(group, fragment_size - 3))
            highlighted.append(group)
        else:
            highlighted.append(f'<mark>{group}</mark>')
    return ''.join(highlighted)
