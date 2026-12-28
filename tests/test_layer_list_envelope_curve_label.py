"""Tests for fusion-layer-list-envelope-curve-label (offscreen Qt).

An envelope's curve shapes every segment: with the same rotation
envelope 0 -> 90 over 4 s, at 1 s of the sweep a V2 layer's
layer_rotation_at is 22.5 linear, 5.625 exponential, 45.0
logarithmic, 14.0625 smooth (8x between exponential and
logarithmic), and with the same gain envelope 0 -> 1 an A3 layer's
layer_gain_at at t=1 is 0.25 / 0.0625 / 0.50 / 0.1562. The timeline
blocks already name a non-linear envelope curve ('envcurva exp',
via layer_v2_envelope_curves / layer_envelope_curves), but the
layer list (_refresh_layers) named only the envelope ranges, so
all four curves read byte-identical in the list (SAME_LIST=True
for linear-vs-exponential and exponential-vs-logarithmic, both
kinds). The list item must name the present non-linear envelope
curves with the timeline's 'envcurva' wording and deduped short
names in the helpers' own order, after the fade-curve suffix, and
keep the exact previous text for linear curves, curves without an
envelope (or with an empty one) and layers without envelopes.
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
ROT_RANGE = '  \u00b7  rot +0\u00b0\u2013+90\u00b0'
OP_RANGE = '  \u00b7  op 0%\u2013100%'
PAN_RANGE = '  \u00b7  pan -1.00\u2013+1.00'

ROT_ENV = [{'t': 0.0, 'rotation': 0.0}, {'t': 4.0, 'rotation': 90.0}]
OP_ENV = [{'t': 0.0, 'opacity': 0.0}, {'t': 3.0, 'opacity': 1.0}]
GAIN_ENV = [{'t': 0.0, 'gain': 0.0}, {'t': 4.0, 'gain': 1.0}]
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
class LayerListEnvelopeCurveLabelTests(unittest.TestCase):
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

    def test_image_rotation_exp_curve_labels_envcurva_exp(self):
        items = self._items(_FakeDoc(images=[
            _image(rotation_envelope=ROT_ENV,
                   rotation_envelope_curve='exponential')]))
        self.assertEqual(items, [(OLD_V2 + ROT_RANGE
                                  + '  \u00b7  envcurva exp',
                                  ('images', 0))])

    def test_image_opacity_log_curve_labels_after_op_range(self):
        items = self._items(_FakeDoc(images=[
            _image(opacity_envelope=OP_ENV,
                   opacity_envelope_curve='logarithmic')]))
        self.assertEqual(items[0][0], OLD_V2 + OP_RANGE
                         + '  \u00b7  envcurva log')

    def test_image_two_curves_label_in_helper_order(self):
        items = self._items(_FakeDoc(images=[
            _image(rotation_envelope=ROT_ENV,
                   rotation_envelope_curve='logarithmic',
                   opacity_envelope=OP_ENV,
                   opacity_envelope_curve='exponential')]))
        self.assertEqual(items[0][0], OLD_V2 + OP_RANGE + ROT_RANGE
                         + '  \u00b7  envcurva exp/log')

    def test_image_same_curve_two_envelopes_dedupes(self):
        items = self._items(_FakeDoc(images=[
            _image(rotation_envelope=ROT_ENV,
                   rotation_envelope_curve='smooth',
                   opacity_envelope=OP_ENV,
                   opacity_envelope_curve='smooth')]))
        self.assertEqual(items[0][0], OLD_V2 + OP_RANGE + ROT_RANGE
                         + '  \u00b7  envcurva smooth')

    def test_image_linear_curve_keeps_the_old_text(self):
        items = self._items(_FakeDoc(images=[
            _image(rotation_envelope=ROT_ENV,
                   rotation_envelope_curve='linear')]))
        self.assertEqual(items[0][0], OLD_V2 + ROT_RANGE)

    def test_image_curve_without_envelope_keeps_the_old_text(self):
        items = self._items(_FakeDoc(images=[
            _image(rotation_envelope_curve='exponential')]))
        self.assertEqual(items[0][0], OLD_V2)

    def test_image_empty_envelope_keeps_the_old_text(self):
        items = self._items(_FakeDoc(images=[
            _image(rotation_envelope=[],
                   rotation_envelope_curve='exponential')]))
        self.assertEqual(items[0][0], OLD_V2)

    def test_image_curved_and_linear_layers_differ(self):
        items = self._items(_FakeDoc(images=[
            _image(rotation_envelope=ROT_ENV),
            _image(rotation_envelope=ROT_ENV,
                   rotation_envelope_curve='exponential')]))
        self.assertNotEqual(items[0][0], items[1][0])
        self.assertEqual(items[1][1], ('images', 1))

    def test_audio_gain_exp_curve_labels_envcurva_exp(self):
        items = self._items(_FakeDoc(audio=[
            _audio(gain_envelope=GAIN_ENV,
                   gain_envelope_curve='exponential')]))
        self.assertEqual(items, [(OLD_A3 + '  \u00b7  vol env 0%\u2013100%'
                                  + '  \u00b7  envcurva exp',
                                  ('audio', 0))])

    def test_audio_both_curves_label_in_gain_pan_order(self):
        items = self._items(_FakeDoc(audio=[
            _audio(gain_envelope=GAIN_ENV,
                   gain_envelope_curve='exponential',
                   pan_envelope=PAN_ENV,
                   pan_envelope_curve='logarithmic')]))
        self.assertEqual(items[0][0], OLD_A3
                         + '  \u00b7  vol env 0%\u2013100%' + PAN_RANGE
                         + '  \u00b7  envcurva exp/log')

    def test_audio_linear_curve_keeps_the_old_text(self):
        items = self._items(_FakeDoc(audio=[
            _audio(gain_envelope=GAIN_ENV,
                   gain_envelope_curve='linear')]))
        # No 'envcurva' suffix (linear curve); the gain envelope's
        # range is named by fusion-layer-list-gain-envelope-label.
        self.assertEqual(items[0][0], OLD_A3
                         + '  \u00b7  vol env 0%\u2013100%')

    def test_audio_curve_without_envelope_keeps_the_old_text(self):
        items = self._items(_FakeDoc(audio=[
            _audio(gain_envelope_curve='exponential')]))
        self.assertEqual(items[0][0], OLD_A3)

    def test_both_kinds_labelled_in_one_list(self):
        items = self._items(_FakeDoc(
            images=[_image(rotation_envelope=ROT_ENV,
                           rotation_envelope_curve='smooth')],
            audio=[_audio(gain_envelope=GAIN_ENV,
                          gain_envelope_curve='exponential')]))
        self.assertEqual(items[0][0], OLD_V2 + ROT_RANGE
                         + '  \u00b7  envcurva smooth')
        self.assertEqual(items[1], (OLD_A3
                                    + '  \u00b7  vol env 0%\u2013100%'
                                    + '  \u00b7  envcurva exp',
                                    ('audio', 0)))


if __name__ == '__main__':
    unittest.main()
