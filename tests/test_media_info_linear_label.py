"""Tests for fusion-media-info-linear-label (offscreen Qt, real projects).

media.probe already kept the video stream's color_transfer, and
the media list info line built by StudioWindow.open_project named
the colorimetry through _colorimetry_text, but that helper reads
the transfer only for an HDR transfer (PQ or HLG), so it discards
the linear transfer: a BT.709 source and the same content tagged
with a linear transfer ('linear', the linear-light transfer of
compositing/VFX masters and linear color-correction workflows)
read byte-identical there (measured probe: Matroska twins of the
same content differing only in the color transfer tag, with the
range, primaries and matrix forced equal on both twins --
ffprobe color_transfer bt709 vs linear under the same FFV1
codec -- SAME_MEDIA_LINEAR=True; Matroska carries no per-stream
bit rate, so no line names one). The line must name a linear
source as 'lineal', after the colorimetry suffix; any other
source must keep the exact previous line.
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
    from fusion.studio_qt import StudioWindow, _color_transfer_linear_text
except ImportError:
    QApplication = None
    StudioWindow = None
    _color_transfer_linear_text = None


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'FFmpeg required')
class MediaInfoLinearLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _media_line(self, tag, transfer):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / f'src_{tag}.mkv'
            subprocess.run(
                ['ffmpeg', '-hide_banner', '-loglevel', 'error',
                 '-nostdin', '-y', '-f', 'lavfi',
                 '-i', 'testsrc2=size=320x180:rate=24',
                 '-t', '2.0', '-c:v', 'ffv1',
                 '-pix_fmt', 'yuv420p', '-color_range', 'tv',
                 '-color_primaries', 'bt709',
                 '-color_trc', transfer, '-colorspace', 'bt709',
                 str(src)],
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

    def test_bt709_source_keeps_exact_line(self):
        line, info = self._media_line('plain', 'bt709')
        self.assertEqual(info['color_transfer'], 'bt709')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1')

    def test_pq_source_keeps_exact_line(self):
        line, info = self._media_line('pq', 'smpte2084')
        self.assertEqual(info['color_transfer'], 'smpte2084')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · HDR PQ')

    def test_linear_source_labels_lineal(self):
        line, info = self._media_line('linear', 'linear')
        self.assertEqual(info['color_transfer'], 'linear')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · lineal')

    def test_hlg_source_keeps_exact_line(self):
        line, info = self._media_line('hlg', 'arib-std-b67')
        self.assertEqual(info['color_transfer'], 'arib-std-b67')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · HDR HLG')

    def test_linear_line_differs(self):
        base = self._media_line('plain2', 'bt709')[0]
        self.assertNotEqual(base, self._media_line('linearb', 'linear')[0])

    def test_helper_values(self):
        self.assertEqual(_color_transfer_linear_text('linear'), 'lineal')
        self.assertEqual(_color_transfer_linear_text(' linear '), 'lineal')
        self.assertEqual(_color_transfer_linear_text('smpte2084'), '')
        self.assertEqual(_color_transfer_linear_text('arib-std-b67'), '')
        self.assertEqual(_color_transfer_linear_text('bt709'), '')
        self.assertEqual(_color_transfer_linear_text('unknown'), '')
        self.assertEqual(_color_transfer_linear_text(''), '')
        self.assertEqual(_color_transfer_linear_text(None), '')
        self.assertEqual(_color_transfer_linear_text(1), '')
        self.assertEqual(_color_transfer_linear_text(True), '')


if __name__ == '__main__':
    unittest.main()
