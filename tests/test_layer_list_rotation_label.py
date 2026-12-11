"""Tests for fusion-layer-list-rotation-label (offscreen Qt).

A V2 image layer's effective rotation decides how the render
turns it: layer_rotation_at (the helper the render and the
preview share) is 0 for a default layer, +30 for one fixed at
that angle, and a rotation envelope -30 -> 90 sweeps through
+30 at mid-layer. The timeline block already labels it
('rot +30°', 'rot env -30°-+90°'), but the layer list
(_refresh_layers) named only file, composition start and
duration: measured probe, layers at no rotation, at +30 and
with that envelope all read byte-identical in the list
('V2  \\u25a7  foto.png  \\u00b7  1.0s / 3.0s', SAME_LIST=True for both
pairs). The list item must label the effective range from
layer_rotation_range with the timeline's 'rot' wording, and
keep the exact previous text at no rotation (0, or the key
absent); A3 items never gain the suffix.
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


class _FakeDoc:
    def __init__(self, images=(), audio=()):
        self.layers = {'images': list(images), 'audio': list(audio)}


def _image(**overrides):
    layer = {'path': '/tmp/foto.png', 'start': 1.0, 'end': 4.0}
    layer.update(overrides)
    return layer


def _audio(**overrides):
    layer = {'path': '/tmp/musica.wav', 'start': 0.0, 'duration': 4.0,
             'gain': 0.8, 'source_start': 0.0}
    layer.update(overrides)
    return layer


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
class LayerListRotationLabelTests(unittest.TestCase):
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

    def test_fixed_rotation_labels_its_value(self):
        items = self._items(_FakeDoc(images=[_image(rotation=30.0)]))
        self.assertEqual(items, [(OLD_V2 + '  \u00b7  rot +30\u00b0',
                                  ('images', 0))])

    def test_fixed_negative_rotation_labels_its_value(self):
        items = self._items(_FakeDoc(images=[_image(rotation=-45.0)]))
        self.assertEqual(items[0][0], OLD_V2 + '  \u00b7  rot -45\u00b0')

    def test_envelope_layer_labels_its_range(self):
        layer = _image(rotation_envelope=[{'t': 0.0, 'rotation': -30.0},
                                          {'t': 3.0, 'rotation': 90.0}])
        items = self._items(_FakeDoc(images=[layer]))
        self.assertEqual(items[0][0],
                         OLD_V2 + '  \u00b7  rot -30\u00b0\u2013+90\u00b0')

    def test_envelope_mid_extreme_labels_its_range(self):
        layer = _image(rotation_envelope=[{'t': 0.0, 'rotation': 30.0},
                                          {'t': 1.5, 'rotation': 90.0},
                                          {'t': 3.0, 'rotation': 30.0}])
        items = self._items(_FakeDoc(images=[layer]))
        self.assertEqual(items[0][0],
                         OLD_V2 + '  \u00b7  rot +30\u00b0\u2013+90\u00b0')

    def test_envelope_replaces_fixed_rotation(self):
        layer = _image(rotation=10.0, rotation_envelope=[
            {'t': 0.0, 'rotation': 0.0}, {'t': 3.0, 'rotation': 60.0}])
        items = self._items(_FakeDoc(images=[layer]))
        self.assertEqual(items[0][0],
                         OLD_V2 + '  \u00b7  rot +0\u00b0\u2013+60\u00b0')

    def test_zero_rotation_keeps_the_old_text(self):
        items = self._items(_FakeDoc(images=[_image(rotation=0.0)]))
        self.assertEqual(items[0][0], OLD_V2)

    def test_absent_rotation_keeps_the_old_text(self):
        items = self._items(_FakeDoc(images=[_image()]))
        self.assertEqual(items[0][0], OLD_V2)

    def test_envelope_all_zero_keeps_the_old_text(self):
        layer = _image(rotation_envelope=[{'t': 0.0, 'rotation': 0.0},
                                          {'t': 3.0, 'rotation': 0.0}])
        items = self._items(_FakeDoc(images=[layer]))
        self.assertEqual(items[0][0], OLD_V2)

    def test_rotation_combines_after_size(self):
        layer = _image(width=0.40, rotation=30.0)
        items = self._items(_FakeDoc(images=[layer]))
        self.assertEqual(items[0][0],
                         OLD_V2 + '  \u00b7  tam 40%  \u00b7  rot +30\u00b0')

    def test_default_and_fixed_layers_differ(self):
        items = self._items(_FakeDoc(images=[_image(),
                                             _image(rotation=30.0)]))
        self.assertEqual(items[0][0], OLD_V2)
        self.assertEqual(items[1][0], OLD_V2 + '  \u00b7  rot +30\u00b0')
        self.assertEqual(items[1][1], ('images', 1))

    def test_audio_items_never_gain_the_suffix(self):
        items = self._items(_FakeDoc(images=[_image(rotation=30.0)],
                                     audio=[_audio()]))
        self.assertEqual(items[0][0], OLD_V2 + '  \u00b7  rot +30\u00b0')
        self.assertEqual(items[1], (OLD_A3, ('audio', 0)))


if __name__ == '__main__':
    unittest.main()
