"""Tests for fusion-media-info-logsqrt-transfer-label (offscreen Qt, real projects).

media.probe already kept the video stream's color_transfer, and
the media list info line built by StudioWindow.open_project
named the transfer through _colorimetry_text,
_color_transfer_linear_text and _color_transfer_srgb_text, but
the first helper reads the transfer only when it is a wide
gamut or an HDR one (PQ/HLG), the second only for a linear one
and the third only for an sRGB one, so all three discard the
logarithmic transfer ('log100', the tag ffprobe reports for
the 'log' transfer an encoder is asked for: the log curve
color-grading masters and camera/VFX log workflows carry): a
BT.709 source and the same content tagged with a logarithmic
transfer read byte-identical there (measured probe: Matroska
twins of the same content differing only in the color
transfer tag, with the range, primaries and matrix forced
equal on both twins -- ffprobe color_transfer bt709 vs log100
under the same FFV1 codec -- SAME_MEDIA_LOG_TRANSFER=True;
Matroska carries no per-stream bit rate, so no line names
one). The line must name a logarithmic source as
'logarítmica', after the sRGB suffix; any other source must
keep the exact previous line. Sister gap measured the same
day: a log-sqrt source ('log316', the tag ffprobe reports
for the 'log_sqrt' transfer an encoder is asked for) also
read byte-identical to BT.709
(SAME_MEDIA_LOG_SQRT_TRANSFER=True); the line must name it
'logarítmica raíz', after the logarithmic suffix.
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
    from fusion.studio_qt import StudioWindow, _color_transfer_log_text, _color_transfer_logsqrt_text
except ImportError:
    QApplication = None
    StudioWindow = None
    _color_transfer_log_text = None
    _color_transfer_logsqrt_text = None


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'FFmpeg required')
class MediaInfoLogSqrtTransferLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _media_line(self, tag, trc):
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
                 '-color_trc', trc, '-colorspace', 'bt709',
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

    def test_hlg_source_keeps_exact_line(self):
        line, info = self._media_line('hlg', 'arib-std-b67')
        self.assertEqual(info['color_transfer'], 'arib-std-b67')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · HDR HLG')

    def test_linear_source_keeps_exact_line(self):
        line, info = self._media_line('linear', 'linear')
        self.assertEqual(info['color_transfer'], 'linear')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · lineal')

    def test_srgb_source_keeps_exact_line(self):
        line, info = self._media_line('srgb', 'iec61966-2-1')
        self.assertEqual(info['color_transfer'], 'iec61966-2-1')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · sRGB')

    def test_log_source_labels_it(self):
        line, info = self._media_line('log', 'log')
        self.assertEqual(info['color_transfer'], 'log100')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · logarítmica')

    def test_log_source_keeps_exact_line(self):
        line, info = self._media_line('logkeep', 'log')
        self.assertEqual(info['color_transfer'], 'log100')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · logarítmica')

    def test_logsqrt_source_labels_it(self):
        line, info = self._media_line('logsqrt', 'log_sqrt')
        self.assertEqual(info['color_transfer'], 'log316')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · logarítmica raíz')

    def test_logsqrt_line_differs(self):
        base = self._media_line('plain3', 'bt709')[0]
        self.assertNotEqual(base, self._media_line('logsqrtb', 'log_sqrt')[0])

    def test_logsqrt_helper_values(self):
        self.assertEqual(_color_transfer_logsqrt_text('log316'), 'logarítmica raíz')
        self.assertEqual(_color_transfer_logsqrt_text(' log316 '), 'logarítmica raíz')
        self.assertEqual(_color_transfer_logsqrt_text('log_sqrt'), '')
        self.assertEqual(_color_transfer_logsqrt_text('log100'), '')
        self.assertEqual(_color_transfer_logsqrt_text('smpte2084'), '')
        self.assertEqual(_color_transfer_logsqrt_text('arib-std-b67'), '')
        self.assertEqual(_color_transfer_logsqrt_text('linear'), '')
        self.assertEqual(_color_transfer_logsqrt_text('iec61966-2-1'), '')
        self.assertEqual(_color_transfer_logsqrt_text('bt709'), '')
        self.assertEqual(_color_transfer_logsqrt_text('unknown'), '')
        self.assertEqual(_color_transfer_logsqrt_text(''), '')
        self.assertEqual(_color_transfer_logsqrt_text(None), '')
        self.assertEqual(_color_transfer_logsqrt_text(1), '')
        self.assertEqual(_color_transfer_logsqrt_text(True), '')

    def test_log_line_differs(self):
        base = self._media_line('plain2', 'bt709')[0]
        self.assertNotEqual(base, self._media_line('logb', 'log')[0])

    def test_helper_values(self):
        self.assertEqual(_color_transfer_log_text('log100'), 'logarítmica')
        self.assertEqual(_color_transfer_log_text(' log100 '), 'logarítmica')
        self.assertEqual(_color_transfer_log_text('log'), '')
        self.assertEqual(_color_transfer_log_text('log316'), '')
        self.assertEqual(_color_transfer_log_text('smpte2084'), '')
        self.assertEqual(_color_transfer_log_text('arib-std-b67'), '')
        self.assertEqual(_color_transfer_log_text('linear'), '')
        self.assertEqual(_color_transfer_log_text('iec61966-2-1'), '')
        self.assertEqual(_color_transfer_log_text('bt709'), '')
        self.assertEqual(_color_transfer_log_text('unknown'), '')
        self.assertEqual(_color_transfer_log_text(''), '')
        self.assertEqual(_color_transfer_log_text(None), '')
        self.assertEqual(_color_transfer_log_text(1), '')
        self.assertEqual(_color_transfer_log_text(True), '')

if __name__ == '__main__':
    unittest.main()
