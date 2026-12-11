"""Tests for fusion-v1-clip-info-label (offscreen Qt).

The inspector summary of the selected V1 clip showed only label,
source range and duration: a clip with effect 'hype' at zoom 1.6 and
a plain 'clean' clip at zoom 1.0 read byte-identical there, even
though the render applies a different filter chain for the effect
(engine.py EFFECTS) and crops the frame centre to width/zoom when
zoom > 1.001. The summary must name a non-default effect and an
effective zoom, and a plain clip (clean, zoom at/below the render
no-op threshold) must keep the exact previous text.
"""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import unittest

from fusion.studio_model import StudioClip

try:
    from PySide6.QtWidgets import QApplication
    from fusion.studio_qt import StudioWindow
except ImportError:
    QApplication = None

PLAIN = 'Clip prueba\n00:00:00:00 → 00:00:04:00\nDuración 4.00s'


class _FakeDoc:
    def __init__(self, clip):
        self.clips = [clip]
        self.layers = {'images': [], 'audio': []}
        self.output_duration = clip.duration
        self.project = {'platform': 'youtube'}
        self.caption_style = 'classic'
        # fusion-v1-clip-info-fakedoc-fix: _refresh (desde la pieza
        # fusion-qt-transition-controls) lee doc.cut_style y
        # doc.transition_seconds sin getattr; el StudioDocument real
        # siempre los define con estos defaults (studio_model.py:
        # 'hard' / 0.25 sin timeline guardado). Sin ellos, las 7
        # pruebas de este archivo erroran con la venv (PySide6 real)
        # y la rotura quedaba oculta en la suite de la casa, que
        # salta Qt sin PySide6.
        self.cut_style = 'hard'
        self.transition_seconds = 0.25


def _clip(effect='clean', zoom=1.0):
    return StudioClip(0.0, 4.0, effect, zoom, 'Clip prueba')


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
class ClipInfoLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _info(self, clip):
        win = StudioWindow()
        win.document = _FakeDoc(clip)
        win.timeline.selected_index = 0
        win._refresh()
        self.app.processEvents()
        text = win.clip_info.text()
        win.close()
        return text

    def test_effected_clip_labels_its_effect(self):
        self.assertEqual(self._info(_clip('hype', 1.0)),
                         PLAIN + '\nEfecto: hype')

    def test_zoomed_clip_labels_its_zoom(self):
        self.assertEqual(self._info(_clip('clean', 1.6)),
                         PLAIN + '\nZoom: 1.60×')

    def test_partial_zoom_labels_its_value(self):
        self.assertEqual(self._info(_clip('clean', 1.2)),
                         PLAIN + '\nZoom: 1.20×')

    def test_effect_and_zoom_share_one_line(self):
        self.assertEqual(self._info(_clip('hype', 1.6)),
                         PLAIN + '\nEfecto: hype · Zoom: 1.60×')

    def test_plain_clip_keeps_the_old_text(self):
        self.assertEqual(self._info(_clip('clean', 1.0)), PLAIN)

    def test_render_noop_threshold_keeps_the_old_text(self):
        self.assertEqual(self._info(_clip('clean', 1.001)), PLAIN)

    def test_effected_and_plain_differ(self):
        self.assertNotEqual(self._info(_clip('clean', 1.0)),
                            self._info(_clip('hype', 1.6)))


if __name__ == '__main__':
    unittest.main()
