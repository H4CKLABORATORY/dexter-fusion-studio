"""Tests for fusion-media-info-color-label (offscreen Qt, real projects).

media.probe did not ask ffprobe for the video stream's color
range, and the media list info line built by
StudioWindow.open_project named only the coded size, duration,
rate, audio presence, codecs, channels, sample rate, bit rates,
rotation and display aspect: an untagged (limited-range) source
and the same source tagged full-range ('pc', so every player
expands its levels to the full 0-255 span) read byte-identical
there (measured probe: stream-copy twins differing only in the
color range tag -- ffprobe color_range unknown vs pc -- probe
dicts byte-identical with no color_range key, SAME_MEDIA=True).
probe() must keep the stream's color_range and the line must
name a full range as 'rango completo', after the aspect suffix;
a limited or untagged source must keep the exact previous line.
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
    from fusion.studio_qt import StudioWindow, _color_range_text
except ImportError:
    QApplication = None
    StudioWindow = None
    _color_range_text = None


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'FFmpeg required')
class MediaInfoColorLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _media_line(self, tag, full_range=False):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / f'src_{tag}.mp4'
            subprocess.run(
                ['ffmpeg', '-hide_banner', '-loglevel', 'error',
                 '-nostdin', '-y', '-f', 'lavfi',
                 '-i', 'testsrc2=size=320x180:rate=24',
                 '-t', '2.0', '-c:v', 'mpeg4', str(src)], check=True)
            if full_range:
                tagged = root / f'src_{tag}_full.mp4'
                subprocess.run(
                    ['ffmpeg', '-hide_banner', '-loglevel', 'error',
                     '-nostdin', '-y', '-i', str(src),
                     '-c', 'copy', '-color_range', 'pc',
                     '-movflags', '+write_colr', str(tagged)],
                    check=True)
                src = tagged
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

    def test_untagged_source_keeps_exact_line(self):
        line, info = self._media_line('plain')
        self.assertEqual(info['color_range'], '')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · mpeg4 · video 443 kbps')

    def test_full_range_source_labels_its_range(self):
        line, info = self._media_line('full', full_range=True)
        self.assertEqual(info['color_range'], 'pc')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · mpeg4 · video 443 kbps · rango completo')

    def test_color_lines_differ(self):
        self.assertNotEqual(self._media_line('plain2')[0],
                            self._media_line('wide', full_range=True)[0])

    def test_helper_values(self):
        self.assertEqual(_color_range_text('pc'), 'rango completo')
        self.assertEqual(_color_range_text('jpeg'), 'rango completo')
        self.assertEqual(_color_range_text(' pc '), 'rango completo')
        self.assertEqual(_color_range_text('tv'), '')
        self.assertEqual(_color_range_text('unknown'), '')
        self.assertEqual(_color_range_text(''), '')
        self.assertEqual(_color_range_text(None), '')
        self.assertEqual(_color_range_text('PC'), '')
        self.assertEqual(_color_range_text(1), '')
        self.assertEqual(_color_range_text(True), '')


if __name__ == '__main__':
    unittest.main()
