"""Qt dialog test for fusion-v2-qt-rotation-size-curves (offscreen).

The V2 image edit dialog must offer the rotation- and size-envelope
curves (validated by validate_layers, transported by add_image and
applied by the render since fusion-v2-rotation-envelope /
fusion-v2-size-envelope) next to the opacity/position curves it
already offered. The dialog's exec is stubbed: it records the curve
combos it finds and picks non-default values for the two new ones,
so the test proves the choices flow into document.update_layer.
"""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import unittest
try:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QListWidgetItem
    from fusion.studio_qt import StudioWindow
    from fusion.composition_layers import FADE_CURVES
except ImportError:
    QApplication = None


class _FakeDocument:
    def __init__(self, layer):
        self.layers = {'images': [layer], 'audio': []}
        self.changes = None

    def update_layer(self, kind, index, **changes):
        self.changes = (kind, index, changes)


def _image_layer(**overrides):
    layer = {'path': 'x.png', 'start': 0, 'end': 4, 'width': .24,
             'x': .5, 'y': .8, 'opacity': 1, 'rotation': 0, 'flip': 'none',
             'fade_in': 0, 'fade_out': 0,
             'fade_in_curve': 'linear', 'fade_out_curve': 'linear',
             'opacity_envelope_curve': 'linear',
             'position_envelope_curve': 'linear',
             'rotation_envelope_curve': 'linear',
             'size_envelope_curve': 'linear'}
    layer.update(overrides)
    return layer


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
class QtEnvelopeCurvesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _run_dialog(self, layer, picks):
        win = StudioWindow()
        doc = _FakeDocument(layer)
        win.document = doc
        win._refresh = lambda *a, **k: None
        win.timeline.redraw = lambda *a, **k: None
        item = QListWidgetItem('img')
        item.setData(Qt.ItemDataRole.UserRole, ('images', 0))
        win.layer_list.addItem(item)
        win.layer_list.setCurrentItem(item)
        seen = {}

        def fake_exec(dialog):
            combos = [c for c in dialog.findChildren(QComboBox)
                      if [c.itemText(i) for i in range(c.count())] == list(FADE_CURVES)]
            seen['curves'] = [c.currentText() for c in combos]
            for idx, value in picks.items():
                combos[idx].setCurrentText(value)
            return QDialog.DialogCode.Accepted

        original = QDialog.exec
        QDialog.exec = fake_exec
        try:
            win.edit_selected_layer()
        finally:
            QDialog.exec = original
            win.close()
        return doc, seen

    def test_dialog_offers_six_curve_combos(self):
        doc, seen = self._run_dialog(_image_layer(), {})
        # fade in, fade out, opacity, position, rotation, size
        self.assertEqual(len(seen['curves']), 6)

    def test_rotation_and_size_curve_choices_are_applied(self):
        # curve combo order follows curve_fields creation order:
        # 0 fade_in, 1 fade_out, 2 opacity, 3 position, 4 rotation, 5 size
        doc, seen = self._run_dialog(_image_layer(), {4: 'smooth', 5: 'exponential'})
        self.assertIsNotNone(doc.changes)
        changes = doc.changes[2]
        self.assertEqual(changes['rotation_envelope_curve'], 'smooth')
        self.assertEqual(changes['size_envelope_curve'], 'exponential')

    def test_existing_curve_values_are_shown(self):
        doc, seen = self._run_dialog(
            _image_layer(rotation_envelope_curve='logarithmic',
                         size_envelope_curve='smooth'), {})
        self.assertEqual(seen['curves'][4], 'logarithmic')
        self.assertEqual(seen['curves'][5], 'smooth')
        changes = doc.changes[2]
        self.assertEqual(changes['rotation_envelope_curve'], 'logarithmic')
        self.assertEqual(changes['size_envelope_curve'], 'smooth')


if __name__ == '__main__':
    unittest.main()
