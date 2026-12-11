"""Tests for fusion-output-cut-style-label (offscreen Qt).

doc.cut_style already flows through save() into the timeline and
the phase-2 plan, and export_plan renders it for real (crossfade
subtracts transition_seconds once per join; fade fades every clip
in/out with its own min(.20, duration/4)), but the inspector
output label built by StudioWindow._refresh named only container,
platform, codec, framing, watermark, narration, subtitles and
their style: hard, crossfade and fade projects read byte-identical
there (measured probe: two 2 s clips render 4.0 s in hard and
~3.6 s in crossfade at 0.40 s, SAME_OUTPUT=True). The label must
mirror the clip-info semantics exactly: crossfade is named with
transition_seconds only when there is more than one clip to join;
fade is named without a duration (its value is per clip, never
transition_seconds); hard or an unknown style keeps the exact
previous text.
"""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import unittest

from fusion.studio_model import StudioClip

try:
    from PySide6.QtWidgets import QApplication
    from fusion.studio_qt import StudioWindow, _cut_style_text
except ImportError:
    QApplication = None
    StudioWindow = None
    _cut_style_text = None


class _FakeDoc:
    def __init__(self, clips, cut_style='hard', transition_seconds=0.25):
        self.clips = clips
        self.layers = {'images': [], 'audio': []}
        self.output_duration = sum(c.duration for c in clips)
        self.project = {'platform': 'youtube'}
        self.caption_style = 'classic'
        self.cut_style = cut_style
        self.transition_seconds = transition_seconds


def _clips(n=2):
    return [StudioClip(float(2 * i), float(2 * i + 2), 'clean', 1.0,
                       f'Clip{i + 1}') for i in range(n)]


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
class OutputCutStyleLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _output_label(self, cut_style='hard', transition_seconds=0.25,
                      n_clips=2):
        win = StudioWindow()
        try:
            win.document = _FakeDoc(_clips(n_clips), cut_style,
                                    transition_seconds)
            win.timeline.selected_index = 0
            win._refresh()
            self.app.processEvents()
            return win.output_label.text()
        finally:
            win.close()

    def test_crossfade_two_clips_labels_the_transition(self):
        self.assertEqual(self._output_label('crossfade', 0.40),
                         'MP4 · YOUTUBE · H.264 · Transición: crossfade 0.40s')

    def test_crossfade_labels_its_own_value(self):
        text = self._output_label('crossfade', 0.80)
        self.assertIn('Transición: crossfade 0.80s', text)
        self.assertNotIn('0.40', text)

    def test_crossfade_one_clip_keeps_exact_old_label(self):
        # No join exists to blend: export_plan renders a single
        # clip exactly as hard, so nothing is named.
        self.assertEqual(self._output_label('crossfade', 0.40, 1),
                         'MP4 · YOUTUBE · H.264')

    def test_fade_labels_without_a_duration(self):
        # transition_seconds is 0.40 on purpose: a fade's value is
        # per clip (min(.20, duration/4)), never transition_seconds.
        text = self._output_label('fade', 0.40)
        self.assertEqual(text, 'MP4 · YOUTUBE · H.264 · Transición: fundido')
        self.assertNotIn('0.40', text)

    def test_fade_one_clip_still_labels(self):
        # Fade applies to every clip, even a lone one.
        self.assertEqual(self._output_label('fade', 0.40, 1),
                         'MP4 · YOUTUBE · H.264 · Transición: fundido')

    def test_hard_keeps_exact_old_label(self):
        self.assertEqual(self._output_label('hard', 0.40),
                         'MP4 · YOUTUBE · H.264')

    def test_unknown_style_keeps_exact_old_label(self):
        self.assertEqual(self._output_label('wipe', 0.40),
                         'MP4 · YOUTUBE · H.264')

    def test_labels_differ(self):
        self.assertNotEqual(self._output_label('hard', 0.40),
                            self._output_label('crossfade', 0.40))
        self.assertNotEqual(self._output_label('hard', 0.40),
                            self._output_label('fade', 0.40))

    def test_helper_values(self):
        self.assertEqual(_cut_style_text('crossfade'), 'crossfade')
        self.assertEqual(_cut_style_text('fade'), 'fade')
        self.assertEqual(_cut_style_text('hard'), '')
        self.assertEqual(_cut_style_text('wipe'), '')
        self.assertEqual(_cut_style_text('Crossfade'), '')
        self.assertEqual(_cut_style_text(None), '')
        self.assertEqual(_cut_style_text(123), '')


if __name__ == '__main__':
    unittest.main()
