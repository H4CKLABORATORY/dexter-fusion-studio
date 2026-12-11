"""Tests for fusion-media-info-fps-label (offscreen Qt, real projects).

probe() already returned the source's avg_frame_rate, but the media
list info line built by StudioWindow.open_project named only size
and duration: two sources of 320x180 and 2.0 s at 24 and 60 fps read
byte-identical there (measured probe: probe fps '24/1' vs '60/1',
SAME_MEDIA=True). The line must name the source rate -- integral
rates as integers, fractional rates (NTSC 30000/1001) with two
decimals -- and an unknown rate must keep the exact previous line.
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
    from fusion.studio_qt import StudioWindow, _fps_text
except ImportError:
    QApplication = None
    StudioWindow = None
    _fps_text = None


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'FFmpeg required')
class MediaInfoFpsLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _media_line(self, rate):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / f'src{rate}.mp4'
            subprocess.run([
                'ffmpeg', '-hide_banner', '-loglevel', 'error',
                '-nostdin', '-y', '-f', 'lavfi',
                '-i', f'testsrc2=size=320x180:rate={rate}',
                '-t', '2.0', '-c:v', 'mpeg4', str(src)], check=True)
            folder, _ = create_project(root / 'ws', f'P{rate}', str(src),
                                       profile='freefire_short',
                                       platform='youtube')
            win = StudioWindow()
            try:
                win.open_project(folder)
                self.app.processEvents()
                return win.media_list.item(1).text()
            finally:
                win.close()

    def test_24fps_source_labels_its_rate(self):
        self.assertEqual(self._media_line(24),
                         '◷  320×180 · 2.0s · 24 fps · sin audio · mpeg4 · video 443 kbps')

    def test_60fps_source_labels_its_rate(self):
        self.assertEqual(self._media_line(60),
                         '◷  320×180 · 2.0s · 60 fps · sin audio · mpeg4 · video 453 kbps')

    def test_24_and_60_lines_differ(self):
        self.assertNotEqual(self._media_line(24), self._media_line(60))

    def test_helper_integral_rates(self):
        self.assertEqual(_fps_text('24/1'), '24 fps')
        self.assertEqual(_fps_text('60/1'), '60 fps')
        self.assertEqual(_fps_text('25'), '25 fps')

    def test_helper_fractional_ntsc_rate(self):
        self.assertEqual(_fps_text('30000/1001'), '29.97 fps')

    def test_helper_unknown_rates_are_empty(self):
        self.assertEqual(_fps_text('0/0'), '')
        self.assertEqual(_fps_text(''), '')
        self.assertEqual(_fps_text(None), '')
        self.assertEqual(_fps_text('garbage'), '')


if __name__ == '__main__':
    unittest.main()
