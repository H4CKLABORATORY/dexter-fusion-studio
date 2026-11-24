"""Tests for fusion-layer-list-opacity-label (offscreen Qt).

A V2 image layer's effective opacity decides how strongly the
render blends it over the base video: layer_opacity_at (the helper
the render and the preview share) is 1.0 for a full layer and 0.5
for one at opacity 0.5, and an opacity envelope 0 -> 1 sweeps the
whole range. The timeline block already labels it ('op 50%',
'op env 0%-100%'), but the layer list (_refresh_layers) named only
file, composition start and duration: measured probe, layers at
opacity 1, 0.5 and with a 0 -> 1 envelope all read byte-identical
in the list ('V2  ▧  foto.png  ·  1.0s / 3.0s', SAME_LIST=True for
both pairs). The list item must label the effective range from
layer_opacity_range with the timeline's 'op' wording, and keep the
exact previous text at full opacity (1..1, or the key absent);
A3 items never gain the suffix.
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

OLD_V2 = 'V2  ▧  foto.png  ·  1.0s / 3.0s'
OLD_A3 = 'A3  ♫  musica.wav  ·  0.0s / 4.0s'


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
class LayerListOpacityLabelTests(unittest.TestCase):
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

    def test_half_opacity_layer_labels_its_opacity(self):
        items = self._items(_FakeDoc(images=[_image(opacity=0.5)]))
        self.assertEqual(items, [(OLD_V2 + '  ·  op 50%',
                                  ('images', 0))])

    def test_quarter_opacity_labels_with_percent(self):
        items = self._items(_FakeDoc(images=[_image(opacity=0.25)]))
        self.assertEqual(items[0][0], OLD_V2 + '  ·  op 25%')

    def test_envelope_layer_labels_its_range(self):
        layer = _image(opacity_envelope=[{'t': 0.0, 'opacity': 0.0},
                                         {'t': 3.0, 'opacity': 1.0}])
        items = self._items(_FakeDoc(images=[layer]))
        self.assertEqual(items[0][0], OLD_V2 + '  ·  op 0%–100%')

    def test_fade_in_layer_labels_its_range(self):
        items = self._items(_FakeDoc(images=[_image(fade_in=2.0)]))
        self.assertEqual(items[0][0], OLD_V2 + '  ·  op 0%–100%'
                         '  ·  fade ent 2.0s')

    def test_full_opacity_keeps_the_old_text(self):
        items = self._items(_FakeDoc(images=[_image(opacity=1.0)]))
        self.assertEqual(items[0][0], OLD_V2)

    def test_absent_opacity_keeps_the_old_text(self):
        layer = _image()
        del layer['opacity']
        items = self._items(_FakeDoc(images=[layer]))
        self.assertEqual(items[0][0], OLD_V2)

    def test_full_and_half_layers_differ(self):
        items = self._items(_FakeDoc(images=[_image(),
                                            _image(opacity=0.5)]))
        self.assertEqual(items[0][0], OLD_V2)
        self.assertEqual(items[1][0], OLD_V2 + '  ·  op 50%')
        self.assertEqual(items[1][1], ('images', 1))

    def test_audio_items_never_gain_the_suffix(self):
        items = self._items(_FakeDoc(images=[_image(opacity=0.5)],
                                     audio=[_audio()]))
        self.assertEqual(items[0][0], OLD_V2 + '  ·  op 50%')
        self.assertEqual(items[1], (OLD_A3, ('audio', 0)))


if __name__ == '__main__':
    unittest.main()
