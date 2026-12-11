"""Tests for fusion-layer-list-pan-label (offscreen Qt).

An A3 layer's effective pan decides which channel the render
silences: pan_gains follows a balance law, so pan -1 gives
(1.0, 0.0) -- right channel silent -- pan +1 gives (0.0, 1.0) and
centre gives (1.0, 1.0). The timeline block already labels it
('pan +0.50', 'pan env -1.00-+1.00'), but the layer list
(_refresh_layers) named only file, composition start and duration:
measured probe, layers at centre, pan 0.5, hard left and with a
-1 -> 1 pan envelope all read byte-identical in the list
('A3  ♫  musica.wav  ·  0.0s / 4.0s', SAME_LIST=True for all three
pairs). The list item must label the effective range from
layer_pan_range with the timeline's 'pan' wording, and keep the
exact previous text at centre pan (0..0, or the key absent);
V2 image items never gain the suffix.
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

OLD_A3 = 'A3  ♫  musica.wav  ·  0.0s / 4.0s'
OLD_V2 = 'V2  ▧  foto.png  ·  1.0s / 3.0s'


class _FakeDoc:
    def __init__(self, images=(), audio=()):
        self.layers = {'images': list(images), 'audio': list(audio)}


def _audio(**overrides):
    layer = {'path': '/tmp/musica.wav', 'start': 0.0, 'duration': 4.0,
             'gain': 0.8, 'source_start': 0.0}
    layer.update(overrides)
    return layer


def _image(**overrides):
    layer = {'path': '/tmp/foto.png', 'start': 1.0, 'end': 4.0}
    layer.update(overrides)
    return layer


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
class LayerListPanLabelTests(unittest.TestCase):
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

    def test_half_right_pan_labels_its_value(self):
        items = self._items(_FakeDoc(audio=[_audio(pan=0.5)]))
        self.assertEqual(items, [(OLD_A3 + '  ·  pan +0.50',
                                  ('audio', 0))])

    def test_hard_left_pan_labels_its_value(self):
        items = self._items(_FakeDoc(audio=[_audio(pan=-1.0)]))
        self.assertEqual(items[0][0], OLD_A3 + '  ·  pan -1.00')

    def test_envelope_layer_labels_its_range(self):
        layer = _audio(pan_envelope=[{'t': 0.0, 'pan': -1.0},
                                     {'t': 4.0, 'pan': 1.0}])
        items = self._items(_FakeDoc(audio=[layer]))
        self.assertEqual(items[0][0], OLD_A3 + '  ·  pan -1.00–+1.00')

    def test_envelope_mid_extreme_labels_its_range(self):
        layer = _audio(pan_envelope=[{'t': 0.0, 'pan': 0.0},
                                     {'t': 2.0, 'pan': -1.0},
                                     {'t': 4.0, 'pan': 0.5}])
        items = self._items(_FakeDoc(audio=[layer]))
        self.assertEqual(items[0][0], OLD_A3 + '  ·  pan -1.00–+0.50')

    def test_centre_pan_keeps_the_old_text(self):
        items = self._items(_FakeDoc(audio=[_audio(pan=0.0)]))
        self.assertEqual(items[0][0], OLD_A3)

    def test_absent_pan_keeps_the_old_text(self):
        items = self._items(_FakeDoc(audio=[_audio()]))
        self.assertEqual(items[0][0], OLD_A3)

    def test_pan_combines_after_source_start(self):
        layer = _audio(source_start=30.0, pan=0.5)
        items = self._items(_FakeDoc(audio=[layer]))
        self.assertEqual(items[0][0],
                         OLD_A3 + '  ·  desde 30.0s  ·  pan +0.50')

    def test_centre_and_half_layers_differ(self):
        items = self._items(_FakeDoc(audio=[_audio(),
                                            _audio(pan=0.5)]))
        self.assertEqual(items[0][0], OLD_A3)
        self.assertEqual(items[1][0], OLD_A3 + '  ·  pan +0.50')
        self.assertEqual(items[1][1], ('audio', 1))

    def test_image_items_never_gain_the_suffix(self):
        items = self._items(_FakeDoc(images=[_image()],
                                     audio=[_audio(pan=-1.0)]))
        self.assertEqual(items[0], (OLD_V2, ('images', 0)))
        self.assertEqual(items[1][0], OLD_A3 + '  ·  pan -1.00')


if __name__ == '__main__':
    unittest.main()
