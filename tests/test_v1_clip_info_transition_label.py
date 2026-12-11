"""Tests for fusion-v1-clip-info-transition-label (offscreen Qt).

The timeline blocks already label the V1 transition (sister pieces
fusion-v1-timeline-transition-label and fusion-v1-timeline-fade-label),
but the inspector summary of the selected clip named only effect and
zoom: hard, crossfade and fade projects read byte-identical there
(measured probe SAME_INFO_HARD_VS_CROSSFADE_SEL1=True), although the
render differs -- crossfade subtracts transition_seconds once per join
(8.0 s of clips render 7.6 s at 0.40 s) and fade fades every clip in/out
with d=min(.20, duration/4). The summary must mirror the timeline
semantics exactly: crossfade labels only a selected clip after the
first, with transition_seconds; fade labels every clip with its own
per-clip value, never transition_seconds; hard keeps the old text.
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

UNO = 'Uno\n00:00:00:00 → 00:00:04:00\nDuración 4.00s'
DOS = 'Dos\n00:00:04:00 → 00:00:08:00\nDuración 4.00s'


class _FakeDoc:
    def __init__(self, clips, cut_style='hard', transition_seconds=0.25):
        self.clips = clips
        self.layers = {'images': [], 'audio': []}
        self.output_duration = sum(c.duration for c in clips)
        self.project = {'platform': 'youtube'}
        self.caption_style = 'classic'
        self.cut_style = cut_style
        self.transition_seconds = transition_seconds


def _clips(effect='clean', zoom=1.0):
    return [StudioClip(0.0, 4.0, effect, zoom, 'Uno'),
            StudioClip(4.0, 8.0, effect, zoom, 'Dos')]


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
class ClipInfoTransitionLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _info(self, cut_style='hard', transition_seconds=0.25, selected=1,
              clips=None):
        win = StudioWindow()
        win.document = _FakeDoc(clips if clips is not None else _clips(),
                                cut_style, transition_seconds)
        win.timeline.selected_index = selected
        win._refresh()
        self.app.processEvents()
        text = win.clip_info.text()
        win.close()
        return text

    def test_crossfade_labels_a_clip_after_the_first(self):
        self.assertEqual(self._info('crossfade', 0.40, 1),
                         DOS + '\nTransición: crossfade 0.40s')

    def test_crossfade_first_clip_has_no_incoming_join(self):
        self.assertEqual(self._info('crossfade', 0.40, 0), UNO)

    def test_crossfade_labels_its_own_value(self):
        text = self._info('crossfade', 0.80, 1)
        self.assertIn('Transición: crossfade 0.80s', text)
        self.assertNotIn('0.40', text)

    def test_fade_labels_every_clip_with_its_per_clip_value(self):
        # transition_seconds is 0.40 on purpose: the fade value is
        # min(.20, 4/4) = 0.20 per clip, never transition_seconds.
        self.assertEqual(self._info('fade', 0.40, 0),
                         UNO + '\nTransición: fundido 0.20s (entrada y salida)')
        self.assertEqual(self._info('fade', 0.40, 1),
                         DOS + '\nTransición: fundido 0.20s (entrada y salida)')

    def test_fade_value_shrinks_with_a_short_clip(self):
        short = [StudioClip(0.0, 0.4, 'clean', 1.0, 'Corto')]
        self.assertEqual(
            self._info('fade', 0.40, 0, short),
            'Corto\n00:00:00:00 → 00:00:00:12\nDuración 0.40s'
            '\nTransición: fundido 0.10s (entrada y salida)')

    def test_hard_keeps_the_old_text(self):
        self.assertEqual(self._info('hard', 0.40, 0), UNO)
        self.assertEqual(self._info('hard', 0.40, 1), DOS)

    def test_transition_shares_the_line_with_effect_and_zoom(self):
        self.assertEqual(
            self._info('crossfade', 0.40, 1, _clips('hype', 1.6)),
            DOS + '\nEfecto: hype · Zoom: 1.60× · Transición: crossfade 0.40s')

    def test_styles_differ_from_hard(self):
        self.assertNotEqual(self._info('hard', 0.40, 1),
                            self._info('crossfade', 0.40, 1))
        self.assertNotEqual(self._info('hard', 0.40, 0),
                            self._info('fade', 0.40, 0))


if __name__ == '__main__':
    unittest.main()
