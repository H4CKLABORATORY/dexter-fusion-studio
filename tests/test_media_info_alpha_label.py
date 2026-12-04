"""Tests for fusion-media-info-alpha-label (offscreen Qt, real projects).

media.probe already kept the video stream's pix_fmt, and the
media list info line built by StudioWindow.open_project named
its depth through _pix_fmt_text, but that helper discards the
alpha component of the format name, and the line named only
the coded size, duration, rate, audio presence, codecs,
channels, sample rate, bit rates, rotation, display aspect,
color range, colorimetry, color space, pixel format depth
and scan: an opaque source and the same content encoded with
an alpha plane (overlays and lower thirds, which a render
must composite instead of flattening) read byte-identical
there (measured probe: Matroska twins of the same content
differing only in the coded pixel format -- ffprobe pix_fmt
yuv420p vs yuva420p under the same FFV1 codec --
SAME_MEDIA=True; Matroska carries no per-stream bit rate, so
neither line names one). The line must name an alpha plane as
'con alfa', after the field order suffix; an opaque source
must keep the exact previous line.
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
    from fusion.studio_qt import StudioWindow, _pix_fmt_alpha_text
except ImportError:
    QApplication = None
    StudioWindow = None
    _pix_fmt_alpha_text = None


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'FFmpeg required')
class MediaInfoAlphaLabelTests(unittest.TestCase):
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
                 '-t', '2.0', '-c:v', 'ffv1',
                 '-pix_fmt', pix_fmt, str(src)], check=True)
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

    def test_opaque_source_keeps_exact_line(self):
        line, info = self._media_line('plain', 'yuv420p')
        self.assertEqual(info['pix_fmt'], 'yuv420p')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1')

    def test_alpha_source_labels_its_plane(self):
        line, info = self._media_line('alpha', 'yuva420p')
        self.assertEqual(info['pix_fmt'], 'yuva420p')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · con alfa')

    def test_alpha_lines_differ(self):
        self.assertNotEqual(
            self._media_line('plain2', 'yuv420p')[0],
            self._media_line('alpha2', 'yuva420p')[0])

    def test_helper_values(self):
        self.assertEqual(_pix_fmt_alpha_text('yuva420p'), 'con alfa')
        self.assertEqual(_pix_fmt_alpha_text('yuva444p10le'), 'con alfa')
        self.assertEqual(_pix_fmt_alpha_text('ya8'), 'con alfa')
        self.assertEqual(_pix_fmt_alpha_text('ya16le'), 'con alfa')
        self.assertEqual(_pix_fmt_alpha_text('gbrap'), 'con alfa')
        self.assertEqual(_pix_fmt_alpha_text('ayuv'), 'con alfa')
        self.assertEqual(_pix_fmt_alpha_text('rgba'), 'con alfa')
        self.assertEqual(_pix_fmt_alpha_text('bgra64le'), 'con alfa')
        self.assertEqual(_pix_fmt_alpha_text(' yuva420p '), 'con alfa')
        self.assertEqual(_pix_fmt_alpha_text('yuv420p'), '')
        self.assertEqual(_pix_fmt_alpha_text('yuv420p10le'), '')
        self.assertEqual(_pix_fmt_alpha_text('yuvj420p'), '')
        self.assertEqual(_pix_fmt_alpha_text('gray'), '')
        self.assertEqual(_pix_fmt_alpha_text(''), '')
        self.assertEqual(_pix_fmt_alpha_text(None), '')
        self.assertEqual(_pix_fmt_alpha_text(1), '')
        self.assertEqual(_pix_fmt_alpha_text(True), '')


if __name__ == '__main__':
    unittest.main()
