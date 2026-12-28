"""Tests for fusion-media-info-aspect-label (offscreen Qt, real projects).

media.probe did not ask ffprobe for the video stream's aspect
ratios, and the media list info line built by
StudioWindow.open_project named only the coded size, duration,
rate, audio presence, codecs, channels, sample rate, bit rates
and rotation: a square-pixel source and the same source stored
anamorphic (SAR 3:4, so every player displays its 320x180 frame
at 4:3, not at the 16:9 its coded size suggests) read
byte-identical there (measured probe: stream-copy twins
differing only in the aspect metadata -- ffprobe SAR/DAR
1:1/16:9 vs 3:4/4:3 -- probe dicts byte-identical with no
display_aspect key, SAME_MEDIA=True). probe() must keep the
display aspect only for an anamorphic source and the line must
name it as 'aspecto N:M', after the rotation suffix; a
square-pixel source must keep the exact previous line.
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
    from fusion.studio_qt import StudioWindow, _aspect_text
except ImportError:
    QApplication = None
    StudioWindow = None
    _aspect_text = None


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'FFmpeg required')
class MediaInfoAspectLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _media_line(self, tag, anamorphic=False):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / f'src_{tag}.mp4'
            subprocess.run(
                ['ffmpeg', '-hide_banner', '-loglevel', 'error',
                 '-nostdin', '-y', '-f', 'lavfi',
                 '-i', 'testsrc2=size=320x180:rate=24',
                 '-t', '2.0', '-c:v', 'mpeg4', str(src)], check=True)
            if anamorphic:
                stretched = root / f'src_{tag}_anam.mp4'
                subprocess.run(
                    ['ffmpeg', '-hide_banner', '-loglevel', 'error',
                     '-nostdin', '-y', '-i', str(src),
                     '-c', 'copy', '-aspect', '4:3', str(stretched)],
                    check=True)
                src = stretched
            folder, _ = create_project(root / 'ws', f'P{tag}', str(src),
                                       profile='freefire_short',
                                       platform='youtube')
            win = StudioWindow()
            try:
                win.open_project(folder)
                self.app.processEvents()
                return win.media_list.item(1).text(), probe(src)
            finally:
                win.close()

    def test_square_pixel_source_keeps_exact_line(self):
        line, info = self._media_line('square')
        self.assertEqual(info['display_aspect'], '')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · mpeg4 · video 443 kbps')

    def test_anamorphic_source_labels_its_aspect(self):
        line, info = self._media_line('anam', anamorphic=True)
        self.assertEqual(info['display_aspect'], '4:3')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · mpeg4 · video 443 kbps · aspecto 4:3')

    def test_aspect_lines_differ(self):
        self.assertNotEqual(self._media_line('plain')[0],
                            self._media_line('wide', anamorphic=True)[0])

    def test_helper_values(self):
        self.assertEqual(_aspect_text('4:3'), 'aspecto 4:3')
        self.assertEqual(_aspect_text('16:9'), 'aspecto 16:9')
        self.assertEqual(_aspect_text(' 4:3 '), 'aspecto 4:3')
        self.assertEqual(_aspect_text(''), '')
        self.assertEqual(_aspect_text(None), '')
        self.assertEqual(_aspect_text('N/A'), '')
        self.assertEqual(_aspect_text('4-3'), '')
        self.assertEqual(_aspect_text('0:3'), '')
        self.assertEqual(_aspect_text('4:0'), '')
        self.assertEqual(_aspect_text('4:3:2'), '')
        self.assertEqual(_aspect_text(43), '')
        self.assertEqual(_aspect_text(True), '')


if __name__ == '__main__':
    unittest.main()
