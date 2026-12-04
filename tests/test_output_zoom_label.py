"""Tests for fusion-output-zoom-label (offscreen Qt).

Each clip's zoom already flows through save() into the timeline
and the phase-2 plan as clip_zooms, and export_plan crops and
rescales every clip whose zoom is over 1.001, but the inspector
output label built by StudioWindow._refresh named only container,
platform, codec, framing, watermark, narration, subtitles, their
style, the cut style and the effect: a project with every clip at
zoom 1.0 and one with every clip at 1.50 read byte-identical there
(measured probe: same source, two 2 s clips, the frame at 1.0 s
differs in thousands of bytes between the two exports,
SAME_OUTPUT=True). The label must name the zoom only when it
describes the whole render exactly: every clip shares one zoom
over the render threshold. A mixed project has no single zoom to
name -- the clip info already names each clip's own zoom -- and a
flat, at-threshold, out-of-range, non-finite or non-numeric zoom
keeps the exact previous text.
"""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import unittest

from fusion.studio_model import StudioClip

try:
    from PySide6.QtWidgets import QApplication
    from fusion.studio_qt import StudioWindow, _zoom_text
except ImportError:
    QApplication = None
    StudioWindow = None
    _zoom_text = None


class _FakeDoc:
    def __init__(self, clips):
        self.clips = clips
        self.layers = {'images': [], 'audio': []}
        self.output_duration = sum(c.duration for c in clips)
        self.project = {'platform': 'youtube'}
        self.caption_style = 'classic'
        self.cut_style = 'hard'
        self.transition_seconds = 0.25


def _clips(zooms):
    return [StudioClip(float(2 * i), float(2 * i + 2), 'clean', z,
                       f'Clip{i + 1}') for i, z in enumerate(zooms)]


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
class OutputZoomLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _output_label(self, zooms):
        win = StudioWindow()
        try:
            win.document = _FakeDoc(_clips(zooms))
            win.timeline.selected_index = 0
            win._refresh()
            self.app.processEvents()
            return win.output_label.text()
        finally:
            win.close()

    def test_uniform_zoom_labels_the_zoom(self):
        self.assertEqual(self._output_label([1.5, 1.5]),
                         'MP4 · YOUTUBE · H.264 · Zoom: 1.50×')

    def test_uniform_single_clip_labels_the_zoom(self):
        self.assertEqual(self._output_label([1.25]),
                         'MP4 · YOUTUBE · H.264 · Zoom: 1.25×')

    def test_max_zoom_labels_the_zoom(self):
        self.assertEqual(self._output_label([1.6, 1.6]),
                         'MP4 · YOUTUBE · H.264 · Zoom: 1.60×')

    def test_flat_keeps_exact_old_label(self):
        self.assertEqual(self._output_label([1.0, 1.0]),
                         'MP4 · YOUTUBE · H.264')

    def test_at_threshold_keeps_exact_old_label(self):
        # export_plan applies the crop only over 1.001, and the
        # clip info names a zoom only over the same threshold.
        self.assertEqual(self._output_label([1.001, 1.001]),
                         'MP4 · YOUTUBE · H.264')

    def test_mixed_zooms_keep_exact_old_label(self):
        self.assertEqual(self._output_label([1.5, 1.0]),
                         'MP4 · YOUTUBE · H.264')
        self.assertEqual(self._output_label([1.5, 1.25]),
                         'MP4 · YOUTUBE · H.264')

    def test_out_of_range_keeps_exact_old_label(self):
        self.assertEqual(self._output_label([1.7, 1.7]),
                         'MP4 · YOUTUBE · H.264')
        self.assertEqual(self._output_label([0.5, 0.5]),
                         'MP4 · YOUTUBE · H.264')

    def test_labels_differ(self):
        self.assertNotEqual(self._output_label([1.0, 1.0]),
                            self._output_label([1.5, 1.5]))

    def test_helper_values(self):
        self.assertEqual(_zoom_text([1.5, 1.5]), '1.50')
        self.assertEqual(_zoom_text([1.25]), '1.25')
        self.assertEqual(_zoom_text([2, 2]), '')
        self.assertEqual(_zoom_text([1.0]), '')
        self.assertEqual(_zoom_text([1.001]), '')
        self.assertEqual(_zoom_text([1.5, 1.0]), '')
        self.assertEqual(_zoom_text([1.5, '1.5']), '')
        self.assertEqual(_zoom_text(['1.5', '1.5']), '')
        self.assertEqual(_zoom_text([True, True]), '')
        self.assertEqual(_zoom_text([float('nan')] * 2), '')
        self.assertEqual(_zoom_text([float('inf')] * 2), '')
        self.assertEqual(_zoom_text([]), '')
        self.assertEqual(_zoom_text(None), '')
        self.assertEqual(_zoom_text(1.5), '')


if __name__ == '__main__':
    unittest.main()
