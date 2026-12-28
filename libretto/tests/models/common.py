from django.db.models import CharField, Model
from django.test import SimpleTestCase
from django.test.utils import isolate_apps
from wagtail.fields import RichTextField

from ...models import *
from ...signals import handle_whitespaces
from .utils import new, CommonTestCase


class EtatTestCase(CommonTestCase):
    model = Etat

    def setUp(self):
        self.brouillon = new(Etat, nom='brouillon', public=False)
        self.nouveau = new(Etat, nom='nouveau', nom_pluriel='nouveaux')

    def testComputedNames(self):
        self.assertEqual(str(self.brouillon), 'brouillon')
        self.assertEqual(self.brouillon.pluriel(),   'brouillons')
        self.assertEqual(str(self.nouveau), 'nouveau')
        self.assertEqual(self.nouveau.pluriel(),   'nouveaux')


class HandleWhitespacesTestCase(SimpleTestCase):
    @isolate_apps('libretto')
    def testOnlyRichTextFieldsAreNotSanitized(self):
        class Texte(Model):
            simple = CharField(max_length=500)
            riche = RichTextField()

        html = (
            '<p class="indent-1"><u>a</u> <s>b</s> '
            '<a linktype="page" id="1">c</a></p><hr/>'
            '<embed embedtype="image" id="2"/>')
        texte = Texte(simple=f' {html} ', riche=f' \n{html}\n ')

        handle_whitespaces(sender=Texte, instance=texte)

        # bleach adds a newline where it strips a block tag such as `hr`.
        self.assertEqual(texte.simple, '<p>a b <a>c</a></p>\n')
        self.assertEqual(texte.riche, html)
