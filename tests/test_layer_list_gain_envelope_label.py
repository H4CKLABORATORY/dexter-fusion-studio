"""Tests for fusion-layer-list-gain-envelope-label (offscreen Qt).

An A3 layer's gain envelope replaces its fixed gain in the
render: with fixed gain 0.8 the layer sounds 0.8 at mid-layer,
with an envelope 0 -> 1 it sounds 0.5 there and with an envelope
0 -> 0.5 it sounds 0.25 (layer_gain_range (0.8, 0.8) / (0.0, 1.0)
/ (0.0, 0.5)). The timeline block already labels the envelope
range ('env 0%-100%', via layer_gain_range), but the layer list
(_refresh_layers) named no gain at all, so all three layers read
byte-identical in the list (SAME_LIST=True for both pairs). The
list item must name the effective range of a present gain
envelope with the timeline's 'vol env' wording, right after the
source-start suffix, and keep the exact previous text for layers
without a gain envelope (or with an empty one) and for V2
images. The fixed gain stays unlabelled here, as settled in
earlier rounds: the timeline labels it always, so it has no
exact-text frontier in this list.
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

OLD_V2 = 'V2  \u25a7  foto.png  \u00b7  1.0s / 4.0s'
OLD_A3 = 'A3  \u266b  musica.wav  \u00b7  0.0s / 4.0s'
VOL_ENV_FULL = '  \u00b7  vol env 0%\u2013100%'
PAN_RANGE = '  \u00b7  pan -1.00\u2013+1.00'

ENV_FULL = [{'t': 0.0, 'gain': 0.0}, {'t': 4.0, 'gain': 1.0}]
ENV_HALF = [{'t': 0.0, 'gain': 0.0}, {'t': 4.0, 'gain': 0.5}]
ENV_FLAT = [{'t': 0.0, 'gain': 0.35}, {'t': 4.0, 'gain': 0.35}]
PAN_ENV = [{'t': 0.0, 'pan': -1.0}, {'t': 4.0, 'pan': 1.0}]


class _FakeDoc:
    def __init__(self, images=(), audio=()):
        self.layers = {'images': list(images), 'audio': list(audio)}


def _image(**overrides):
    layer = {'path': '/tmp/foto.png', 'start': 1.0, 'end': 5.0,
             'opacity': 1.0}
    layer.update(overrides)
    return layer


def _audio(**overrides):
    layer = {'path': '/tmp/musica.wav', 'start': 0.0, 'duration': 4.0,
             'gain': 0.8, 'source_start': 0.0}
    layer.update(overrides)
    return layer


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
class LayerListGainEnvelopeLabelTests(unittest.TestCase):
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

    def test_gain_envelope_full_range_labels_vol_env(self):
        items = self._items(_FakeDoc(audio=[
            _audio(gain_envelope=ENV_FULL)]))
        self.assertEqual(items, [(OLD_A3 + VOL_ENV_FULL, ('audio', 0))])

    def test_gain_envelope_half_range_labels_its_range(self):
        items = self._items(_FakeDoc(audio=[
            _audio(gain_envelope=ENV_HALF)]))
        self.assertEqual(items[0][0],
                         OLD_A3 + '  \u00b7  vol env 0%\u201350%')

    def test_gain_envelope_flat_labels_like_the_timeline(self):
        items = self._items(_FakeDoc(audio=[
            _audio(gain_envelope=ENV_FLAT)]))
        self.assertEqual(items[0][0],
                         OLD_A3 + '  \u00b7  vol env 35%\u201335%')

    def test_fixed_gain_keeps_the_old_text(self):
        items = self._items(_FakeDoc(audio=[_audio()]))
        self.assertEqual(items[0][0], OLD_A3)

    def test_empty_gain_envelope_keeps_the_old_text(self):
        items = self._items(_FakeDoc(audio=[
            _audio(gain_envelope=[])]))
        self.assertEqual(items[0][0], OLD_A3)

    def test_gain_envelope_labels_before_pan_range(self):
        items = self._items(_FakeDoc(audio=[
            _audio(gain_envelope=ENV_FULL, pan_envelope=PAN_ENV)]))
        self.assertEqual(items[0][0],
                         OLD_A3 + VOL_ENV_FULL + PAN_RANGE)

    def test_gain_envelope_with_fade_labels_range_and_fade(self):
        items = self._items(_FakeDoc(audio=[
            _audio(gain_envelope=ENV_FULL, fade_in=2.0)]))
        self.assertEqual(items[0][0], OLD_A3 + VOL_ENV_FULL
                         + '  \u00b7  fade ent 2.0s')

    def test_gain_envelope_with_curve_labels_range_and_curve(self):
        items = self._items(_FakeDoc(audio=[
            _audio(gain_envelope=ENV_FULL,
                   gain_envelope_curve='exponential')]))
        self.assertEqual(items[0][0], OLD_A3 + VOL_ENV_FULL
                         + '  \u00b7  envcurva exp')

    def test_enveloped_and_fixed_layers_differ(self):
        items = self._items(_FakeDoc(audio=[
            _audio(), _audio(gain_envelope=ENV_FULL)]))
        self.assertNotEqual(items[0][0], items[1][0])
        self.assertEqual(items[1][1], ('audio', 1))

    def test_image_layer_never_gains_the_suffix(self):
        items = self._items(_FakeDoc(images=[_image()],
                                     audio=[_audio(gain_envelope=ENV_FULL)]))
        self.assertEqual(items[0][0], OLD_V2)
        self.assertEqual(items[1][0], OLD_A3 + VOL_ENV_FULL)


if __name__ == '__main__':
    unittest.main()
