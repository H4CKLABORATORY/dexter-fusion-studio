"""Tests for fusion-output-effects-label (offscreen Qt).

Each clip's effect already flows through save() into the timeline
and the phase-2 plan as clip_effects, and export_plan renders every
clip with its own EFFECTS filter, but the inspector output label
built by StudioWindow._refresh named only container, platform,
codec, framing, watermark, narration, subtitles, their style and
the cut style: a project with every clip in 'clean' and one with
every clip in 'hype' read byte-identical there (measured probe:
same source, two 2 s clips, the frame at 1.0 s differs in
thousands of bytes between the two exports, SAME_OUTPUT=True).
The label must name the effect only when it describes the whole
render exactly: every clip shares one effect and it is not the
default 'clean'. A mixed project has no single effect to name --
the clip info already names each clip's own effect -- and a
clean, unknown or non-string effect keeps the exact previous
text.
"""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import unittest

from fusion.studio_model import StudioClip

try:
    from PySide6.QtWidgets import QApplication
    from fusion.studio_qt import StudioWindow, _effects_text
except ImportError:
    QApplication = None
    StudioWindow = None
    _effects_text = None


class _FakeDoc:
    def __init__(self, clips):
        self.clips = clips
        self.layers = {'images': [], 'audio': []}
        self.output_duration = sum(c.duration for c in clips)
        self.project = {'platform': 'youtube'}
        self.caption_style = 'classic'
        self.cut_style = 'hard'
        self.transition_seconds = 0.25


def _clips(effects):
    return [StudioClip(float(2 * i), float(2 * i + 2), e, 1.0,
                       f'Clip{i + 1}') for i, e in enumerate(effects)]


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
class OutputEffectsLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _output_label(self, effects):
        win = StudioWindow()
        try:
            win.document = _FakeDoc(_clips(effects))
            win.timeline.selected_index = 0
            win._refresh()
            self.app.processEvents()
            return win.output_label.text()
        finally:
            win.close()

    def test_uniform_hype_labels_the_effect(self):
        self.assertEqual(self._output_label(['hype', 'hype']),
                         'MP4 · YOUTUBE · H.264 · Efecto: hype')

    def test_uniform_single_clip_labels_the_effect(self):
        self.assertEqual(self._output_label(['cinematic']),
                         'MP4 · YOUTUBE · H.264 · Efecto: cinematic')

    def test_uniform_none_labels_the_effect(self):
        # 'none' is a real EFFECTS entry (filter 'null', the
        # original picture): not naming it would read as 'clean',
        # whose eq filter does change the frame.
        self.assertEqual(self._output_label(['none', 'none']),
                         'MP4 · YOUTUBE · H.264 · Efecto: none')

    def test_clean_keeps_exact_old_label(self):
        self.assertEqual(self._output_label(['clean', 'clean']),
                         'MP4 · YOUTUBE · H.264')

    def test_mixed_effects_keep_exact_old_label(self):
        # No single effect describes the render; the clip info
        # already names the selected clip's own effect.
        self.assertEqual(self._output_label(['hype', 'clean']),
                         'MP4 · YOUTUBE · H.264')
        self.assertEqual(self._output_label(['hype', 'retro']),
                         'MP4 · YOUTUBE · H.264')

    def test_unknown_effect_keeps_exact_old_label(self):
        self.assertEqual(self._output_label(['bogus', 'bogus']),
                         'MP4 · YOUTUBE · H.264')

    def test_labels_differ(self):
        self.assertNotEqual(self._output_label(['clean', 'clean']),
                            self._output_label(['hype', 'hype']))

    def test_helper_values(self):
        self.assertEqual(_effects_text(['hype', 'hype']), 'hype')
        self.assertEqual(_effects_text(['neon']), 'neon')
        self.assertEqual(_effects_text(['clean']), '')
        self.assertEqual(_effects_text(['clean', 'clean']), '')
        self.assertEqual(_effects_text(['hype', 'clean']), '')
        self.assertEqual(_effects_text(['hype', 'retro']), '')
        self.assertEqual(_effects_text(['bogus', 'bogus']), '')
        self.assertEqual(_effects_text(['Hype', 'Hype']), '')
        self.assertEqual(_effects_text([123, 123]), '')
        self.assertEqual(_effects_text([]), '')
        self.assertEqual(_effects_text(None), '')
        self.assertEqual(_effects_text('hype'), '')


if __name__ == '__main__':
    unittest.main()
