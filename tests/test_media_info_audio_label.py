"""Tests for fusion-media-info-audio-label (offscreen Qt, real projects).

probe() already returned whether the source carries an audio stream,
and open_project already branches on it (the source waveform worker
only starts when there is audio), but the media list info line built
by StudioWindow.open_project named only size, duration and frame
rate: a silent source and one with audio of 320x180, 2.0 s and 24 fps
read byte-identical there (measured probe: probe audio False vs
True, SAME_MEDIA=True). The line must name the presence ('con
audio' / 'sin audio'), and a missing or non-bool value must keep the
exact previous text.
"""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from fusion.project import create_project

try:
    from PySide6.QtWidgets import QApplication
    from fusion.studio_qt import StudioWindow, _audio_text
except ImportError:
    QApplication = None
    StudioWindow = None
    _audio_text = None


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'FFmpeg required')
class MediaInfoAudioLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _media_line(self, with_audio):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / ('src_audio.mp4' if with_audio else 'src_silent.mp4')
            cmd = ['ffmpeg', '-hide_banner', '-loglevel', 'error',
                   '-nostdin', '-y', '-f', 'lavfi',
                   '-i', 'testsrc2=size=320x180:rate=24']
            if with_audio:
                cmd += ['-f', 'lavfi', '-i',
                        'sine=frequency=440:sample_rate=44100']
            cmd += ['-t', '2.0', '-c:v', 'mpeg4']
            if with_audio:
                cmd += ['-c:a', 'aac', '-shortest']
            cmd += [str(src)]
            subprocess.run(cmd, check=True)
            folder, _ = create_project(root / 'ws', 'P', str(src),
                                       profile='freefire_short',
                                       platform='youtube')
            win = StudioWindow()
            try:
                win.open_project(folder)
                self.app.processEvents()
                return win.media_list.item(1).text()
            finally:
                win.close()

    def test_source_with_audio_labels_it(self):
        self.assertEqual(self._media_line(True),
                         '◷  320×180 · 2.0s · 24 fps · con audio · mpeg4 · audio aac · mono · 44100 Hz · 70 kbps · video 443 kbps')

    def test_silent_source_labels_it(self):
        self.assertEqual(self._media_line(False),
                         '◷  320×180 · 2.0s · 24 fps · sin audio · mpeg4 · video 443 kbps')

    def test_audio_and_silent_lines_differ(self):
        self.assertNotEqual(self._media_line(True), self._media_line(False))

    def test_helper_bool_values(self):
        self.assertEqual(_audio_text(True), 'con audio')
        self.assertEqual(_audio_text(False), 'sin audio')

    def test_helper_unknown_values_are_empty(self):
        self.assertEqual(_audio_text(None), '')
        self.assertEqual(_audio_text('yes'), '')
        self.assertEqual(_audio_text(1), '')


if __name__ == '__main__':
    unittest.main()
