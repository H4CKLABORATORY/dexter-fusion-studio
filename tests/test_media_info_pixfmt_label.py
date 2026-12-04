"""Tests for fusion-media-info-pixfmt-label (offscreen Qt, real projects).

media.probe did not ask ffprobe for the video stream's pixel
format, and the media list info line built by
StudioWindow.open_project named only the coded size, duration,
rate, audio presence, codecs, channels, sample rate, bit rates,
rotation, display aspect, color range, colorimetry and color
space: an 8-bit source and the same content encoded at 10 bits
per component ('yuv420p10le', the depth HDR and high-quality
masters are delivered in) read byte-identical there (measured
probe: Matroska twins of the same content differing only in the
encoded pixel format -- ffprobe pix_fmt yuv420p vs yuv420p10le --
probe dicts with no pix_fmt key at all, SAME_MEDIA=True;
Matroska carries no per-stream bit rate, so neither line names
one). probe() must keep the stream's pix_fmt and the line must
name a depth over 8 bits as '10 bits', after the color space
suffix; an 8-bit source must keep the exact previous line.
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
    from fusion.studio_qt import StudioWindow, _pix_fmt_text
except ImportError:
    QApplication = None
    StudioWindow = None
    _pix_fmt_text = None


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'FFmpeg required')
class MediaInfoPixFmtLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _media_line(self, tag, pix_fmt):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / f'src_{tag}.mkv'
            subprocess.run(
                ['ffmpeg', '-hide_banner', '-loglevel', 'error',
                 '-nostdin', '-y', '-f', 'lavfi',
                 '-i', 'testsrc2=size=320x180:rate=24',
                 '-t', '2.0', '-c:v', 'libx264', '-preset',
                 'ultrafast', '-pix_fmt', pix_fmt, str(src)],
                check=True)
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

    def test_8bit_source_keeps_exact_line(self):
        line, info = self._media_line('plain', 'yuv420p')
        self.assertEqual(info['pix_fmt'], 'yuv420p')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · h264')

    def test_10bit_source_labels_its_depth(self):
        line, info = self._media_line('wide', 'yuv420p10le')
        self.assertEqual(info['pix_fmt'], 'yuv420p10le')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · h264 · 10 bits')

    def test_10bit_422_source_labels_its_depth(self):
        line, info = self._media_line('wide422', 'yuv422p10le')
        self.assertEqual(info['pix_fmt'], 'yuv422p10le')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · h264 · 10 bits'
                         ' · 4:2:2')

    def test_pixfmt_lines_differ(self):
        self.assertNotEqual(
            self._media_line('plain2', 'yuv420p')[0],
            self._media_line('wide2', 'yuv420p10le')[0])

    def test_helper_values(self):
        self.assertEqual(_pix_fmt_text('yuv420p10le'), '10 bits')
        self.assertEqual(_pix_fmt_text('yuv422p12le'), '12 bits')
        self.assertEqual(_pix_fmt_text('yuv444p16le'), '16 bits')
        self.assertEqual(_pix_fmt_text('yuv420p9le'), '9 bits')
        self.assertEqual(_pix_fmt_text('gray10le'), '10 bits')
        self.assertEqual(_pix_fmt_text('p010le'), '10 bits')
        self.assertEqual(_pix_fmt_text(' yuv420p10le '), '10 bits')
        self.assertEqual(_pix_fmt_text('yuv420p'), '')
        self.assertEqual(_pix_fmt_text('yuvj420p'), '')
        self.assertEqual(_pix_fmt_text('nv12'), '')
        self.assertEqual(_pix_fmt_text('rgb24'), '')
        self.assertEqual(_pix_fmt_text('unknown'), '')
        self.assertEqual(_pix_fmt_text(''), '')
        self.assertEqual(_pix_fmt_text(None), '')
        self.assertEqual(_pix_fmt_text(10), '')
        self.assertEqual(_pix_fmt_text(True), '')


if __name__ == '__main__':
    unittest.main()
