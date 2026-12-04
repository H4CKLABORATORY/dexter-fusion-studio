"""Tests for fusion-layer-list-flip-label (offscreen Qt).

A V2 image layer's effective flip decides how the render mirrors
it: layer_flip_at is 'none' for a default layer, 'horizontal' for
one fixed that way, and an envelope none -> vertical steps from
'none' at the layer start to 'vertical' later in the layer. The
timeline block already labels it ('flip H', 'flip env V'), but
the layer list (_refresh_layers) named only file, composition
start and duration: measured probe, layers at no flip, flipped
horizontally and with that envelope all read byte-identical in
the list ('V2  \\u25a7  foto.png  \\u00b7  1.0s / 3.0s', SAME_LIST=True for
both pairs). The list item must label the effective modes from
layer_flip_modes with the timeline's 'flip'/'flip env' wording
and _FLIP_SHORT codes, and keep the exact previous text at no
flip (('none',), the key absent, or an envelope all 'none'); A3
items never gain the suffix.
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
class LayerListFlipLabelTests(unittest.TestCase):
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

    def test_fixed_horizontal_flip_labels_h(self):
        items = self._items(_FakeDoc(images=[_image(flip='horizontal')]))
        self.assertEqual(items, [(OLD_V2 + '  \u00b7  flip H',
                                  ('images', 0))])

    def test_fixed_vertical_flip_labels_v(self):
        items = self._items(_FakeDoc(images=[_image(flip='vertical')]))
        self.assertEqual(items[0][0], OLD_V2 + '  \u00b7  flip V')

    def test_fixed_both_flip_labels_hv(self):
        items = self._items(_FakeDoc(images=[_image(flip='both')]))
        self.assertEqual(items[0][0], OLD_V2 + '  \u00b7  flip HV')

    def test_envelope_layer_labels_env_modes(self):
        layer = _image(flip_envelope=[{'t': 0.0, 'flip': 'none'},
                                      {'t': 2.0, 'flip': 'vertical'}])
        items = self._items(_FakeDoc(images=[layer]))
        self.assertEqual(items[0][0], OLD_V2 + '  \u00b7  flip env V')

    def test_envelope_two_modes_join_with_arrow(self):
        layer = _image(flip_envelope=[{'t': 0.0, 'flip': 'horizontal'},
                                      {'t': 2.0, 'flip': 'vertical'}])
        items = self._items(_FakeDoc(images=[layer]))
        self.assertEqual(items[0][0],
                         OLD_V2 + '  \u00b7  flip env H\u2192V')

    def test_envelope_replaces_fixed_flip(self):
        layer = _image(flip='both',
                       flip_envelope=[{'t': 0.0, 'flip': 'horizontal'},
                                      {'t': 2.0, 'flip': 'vertical'}])
        items = self._items(_FakeDoc(images=[layer]))
        self.assertEqual(items[0][0],
                         OLD_V2 + '  \u00b7  flip env H\u2192V')

    def test_explicit_none_keeps_the_old_text(self):
        items = self._items(_FakeDoc(images=[_image(flip='none')]))
        self.assertEqual(items[0][0], OLD_V2)

    def test_absent_flip_keeps_the_old_text(self):
        items = self._items(_FakeDoc(images=[_image()]))
        self.assertEqual(items[0][0], OLD_V2)

    def test_envelope_all_none_keeps_the_old_text(self):
        layer = _image(flip_envelope=[{'t': 0.0, 'flip': 'none'},
                                      {'t': 2.0, 'flip': 'none'}])
        items = self._items(_FakeDoc(images=[layer]))
        self.assertEqual(items[0][0], OLD_V2)

    def test_flip_combines_after_rotation(self):
        layer = _image(rotation=30.0, flip='horizontal')
        items = self._items(_FakeDoc(images=[layer]))
        self.assertEqual(items[0][0],
                         OLD_V2 + '  \u00b7  rot +30\u00b0  \u00b7  flip H')

    def test_default_and_flipped_layers_differ(self):
        items = self._items(_FakeDoc(images=[_image(),
                                             _image(flip='horizontal')]))
        self.assertEqual(items[0][0], OLD_V2)
        self.assertEqual(items[1][0], OLD_V2 + '  \u00b7  flip H')
        self.assertEqual(items[1][1], ('images', 1))

    def test_audio_items_never_gain_the_suffix(self):
        items = self._items(_FakeDoc(images=[_image(flip='horizontal')],
                                     audio=[_audio()]))
        self.assertEqual(items[0][0], OLD_V2 + '  \u00b7  flip H')
        self.assertEqual(items[1], (OLD_A3, ('audio', 0)))


if __name__ == '__main__':
    unittest.main()
