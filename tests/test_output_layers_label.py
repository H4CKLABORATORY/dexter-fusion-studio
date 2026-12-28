"""Tests for fusion-output-layers-label (offscreen Qt).

StudioDocument.layers already flows through save() into the
timeline and the phase-2 plan, and export_plan composes it for
real (compose_layers: each V2 image overlaid on the frames in
its span, each A3 music track mixed into the audio), but the
inspector output label built by StudioWindow._refresh named
only container, platform, codec, framing, watermark, narration,
subtitles, their style, the cut style, the effect and the zoom:
a project with no layers and one with an image and a music
track read byte-identical there (measured probe: same source,
two 2 s clips, plan layers 0/0 vs 1/1, the frame at 1.0 s
differs in thousands of bytes and the mean volume differs by
several dB between the two exports, SAME_OUTPUT=True). The
label must name the layers that are really there, with the
house track names (V2 images, A3 music); a project with no
layers -- or a malformed layers value -- keeps the exact
previous text (the layer list already names each layer).
"""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import unittest

from fusion.studio_model import StudioClip

try:
    from PySide6.QtWidgets import QApplication
    from fusion.studio_qt import StudioWindow, _layers_text
except ImportError:
    QApplication = None
    StudioWindow = None
    _layers_text = None


class _FakeDoc:
    def __init__(self, layers):
        self.clips = [StudioClip(0.0, 2.0, 'clean', 1.0, 'Clip1'),
                      StudioClip(2.0, 4.0, 'clean', 1.0, 'Clip2')]
        self.layers = layers
        self.output_duration = sum(c.duration for c in self.clips)
        self.project = {'platform': 'youtube'}
        self.caption_style = 'classic'
        self.cut_style = 'hard'
        self.transition_seconds = 0.25


def _layers(images=0, audio=0):
    # Realistic validated entries: _refresh_layers reads path,
    # start and end (images) / duration (audio) directly.
    return {'images': [{'path': f'img{i}.png', 'start': 0, 'end': 4}
                        for i in range(images)],
            'audio': [{'path': f'mus{i}.wav', 'start': 0, 'duration': 4}
                      for i in range(audio)]}


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
class OutputLayersLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _output_label(self, layers):
        win = StudioWindow()
        try:
            win.document = _FakeDoc(layers)
            win.timeline.selected_index = 0
            win._refresh()
            self.app.processEvents()
            return win.output_label.text()
        finally:
            win.close()

    def test_no_layers_keeps_exact_old_label(self):
        self.assertEqual(self._output_label(_layers()),
                         'MP4 · YOUTUBE · H.264')

    def test_images_only_labels_v2_count(self):
        self.assertEqual(self._output_label(_layers(images=1)),
                         'MP4 · YOUTUBE · H.264 · Capas: V2: 1')
        self.assertEqual(self._output_label(_layers(images=3)),
                         'MP4 · YOUTUBE · H.264 · Capas: V2: 3')

    def test_audio_only_labels_a3_count(self):
        self.assertEqual(self._output_label(_layers(audio=1)),
                         'MP4 · YOUTUBE · H.264 · Capas: A3: 1')
        self.assertEqual(self._output_label(_layers(audio=2)),
                         'MP4 · YOUTUBE · H.264 · Capas: A3: 2')

    def test_both_kinds_label_both_counts(self):
        self.assertEqual(self._output_label(_layers(images=1, audio=1)),
                         'MP4 · YOUTUBE · H.264 · Capas: V2: 1 · A3: 1')
        self.assertEqual(self._output_label(_layers(images=2, audio=3)),
                         'MP4 · YOUTUBE · H.264 · Capas: V2: 2 · A3: 3')

    def test_labels_differ(self):
        self.assertNotEqual(self._output_label(_layers()),
                            self._output_label(_layers(images=1, audio=1)))

    def test_helper_values(self):
        self.assertEqual(_layers_text(_layers()), '')
        self.assertEqual(_layers_text(_layers(images=1)), 'V2: 1')
        self.assertEqual(_layers_text(_layers(audio=2)), 'A3: 2')
        self.assertEqual(_layers_text(_layers(images=1, audio=1)),
                         'V2: 1 · A3: 1')
        self.assertEqual(_layers_text({}), '')
        self.assertEqual(_layers_text(None), '')
        self.assertEqual(_layers_text([]), '')
        self.assertEqual(_layers_text('layers'), '')
        self.assertEqual(_layers_text({'images': 'x.png'}), '')
        self.assertEqual(_layers_text({'images': None, 'audio': None}), '')
        self.assertEqual(_layers_text({'audio': [{'path': 'm.wav'}]}),
                         'A3: 1')


if __name__ == '__main__':
    unittest.main()
