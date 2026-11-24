"""Tests for fusion-layer-list-fade-label (offscreen Qt).

A layer's fades decide where it is transparent/silent: a V2
fade-in layer has layer_opacity_at 0.25 at its head and 1.0 at its
tail, a fade-out layer the mirror (1.0 head, 0.25 tail); an A3
layer's layer_gain_at drops from 0.8 to 0.2 at the faded edge. The
timeline blocks already name the fades by side and duration
('ent 2.0s', 'sal 3.0s'), but the layer list (_refresh_layers)
named neither: on V2 a fade surfaced only as the opacity range it
causes, so fade-in and fade-out layers read byte-identical
('op 0%-100%' both, SAME_LIST=True), and on A3 the fades did not
surface at all (default, fade-in and fade-out layers all read
byte-identical, SAME_LIST=True for both pairs). The list item
must name the active fades from fade_in/fade_out with the
timeline's 'fade' + 'ent'/'sal' wording, for both kinds, and keep
the exact previous text with no fade (0 or absent on both sides).
"""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import unittest

try:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    from fusion.studio_qt import StudioWindow
except ImportError:
    QApplication = None

OLD_V2 = 'V2  \u25a7  foto.png  \u00b7  1.0s / 3.0s'
OLD_A3 = 'A3  \u266b  musica.wav  \u00b7  0.0s / 4.0s'
OP_RANGE = '  \u00b7  op 0%\u2013100%'


class _FakeDoc:
    def __init__(self, images=(), audio=()):
        self.layers = {'images': list(images), 'audio': list(audio)}


def _image(**overrides):
    layer = {'path': '/tmp/foto.png', 'start': 1.0, 'end': 4.0,
             'opacity': 1.0}
    layer.update(overrides)
    return layer


def _audio(**overrides):
    layer = {'path': '/tmp/musica.wav', 'start': 0.0, 'duration': 4.0,
             'gain': 0.8, 'source_start': 0.0}
    layer.update(overrides)
    return layer


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
class LayerListFadeLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _items(self, doc):
        win = StudioWindow()
        win.document = doc
        win._refresh_layers()
        self.app.processEvents()
        items = [(win.layer_list.item(i).text(),
                  win.layer_list.item(i).data(Qt.ItemDataRole.UserRole))
                 for i in range(win.layer_list.count())]
        win.close()
        return items

    def test_image_fade_in_labels_ent(self):
        items = self._items(_FakeDoc(images=[_image(fade_in=2.0)]))
        self.assertEqual(items, [(OLD_V2 + OP_RANGE
                                  + '  \u00b7  fade ent 2.0s',
                                  ('images', 0))])

    def test_image_fade_out_labels_sal(self):
        items = self._items(_FakeDoc(images=[_image(fade_out=2.0)]))
        self.assertEqual(items[0][0], OLD_V2 + OP_RANGE
                         + '  \u00b7  fade sal 2.0s')

    def test_image_both_fades_label_both_sides(self):
        items = self._items(_FakeDoc(images=[_image(fade_in=1.0,
                                                    fade_out=2.0)]))
        self.assertEqual(items[0][0], OLD_V2 + OP_RANGE
                         + '  \u00b7  fade ent 1.0s sal 2.0s')

    def test_image_fade_in_and_out_layers_differ(self):
        items = self._items(_FakeDoc(images=[_image(fade_in=2.0),
                                             _image(fade_out=2.0)]))
        self.assertNotEqual(items[0][0], items[1][0])
        self.assertEqual(items[1][1], ('images', 1))

    def test_image_no_fade_keeps_the_old_text(self):
        items = self._items(_FakeDoc(images=[_image()]))
        self.assertEqual(items[0][0], OLD_V2)

    def test_image_zero_fades_keep_the_old_text(self):
        items = self._items(_FakeDoc(images=[_image(fade_in=0,
                                                    fade_out=0.0)]))
        self.assertEqual(items[0][0], OLD_V2)

    def test_image_fade_combines_after_flip(self):
        layer = _image(flip='horizontal', fade_in=1.0)
        items = self._items(_FakeDoc(images=[layer]))
        self.assertEqual(items[0][0], OLD_V2 + OP_RANGE
                         + '  \u00b7  flip H  \u00b7  fade ent 1.0s')

    def test_audio_fade_in_labels_ent(self):
        items = self._items(_FakeDoc(audio=[_audio(fade_in=2.0)]))
        self.assertEqual(items, [(OLD_A3 + '  \u00b7  fade ent 2.0s',
                                  ('audio', 0))])

    def test_audio_fade_out_labels_sal(self):
        items = self._items(_FakeDoc(audio=[_audio(fade_out=3.0)]))
        self.assertEqual(items[0][0], OLD_A3 + '  \u00b7  fade sal 3.0s')

    def test_audio_both_fades_label_both_sides(self):
        items = self._items(_FakeDoc(audio=[_audio(fade_in=1.0,
                                                   fade_out=2.0)]))
        self.assertEqual(items[0][0],
                         OLD_A3 + '  \u00b7  fade ent 1.0s sal 2.0s')

    def test_audio_no_fade_keeps_the_old_text(self):
        items = self._items(_FakeDoc(audio=[_audio()]))
        self.assertEqual(items[0][0], OLD_A3)

    def test_audio_zero_fades_keep_the_old_text(self):
        items = self._items(_FakeDoc(audio=[_audio(fade_in=0,
                                                   fade_out=0.0)]))
        self.assertEqual(items[0][0], OLD_A3)

    def test_audio_fade_combines_after_pan(self):
        layer = _audio(pan=-1.0, fade_in=2.0)
        items = self._items(_FakeDoc(audio=[layer]))
        self.assertEqual(items[0][0], OLD_A3
                         + '  \u00b7  pan -1.00  \u00b7  fade ent 2.0s')

    def test_both_kinds_labelled_in_one_list(self):
        items = self._items(_FakeDoc(images=[_image(fade_out=1.5)],
                                     audio=[_audio(fade_in=0.5)]))
        self.assertEqual(items[0][0], OLD_V2 + OP_RANGE
                         + '  \u00b7  fade sal 1.5s')
        self.assertEqual(items[1], (OLD_A3 + '  \u00b7  fade ent 0.5s',
                                    ('audio', 0)))


if __name__ == '__main__':
    unittest.main()
