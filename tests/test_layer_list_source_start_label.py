"""Tests for fusion-layer-list-source-start-label (offscreen Qt).

An A3 layer's source_start selects the fragment inside its file:
the render trims with atrim=start=source_start and the waveform and
meters decode that same slice. The timeline block already labels it
('desde 30.0s', fusion-a3-timeline-source-start-label), but the
layer list (_refresh_layers) named only file, composition start and
duration: measured probe (two-tone WAV, loud then quiet) peaks
1.000 from source_start 0 and 0.116 from 1.5 s, yet both layers read
byte-identical in the list ('A3  ♫  probe_two_tone.wav  ·  0.0s /
4.0s'). The list item must label a non-zero source_start with the
timeline's own wording, and keep the exact previous text when it is
0 or absent; V2 image items never gain the suffix.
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
class LayerListSourceStartLabelTests(unittest.TestCase):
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

    def test_offset_layer_labels_its_source_start(self):
        items = self._items(_FakeDoc(audio=[_audio(source_start=30.0)]))
        self.assertEqual(items, [(OLD_A3 + '  ·  desde 30.0s',
                                  ('audio', 0))])

    def test_fractional_offset_labels_with_one_decimal(self):
        items = self._items(_FakeDoc(audio=[_audio(source_start=1.5)]))
        self.assertEqual(items[0][0], OLD_A3 + '  ·  desde 1.5s')

    def test_zero_offset_keeps_the_old_text(self):
        items = self._items(_FakeDoc(audio=[_audio(source_start=0.0)]))
        self.assertEqual(items[0][0], OLD_A3)

    def test_absent_offset_keeps_the_old_text(self):
        layer = _audio()
        del layer['source_start']
        items = self._items(_FakeDoc(audio=[layer]))
        self.assertEqual(items[0][0], OLD_A3)

    def test_offset_and_zero_layers_differ(self):
        items = self._items(_FakeDoc(audio=[_audio(),
                                            _audio(source_start=12.0)]))
        self.assertEqual(items[0][0], OLD_A3)
        self.assertEqual(items[1][0], OLD_A3 + '  ·  desde 12.0s')
        self.assertEqual(items[1][1], ('audio', 1))

    def test_image_items_never_gain_the_suffix(self):
        items = self._items(_FakeDoc(images=[_image()],
                                     audio=[_audio(source_start=30.0)]))
        self.assertEqual(items[0], (OLD_V2, ('images', 0)))
        self.assertEqual(items[1][0], OLD_A3 + '  ·  desde 30.0s')


if __name__ == '__main__':
    unittest.main()
