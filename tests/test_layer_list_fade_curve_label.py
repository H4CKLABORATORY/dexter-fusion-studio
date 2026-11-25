"""Tests for fusion-layer-list-fade-curve-label (offscreen Qt).

A fade's curve shapes its ramp: with the same 2 s fade-in, at
0.5 s a V2 layer's layer_opacity_at is 0.25 linear, 0.0625
exponential, 0.50 logarithmic, 0.1562 smooth (8x between
exponential and logarithmic), and an A3 layer's layer_gain_at is
0.20 / 0.05 / 0.40 / 0.125. The timeline blocks already name a
non-linear curve ('curva exp', via layer_fade_curves), but the
layer list (_refresh_layers) named only side and duration
('fade ent 2.0s'), so all four curves read byte-identical in the
list (SAME_LIST=True for linear-vs-exponential and
exponential-vs-logarithmic, both kinds). The list item must name
the active non-linear curves with the timeline's 'curva' wording
and deduped short names in in->out order, after the fade suffix,
and keep the exact previous text for linear curves, inactive
fades (curve set but duration 0/absent) and layers without
fades.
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
class LayerListFadeCurveLabelTests(unittest.TestCase):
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

    def test_image_exp_curve_labels_curva_exp(self):
        items = self._items(_FakeDoc(images=[
            _image(fade_in=2.0, fade_in_curve='exponential')]))
        self.assertEqual(items, [(OLD_V2 + OP_RANGE
                                  + '  \u00b7  fade ent 2.0s'
                                  + '  \u00b7  curva exp',
                                  ('images', 0))])

    def test_image_out_log_curve_labels_curva_log(self):
        items = self._items(_FakeDoc(images=[
            _image(fade_out=2.0, fade_out_curve='logarithmic')]))
        self.assertEqual(items[0][0], OLD_V2 + OP_RANGE
                         + '  \u00b7  fade sal 2.0s'
                         + '  \u00b7  curva log')

    def test_image_both_curves_label_in_out_order(self):
        items = self._items(_FakeDoc(images=[
            _image(fade_in=1.0, fade_in_curve='exponential',
                   fade_out=2.0, fade_out_curve='logarithmic')]))
        self.assertEqual(items[0][0], OLD_V2 + OP_RANGE
                         + '  \u00b7  fade ent 1.0s sal 2.0s'
                         + '  \u00b7  curva exp/log')

    def test_image_same_curve_both_sides_dedupes(self):
        items = self._items(_FakeDoc(images=[
            _image(fade_in=1.0, fade_in_curve='smooth',
                   fade_out=2.0, fade_out_curve='smooth')]))
        self.assertEqual(items[0][0], OLD_V2 + OP_RANGE
                         + '  \u00b7  fade ent 1.0s sal 2.0s'
                         + '  \u00b7  curva smooth')

    def test_image_linear_curve_keeps_the_old_text(self):
        items = self._items(_FakeDoc(images=[
            _image(fade_in=2.0, fade_in_curve='linear')]))
        self.assertEqual(items[0][0], OLD_V2 + OP_RANGE
                         + '  \u00b7  fade ent 2.0s')

    def test_image_inactive_curve_keeps_the_old_text(self):
        items = self._items(_FakeDoc(images=[
            _image(fade_in_curve='exponential')]))
        self.assertEqual(items[0][0], OLD_V2)

    def test_image_curved_and_linear_layers_differ(self):
        items = self._items(_FakeDoc(images=[
            _image(fade_in=2.0),
            _image(fade_in=2.0, fade_in_curve='exponential')]))
        self.assertNotEqual(items[0][0], items[1][0])
        self.assertEqual(items[1][1], ('images', 1))

    def test_audio_exp_curve_labels_curva_exp(self):
        items = self._items(_FakeDoc(audio=[
            _audio(fade_in=2.0, fade_in_curve='exponential')]))
        self.assertEqual(items, [(OLD_A3 + '  \u00b7  fade ent 2.0s'
                                  + '  \u00b7  curva exp',
                                  ('audio', 0))])

    def test_audio_both_curves_label_in_out_order(self):
        items = self._items(_FakeDoc(audio=[
            _audio(fade_in=1.0, fade_in_curve='logarithmic',
                   fade_out=2.0, fade_out_curve='exponential')]))
        self.assertEqual(items[0][0],
                         OLD_A3 + '  \u00b7  fade ent 1.0s sal 2.0s'
                         + '  \u00b7  curva log/exp')

    def test_audio_linear_curve_keeps_the_old_text(self):
        items = self._items(_FakeDoc(audio=[
            _audio(fade_in=2.0, fade_in_curve='linear')]))
        self.assertEqual(items[0][0], OLD_A3 + '  \u00b7  fade ent 2.0s')

    def test_audio_inactive_curve_keeps_the_old_text(self):
        items = self._items(_FakeDoc(audio=[
            _audio(fade_in_curve='exponential')]))
        self.assertEqual(items[0][0], OLD_A3)

    def test_audio_zero_fade_curve_keeps_the_old_text(self):
        items = self._items(_FakeDoc(audio=[
            _audio(fade_in=0, fade_in_curve='exponential')]))
        self.assertEqual(items[0][0], OLD_A3)

    def test_both_kinds_labelled_in_one_list(self):
        items = self._items(_FakeDoc(
            images=[_image(fade_out=1.5, fade_out_curve='smooth')],
            audio=[_audio(fade_in=0.5, fade_in_curve='exponential')]))
        self.assertEqual(items[0][0], OLD_V2 + OP_RANGE
                         + '  \u00b7  fade sal 1.5s'
                         + '  \u00b7  curva smooth')
        self.assertEqual(items[1], (OLD_A3 + '  \u00b7  fade ent 0.5s'
                                    + '  \u00b7  curva exp',
                                    ('audio', 0)))


if __name__ == '__main__':
    unittest.main()
