import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from unittest import expectedFailure, skipUnless
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, override_settings

from common.utils.file import AvProbeInfo, FileAnalyzer
from libretto.models import Audio

HAS_FFMPEG = bool(shutil.which('ffprobe') and shutil.which('ffmpeg'))


def fake_probe(format_name, codecs, duration='12.7', size=(640, 480)):
    streams = []
    for codec in codecs:
        stream = {'codec_name': codec}
        if codec in ('h264', 'vp8', 'vp9', 'theora', 'png', 'mjpeg'):
            stream.update(
                codec_type='video', width=size[0], height=size[1],
            )
        else:
            stream['codec_type'] = 'audio'
        streams.append(stream)
    return json.dumps({
        'format': {'format_name': format_name, 'duration': duration},
        'streams': streams,
    }).encode()


class FileAnalyzerTestCase(SimpleTestCase):
    def setUp(self):
        # Le conteneur est en lecture seule sauf /tmp : jamais le vrai média.
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.media = Path(self.tmp.name)
        override = override_settings(MEDIA_ROOT=self.tmp.name)
        override.enable()
        self.addCleanup(override.disable)

    def analyseur(self, nom, contenu, champ='fichier'):
        (self.media / nom).write_bytes(contenu)
        # Source non enregistrée ; etat_id évite la requête du défaut d’état.
        return FileAnalyzer(Audio(etat_id=1, **{champ: nom}), champ)

    def png(self, nom='a.png', size=(3, 2)):
        from PIL import Image
        chemin = self.media / nom
        Image.new('RGB', size, 'red').save(chemin, 'PNG')
        return self.analyseur(nom, chemin.read_bytes())

    def sonde(self, sortie, nom='x.bin'):
        analyseur = self.analyseur(nom, b'not media')
        patcher = patch(
            'common.utils.file.check_output', return_value=sortie,
        )
        self.mock_sonde = patcher.start()
        self.addCleanup(patcher.stop)
        return analyseur


class AvProbeInfoTestCase(SimpleTestCase):
    def test_valeurs_par_defaut(self):
        info = AvProbeInfo(FileAnalyzer.OTHER)
        self.assertEqual(info.type, FileAnalyzer.OTHER)
        self.assertIsNone(info.format)
        self.assertIsNone(info.width)
        self.assertIsNone(info.height)
        self.assertIsNone(info.duration)


class AvProbeInfoMockeTestCase(FileAnalyzerTestCase):
    def test_audio_mp3(self):
        info = self.sonde(fake_probe('mp3', ['mp3'])).avprobe_info
        self.assertEqual(info.type, FileAnalyzer.AUDIO)
        self.assertEqual(info.format, 'mp3')
        self.assertEqual(info.duration, 12)
        self.assertIsNone(info.width)

    def test_video_webm_lie_matroska(self):
        analyseur = self.sonde(
            fake_probe('matroska,webm', ['vp8', 'vorbis'], size=(320, 240)))
        info = analyseur.avprobe_info
        self.assertEqual(info.type, FileAnalyzer.VIDEO)
        self.assertEqual(info.format, 'webm')
        self.assertEqual((info.width, info.height), (320, 240))
        self.assertEqual(info.duration, 12)

    def test_audio_mp4_lie_mov(self):
        info = self.sonde(
            fake_probe('mov,mp4,m4a,3gp,3g2,mj2', ['aac'])).avprobe_info
        self.assertEqual(info.type, FileAnalyzer.AUDIO)
        self.assertEqual(info.format, 'mp4')

    def test_video_mp4(self):
        info = self.sonde(
            fake_probe('mov,mp4,m4a,3gp,3g2,mj2', ['h264', 'aac'])
        ).avprobe_info
        self.assertEqual(info.type, FileAnalyzer.VIDEO)
        self.assertEqual(info.format, 'mp4')
        self.assertEqual((info.width, info.height), (640, 480))

    def test_audio_ogg_opus(self):
        info = self.sonde(fake_probe('ogg', ['opus'])).avprobe_info
        self.assertEqual((info.type, info.format),
                         (FileAnalyzer.AUDIO, 'ogg'))

    def test_image2(self):
        info = self.sonde(
            fake_probe('image2', ['png'], size=(10, 20))).avprobe_info
        self.assertEqual(info.type, FileAnalyzer.IMAGE)
        self.assertEqual(info.format, 'png')
        self.assertEqual((info.width, info.height), (10, 20))
        self.assertIsNone(info.duration)

    def test_sans_codec(self):
        info = self.sonde(fake_probe('mp3', [])).avprobe_info
        self.assertEqual(info.type, FileAnalyzer.OTHER)

    def test_flux_sans_nom_de_codec_ignore(self):
        sortie = json.dumps({
            'format': {'format_name': 'mp3', 'duration': '1'},
            'streams': [{'codec_type': 'data'}],
        }).encode()
        info = self.sonde(sortie).avprobe_info
        self.assertEqual(info.type, FileAnalyzer.OTHER)

    def test_combinaison_non_html5(self):
        info = self.sonde(fake_probe('mp3', ['aac'])).avprobe_info
        self.assertEqual(info.type, FileAnalyzer.OTHER)

    def test_format_inconnu(self):
        info = self.sonde(fake_probe('avi', ['h264', 'mp3'])).avprobe_info
        self.assertEqual(info.type, FileAnalyzer.OTHER)

    def test_ffprobe_en_echec(self):
        analyseur = self.analyseur('x.bin', b'junk')
        erreur = subprocess.CalledProcessError(1, 'ffprobe')
        with patch('common.utils.file.check_output', side_effect=erreur):
            self.assertEqual(
                analyseur.avprobe_info.type, FileAnalyzer.OTHER)

    def test_avprobe_absent_ffprobe_utilise(self):
        analyseur = self.analyseur('x.mp3', b'junk')
        sortie = fake_probe('mp3', ['mp3'])

        def check_output(args, **kwargs):
            if args[0] == 'avprobe':
                raise FileNotFoundError('avprobe')
            return sortie

        with patch('common.utils.file.check_output',
                   side_effect=check_output) as mock:
            self.assertEqual(
                analyseur.avprobe_info.type, FileAnalyzer.AUDIO)
        self.assertEqual(
            [c.args[0][0] for c in mock.call_args_list],
            ['avprobe', 'ffprobe'])

    @expectedFailure
    def test_ffprobe_introuvable_donne_autre(self):
        # Bug connu : ffprobe manquant lève FileNotFoundError, que le code
        # ne rattrape pas (seul CalledProcessError l’est).
        analyseur = self.analyseur('x.bin', b'junk')
        with patch('common.utils.file.check_output',
                   side_effect=FileNotFoundError('ffprobe')):
            self.assertEqual(
                analyseur.avprobe_info.type, FileAnalyzer.OTHER)


class ImageTestCase(FileAnalyzerTestCase):
    def test_image_et_dimensions(self):
        analyseur = self.png(size=(3, 2))
        self.assertEqual(analyseur.image.format, 'PNG')
        self.assertEqual(analyseur.image_dimensions, (3, 2))
        self.assertEqual(analyseur.image_width, 3)
        self.assertEqual(analyseur.image_height, 2)

    def test_type_image(self):
        self.assertEqual(self.png().type, FileAnalyzer.IMAGE)

    def test_format_name_image(self):
        # ffprobe n’est pas appelé si le fichier est une image reconnue.
        analyseur = self.png()
        with patch('common.utils.file.check_output',
                   side_effect=subprocess.CalledProcessError(1, 'x')):
            self.assertEqual(analyseur.format_name, 'PNG')

    def test_image_illisible(self):
        analyseur = self.analyseur('a.txt', b'hello')
        self.assertIsNone(analyseur.image)
        self.assertEqual(analyseur.image_dimensions, (None, None))

    def test_type_audio_mocke(self):
        analyseur = self.sonde(fake_probe('mp3', ['mp3']))
        self.assertEqual(analyseur.type, FileAnalyzer.AUDIO)
        self.assertEqual(analyseur.format_name, 'mp3')

    def test_type_video_mocke(self):
        analyseur = self.sonde(fake_probe('ogg', ['theora', 'vorbis']))
        self.assertEqual(analyseur.type, FileAnalyzer.VIDEO)

    def test_type_autre(self):
        analyseur = self.sonde(fake_probe('avi', ['h264', 'mp3']))
        self.assertEqual(analyseur.type, FileAnalyzer.OTHER)

    @expectedFailure
    def test_format_name_fichier_non_media(self):
        # Bug connu : `self.image` vaut None, d’où un AttributeError.
        analyseur = self.analyseur('a.txt', b'hello')
        with patch('common.utils.file.check_output',
                   side_effect=subprocess.CalledProcessError(1, 'x')):
            self.assertIsNone(analyseur.format_name)


class ValidateTestCase(FileAnalyzerTestCase):
    def test_type_attendu_ok(self):
        self.png().validate(expected_type=FileAnalyzer.IMAGE)

    def test_type_attendu_faux(self):
        with self.assertRaises(ValidationError):
            self.png().validate(expected_type=FileAnalyzer.AUDIO)

    @expectedFailure
    def test_format_attendu_ok(self):
        # Bug connu : `type` ferme le fichier, puis `image` l’ouvre fermé
        # (ValueError: seek of closed file).
        self.png().validate(
            expected_type=FileAnalyzer.IMAGE, expected_format='PNG')

    def test_format_attendu_faux(self):
        with self.assertRaises(ValidationError):
            self.png().validate(expected_format='ogg')

    def test_sans_attente(self):
        self.png().validate()

    def test_audio_mocke_format_ogg(self):
        analyseur = self.sonde(fake_probe('ogg', ['vorbis']))
        analyseur.validate(
            expected_type=FileAnalyzer.AUDIO, expected_format='ogg')

    def test_audio_mocke_mauvais_format(self):
        analyseur = self.sonde(fake_probe('mp3', ['mp3']))
        with self.assertRaises(ValidationError):
            analyseur.validate(
                expected_type=FileAnalyzer.AUDIO, expected_format='ogg')

    def test_message_utilise_verbose_name(self):
        with self.assertRaises(ValidationError) as cm:
            self.png().validate(expected_type=FileAnalyzer.VIDEO)
        self.assertIn('fichier', cm.exception.messages[0])

    def test_champ_ogg_du_modele(self):
        analyseur = self.analyseur(
            'a.png', self.png().file.read(), champ='fichier_ogg')
        self.assertEqual(analyseur.type, FileAnalyzer.IMAGE)


@skipUnless(HAS_FFMPEG, 'ffprobe et ffmpeg sont requis.')
class FfprobeReelTestCase(FileAnalyzerTestCase):
    def generer(self, nom, *args):
        chemin = self.media / nom
        subprocess.run(
            ['ffmpeg', '-v', 'error', '-f', 'lavfi',
             '-i', 'sine=frequency=440:duration=1', *args, str(chemin)],
            check=True, stdin=subprocess.DEVNULL,
        )
        return FileAnalyzer(Audio(etat_id=1, fichier=nom), 'fichier')

    def test_ogg_reel(self):
        analyseur = self.generer('a.ogg', '-c:a', 'libvorbis')
        self.assertEqual(analyseur.type, FileAnalyzer.AUDIO)
        self.assertEqual(analyseur.format_name, 'ogg')
        self.assertEqual(analyseur.avprobe_info.duration, 1)
        analyseur.validate(
            expected_type=FileAnalyzer.AUDIO, expected_format='ogg')

    def test_fichier_non_media_reel(self):
        analyseur = self.analyseur('a.txt', b'hello world')
        self.assertEqual(analyseur.avprobe_info.type, FileAnalyzer.OTHER)
        self.assertEqual(analyseur.type, FileAnalyzer.OTHER)
        with self.assertRaises(ValidationError):
            analyseur.validate(expected_type=FileAnalyzer.AUDIO)
