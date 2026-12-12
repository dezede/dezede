from django.test import TestCase

from .utils import HTMLAnnotatedCharList, AnnotatedDiff


class HTMLAnnotatedCharListTestCase(TestCase):
    def setUp(self):
        self.html_annotated_char_list = HTMLAnnotatedCharList('<p>blabla</p>')

    def test_annotate(self):
        self.html_annotated_char_list.annotate(0, 1,
                                               '<span class="sc">', '</span>')
        self.assertEqual(str(self.html_annotated_char_list),
                         '<p><span class="sc">b</span>labla</p>')
        self.html_annotated_char_list.annotate(0, 1,
                                               '<b>', '</b>')
        self.assertEqual(str(self.html_annotated_char_list),
                         '<p><span class="sc"><b>b</b></span>labla</p>')
        self.html_annotated_char_list.annotate(5, 5,
                                               '<i>', '</i>')
        self.assertEqual(str(self.html_annotated_char_list),
                         '<p><span class="sc"><b>b</b></span>labl<i></i>a</p>')
        self.html_annotated_char_list.annotate(5, 6,
                                               '<i>', '</i>')
        self.assertEqual(
            str(self.html_annotated_char_list),
            '<p><span class="sc"><b>b</b></span>labl<i></i><i>a</i></p>')


    def test_annotate_next_to_other_elements(self):
        for html, start, end, expected in (
            ('<p>ab<i>c</i>d</p>', 2, 3, '<p>ab<i><x>c</x></i>d</p>'),
            ('<p>c<i>d</i></p>', 0, 1, '<p><x>c</x><i>d</i></p>'),
            ('<p>a<i>b</i>c</p>', 0, 3, '<p><x>a<i>b</i>c</x></p>'),
        ):
            with self.subTest(html=html):
                annotated = HTMLAnnotatedCharList(html)
                annotated.annotate(start, end, '<x>', '</x>')
                self.assertEqual(str(annotated), expected)


class AnnotatedDiffTestCase(TestCase):
    def assertScore(self, a, b, score):
        self.assertEqual(round(AnnotatedDiff(a, b).get_score() * 20), score)

    def test_perfect_score(self):
        self.assertScore(
            'abcdefghijklmnopqrstuvwxyz',
            'abcdefghijklmnopqrstuvwxyz',
            20)

    def test_score_missing_char(self):
        self.assertScore(
            'bcdefghijklmnopqrstuvwxyz',
            'abcdefghijklmnopqrstuvwxyz',
            16)
        self.assertScore(
            'abcdefghijklmnopqrstuvwxy',
            'abcdefghijklmnopqrstuvwxyz',
            16)
        self.assertScore(
            'abcdefghijklnopqrstuvwxyz',
            'abcdefghijklmnopqrstuvwxyz',
            16)

    def test_score_missing_diacritic(self):
        self.assertScore(
            'abcdefghijklmnopqrstuvwxyz',
            'âbcdefghijklmnopqrstuvwxyz',
            18)
        self.assertScore(
            'abcdefghijklmnopqrstuvwxyz',
            'abcdéfghijklmnopqrstuvwxyz',
            18)
        self.assertScore(
            'abcdefghijklmnopqrstuvwxyz',
            'abcdefghïjklmnopqrstuvwxyz',
            18)

        # Missing several diacritics
        self.assertScore(
            'abcdefghijklmnopqrstuvwxyz',
            'âbcdéfghïjklmnopqrstuvwxyz',
            15)

    def test_score_extra_diacritic(self):
        self.assertScore(
            'âbcdefghijklmnopqrstuvwxyz',
            'abcdefghijklmnopqrstuvwxyz',
            18)
        self.assertScore(
            'abcdéfghijklmnopqrstuvwxyz',
            'abcdefghijklmnopqrstuvwxyz',
            18)
        self.assertScore(
            'abcdefghïjklmnopqrstuvwxyz',
            'abcdefghijklmnopqrstuvwxyz',
            18)

        # Multiple extra diacritics
        self.assertScore(
            'âbcdéfghïjklmnopqrstuvwxyz',
            'abcdefghijklmnopqrstuvwxyz',
            15)
