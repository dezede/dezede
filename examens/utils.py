from collections import defaultdict
from difflib import SequenceMatcher
from itertools import zip_longest
import re

from bs4 import BeautifulSoup, NavigableString
from django.utils.translation import gettext_lazy as _

from common.utils.text import remove_diacritics


ERROR_START_TAG = '<span class="error %s" title="%s">'
ERROR_END_TAG = '</span>'

TAG_MERGER_RE = re.compile(
    r'<span class="error (?P<error_code>[^"]+)" title="(?P<title>[^"]+)">'
    r'(?P<content>[^<]+)'
    r'</span>'
    r'<span class="error (?P=error_code)" title="(?P=title)">')
TAG_MERGER_SUBSTITUTE = (
    r'<span class="error \g<error_code>" title="\g<title>">'
    r'\g<content>')

FORMATTING_ERROR = 'formatting'
EXTRA_ERROR = 'extra'
MISSING_ERROR = 'missing'
MISSING_SIC_ERROR = 'missing sic'
CASE_ERROR = 'case'
DIACRITIC_ERROR = 'diacritic'
CASE_AND_DIACRITIC_ERROR = 'case diacritic'
TEXT_ERROR = 'text'

PENALITIES = {
    FORMATTING_ERROR: 2,
    EXTRA_ERROR: 4,
    MISSING_ERROR: 4,
    MISSING_SIC_ERROR: 6,
    CASE_ERROR: 2,
    DIACRITIC_ERROR: 2,
    CASE_AND_DIACRITIC_ERROR: 4,
    TEXT_ERROR: 3,
}
PENALITIES_MESSAGES = {
    FORMATTING_ERROR: _('Mauvais formatage'),
    EXTRA_ERROR: lambda n: _('Caractère en trop') if n == 1 else _('Caractères en trop'),
    MISSING_ERROR: lambda n: _('Caractère manquant') if n == 1 else _('Caractères manquants'),
    MISSING_SIC_ERROR: _('Sic manquant'),
    CASE_ERROR: _('Mauvaise casse'),
    DIACRITIC_ERROR: _('Mauvais accent'),
    CASE_AND_DIACRITIC_ERROR: _('Mauvaise casse et accent'),
    TEXT_ERROR: _('Caractère erroné'),
}


class HTMLAnnotatedChar(str):
    def __new__(cls, c='', is_tag=False, names=(), classes=()):
        self = super(HTMLAnnotatedChar, cls).__new__(cls, str(c))
        self.is_tag = is_tag
        self.names = names
        self.classes = classes
        return self

    def __repr__(self):
        return b"<HTMLChar %s is_tag=%s names=%s classes=%s>" % (
            super(HTMLAnnotatedChar, self).__repr__(),
            self.is_tag, self.names, self.classes)

    def __str__(self):
        return self


class Appended:
    start = False
    end = False


class HTMLAnnotatedCharList(list):
    def __init__(self, html):
        self.html = html
        self.soup = BeautifulSoup(html, 'html.parser')
        self.parse()
        super(list, self).__init__()

    def parse(self, tag=None, parent_names=(), parent_classes=()):
        if tag is None:
            tag = self.soup
        for el in tag.contents:
            if isinstance(el, NavigableString):
                for c in el:
                    self.append(HTMLAnnotatedChar(
                        c, False, parent_names, parent_classes))
            else:
                tag_inside = '%s %s' % (el.name, ' '.join([
                    '%s="%s"' % (k, ' '.join(v) if isinstance(v, list) else v)
                    for k, v in el.attrs.items()]))
                template = '<%s />' if el.is_empty_element else '<%s>'
                start_tag = template % tag_inside.strip()
                for c in start_tag:
                    self.append(HTMLAnnotatedChar(
                        c, True, parent_names, parent_classes))
                names = parent_names + (el.name,)
                classes = parent_classes + tuple(el.get('class', ()))
                self.parse(el, names, classes)
                end_tag = '</%s>' % el.name
                for c in end_tag:
                    self.append(HTMLAnnotatedChar(
                        c, True, parent_names, parent_classes))

    def __str__(self):
        return ''.join(map(str, self))

    def __eq__(self, other):
        assert (isinstance(self, HTMLAnnotatedCharList)
                and isinstance(other, HTMLAnnotatedCharList))
        if len(self) != len(other):
            return False
        return all(c1 == c2 and c1.is_tag == c2.is_tag
                   and c1.names == c2.names and c1.classes == c2.classes
                   for c1, c2 in zip(self, other))

    def __getitem__(self, key):
        l = super(HTMLAnnotatedCharList, self).__getitem__(key)
        new = HTMLAnnotatedCharList(self.html)
        del new[:]
        new.extend(l)
        return new

    def __getslice__(self, i, j):
        return self.__getitem__(slice(i, j))

    def get_text_only(self):
        return ''.join([c for c in self if not c.is_tag])

    def get_chars(self, start, end):
        l = []
        i = 0
        for c in self:
            if c.is_tag:
                continue
            if start <= i < end:
                l.append(c)
            i += 1
        return l

    def annotate(self, start, end, start_tag, end_tag):
        appended = Appended()
        start_pos = None

        def make_tag(tag, text_char):
            return [HTMLAnnotatedChar(
                tag_c, is_tag=True,
                names=text_char.names, classes=text_char.classes)
                for tag_c in tag]

        def end_insertion_index():
            # Our end tag must not cross other tags. A closing tag with no
            # opening tag after our start tag closes an element opened before
            # us, so our end tag goes before it. An element opened after us
            # and still open has to be left out too, unless that would drop
            # text out of the annotation.
            # Plain list access: __getitem__ is overridden to wrap results.
            chars = tuple(self)
            open_starts = []
            i = start_pos + len(start_tag)
            while i < len(chars):
                if not chars[i].is_tag:
                    i += 1
                    continue
                j = i
                while chars[j] != '>':
                    j += 1
                tag = ''.join(chars[i:j + 1])
                if tag.startswith('</'):
                    if not open_starts:
                        return i
                    open_starts.pop()
                elif not tag.endswith('/>'):
                    open_starts.append(i)
                i = j + 1
            if open_starts and all(c.is_tag for c in chars[open_starts[0]:]):
                return open_starts[0]
            return len(chars)

        def append_start(text_c=HTMLAnnotatedChar()):
            nonlocal start_pos
            if not appended.start:
                start_pos = len(self)
                self.extend(make_tag(start_tag, text_c))
                appended.start = True

        def append_end(text_c=HTMLAnnotatedChar()):
            if not appended.end:
                if not appended.start:
                    append_start(text_c)
                i = end_insertion_index()
                self[i:i] = make_tag(end_tag, text_c)
                appended.end = True

        text_index = 0
        old_chars = tuple(self)
        del self[:]

        for c in old_chars:
            if c.is_tag:
                self.append(c)
                continue

            if text_index == end:
                append_end(c)
            if text_index == start:
                append_start(c)

            self.append(c)
            text_index += 1

        if not appended.start:
            append_start()
        if not appended.end:
            append_end()


class AnnotatedDiff:
    WHITESPACES = '   '
    IGNORED_FORMATTING_CHARACTERS = WHITESPACES + '.,:;…?!¿¡«»"\'()[]{}/\\'

    def __init__(self, a, b):
        self.a = a
        self.b = b
        self.annotated_a = HTMLAnnotatedCharList(a)
        self.annotated_b = HTMLAnnotatedCharList(b)
        self.a_text = self.annotated_a.get_text_only()
        self.b_text = self.annotated_b.get_text_only()
        self.errors = defaultdict(int)
        self.parsed = False

    def get_html(self):
        self.parse()
        html = str(self.annotated_a)

        # Cleans HTML by merging same error tags
        n = 1
        while n != 0:
            html, n = TAG_MERGER_RE.subn(TAG_MERGER_SUBSTITUTE, html)

        return html

    def parse(self):
        if self.parsed:
            return
        sm = SequenceMatcher(a=self.a_text, b=self.b_text)
        for tag, ia1, ia2, ib1, ib2 in sm.get_opcodes():
            sub_a = self.a_text[ia1:ia2]
            sub_b = self.b_text[ib1:ib2]
            self.compare(ia1, ib1, sub_a, sub_b)
        self.parsed = True

    def add_error(self, i, error_code, s, n_chars=1):
        error_message = PENALITIES_MESSAGES[error_code]
        if callable(error_message):
            error_message = error_message(n_chars)
        start_tag = ERROR_START_TAG % (error_code, error_message)
        if s:
            # One span per character: adjacent spans are merged afterwards.
            for inc in range(len(s)):
                self.annotated_a.annotate(
                    i+inc, i+inc+1, start_tag, ERROR_END_TAG)
        else:
            self.annotated_a.annotate(i, i, start_tag, ERROR_END_TAG)
        self.errors[error_code] += n_chars

    def compare(self, ia, ib, sub_a, sub_b):
        # Equal
        if sub_a == sub_b:
            for inc, (ca, cb) in enumerate(zip(
                    self.annotated_a.get_chars(ia, ia+len(sub_a)),
                    self.annotated_b.get_chars(ib, ib+len(sub_b)))):
                names_differences = set(
                    ca.names).symmetric_difference(cb.names)
                names_differences.discard('span')
                classes_differences = set(
                    ca.classes).symmetric_difference(cb.classes)
                if names_differences or classes_differences:
                    if ca in self.IGNORED_FORMATTING_CHARACTERS:
                        continue
                    # Ignore small caps errors on upper case letters.
                    if ca == ca.upper() and not names_differences \
                            and classes_differences == {'sc'}:
                        continue
                    self.add_error(ia+inc, FORMATTING_ERROR, ca)
            return
        # Insert
        if not sub_b:
            self.add_error(ia, EXTRA_ERROR, sub_a, len(sub_a))
            return
        # Delete
        if not sub_a:
            if str(sub_b).strip() == '[sic]':
                self.add_error(ia, MISSING_SIC_ERROR, '')
                return
            self.add_error(ia, MISSING_ERROR, '', len(sub_b))
            return
        # Replace
        if len(sub_a) == len(sub_b) == 1:
            if sub_a in self.WHITESPACES and sub_b in self.WHITESPACES:
                pass
            elif sub_a.lower() == sub_b.lower():
                self.add_error(ia, CASE_ERROR, sub_a)
            elif remove_diacritics(sub_a) == remove_diacritics(sub_b):
                self.add_error(ia, DIACRITIC_ERROR, sub_a)
            elif remove_diacritics(sub_a).lower() == remove_diacritics(sub_b).lower():
                self.add_error(ia, CASE_AND_DIACRITIC_ERROR, sub_a)
            else:
                self.add_error(ia, TEXT_ERROR, sub_a)
        else:
            for inc, (ca, cb) in enumerate(
                    zip_longest(sub_a, sub_b, fillvalue=HTMLAnnotatedChar())):
                # Don’t compare non-existent chars from a.
                if ca == '':
                    break
                self.compare(ia+inc, ib+inc, ca, cb)

    def get_score(self):
        self.parse()
        score = len(self.a_text) - sum([PENALITIES[e] * n
                                        for e, n in self.errors.items()])
        score = float(max(score, 0))
        max_score = len(self.b_text)
        return score / max_score
