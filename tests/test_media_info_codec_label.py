"""Tests for fusion-media-info-codec-label (offscreen Qt, real projects).

media.probe already asked ffprobe for the video stream's
codec_name but dropped it, and the media list info line built by
StudioWindow.open_project named only size, duration, frame rate
and audio presence: two sources of 320x180, 2.0 s and 24 fps
encoded as MPEG-4 part 2 and as H.264 read byte-identical there
(measured probe: ffprobe codec_name 'mpeg4' vs 'h264', probe
dicts byte-identical with no codec key, SAME_MEDIA=True).
probe() must keep the codec and the line must name it; a missing,
empty or non-string codec must keep the exact previous line.
"""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from fusion.media import probe
from fusion.project import create_project

try:
    from PySide6.QtWidgets import QApplication
    from fusion.studio_qt import StudioWindow, _codec_text
except ImportError:
    QApplication = None
    StudioWindow = None
    _codec_text = None


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'FFmpeg required')
class MediaInfoCodecLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _media_line(self, encoder):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / f'src_{encoder}.mp4'
            subprocess.run([
                'ffmpeg', '-hide_banner', '-loglevel', 'error',
                '-nostdin', '-y', '-f', 'lavfi',
                '-i', 'testsrc2=size=320x180:rate=24',
                '-t', '2.0', '-c:v', encoder, str(src)], check=True)
            folder, _ = create_project(root / 'ws', f'P{encoder}', str(src),
                                       profile='freefire_short',
                                       platform='youtube')
            win = StudioWindow()
            try:
                win.open_project(folder)
                self.app.processEvents()
                return win.media_list.item(1).text(), probe(src)
            finally:
                win.close()

    def test_mpeg4_source_labels_its_codec(self):
        line, info = self._media_line('mpeg4')
        self.assertEqual(info['codec'], 'mpeg4')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · mpeg4 · video 443 kbps')

    def test_h264_source_labels_its_codec(self):
        line, info = self._media_line('libx264')
        self.assertEqual(info['codec'], 'h264')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · h264 · video 226 kbps')

    def test_codec_lines_differ(self):
        self.assertNotEqual(self._media_line('mpeg4')[0],
                            self._media_line('libx264')[0])

    def test_helper_values(self):
        self.assertEqual(_codec_text('h264'), 'h264')
        self.assertEqual(_codec_text('mpeg4'), 'mpeg4')
        self.assertEqual(_codec_text(' hevc '), 'hevc')
        self.assertEqual(_codec_text(None), '')
        self.assertEqual(_codec_text(''), '')
        self.assertEqual(_codec_text('   '), '')
        self.assertEqual(_codec_text(123), '')


if __name__ == '__main__':
    unittest.main()
