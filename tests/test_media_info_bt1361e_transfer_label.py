"""Tests for fusion-media-info-bt1361e-transfer-label (offscreen Qt, real projects).

media.probe already kept the video stream's color_transfer, and
the media list info line built by StudioWindow.open_project
named the transfer through _colorimetry_text,
_color_transfer_linear_text, _color_transfer_srgb_text,
_color_transfer_log_text, _color_transfer_logsqrt_text,
_color_transfer_xvycc_text, _color_transfer_bt2020_10_text,
_color_transfer_bt2020_12_text, _color_transfer_bt470m_text
and _color_transfer_bt470bg_text and
_color_transfer_smpte170m_text, but the first helper reads
the transfer only when it is a wide gamut or an HDR one
(PQ/HLG), the second only for a linear one, the third only for
an sRGB one, the fourth only for a logarithmic one, the fifth
only for a log-sqrt one, the sixth only for an xvYCC one, the
seventh only for a BT.2020 10-bit one, the eighth only for a
BT.2020 12-bit one, the ninth only for a BT.470 M one and the
tenth only for a BT.470 BG one, so all ten discard the SMPTE
170M transfer ('smpte240m', the transfer characteristic of
SMPTE 240M, the early HDTV studio standard; ffprobe returns
'smpte240m' as the canonical name of enum 7 and ffmpeg accepts
the same name on input, measured pilot rc=0): a BT.709 source
and the same content tagged with an SMPTE 240M transfer read
byte-identical there (measured probe: Matroska twins of the
same content differing only in the color transfer tag, with
the range, primaries and matrix forced equal on both twins --
ffprobe color_transfer bt709 vs smpte240m under the same FFV1
codec -- SAME_MEDIA_SMPTE240M_TRANSFER=True; Matroska carries
no per-stream bit rate, so no line names one). The line must
name an SMPTE 240M source as 'SMPTE 240M', after the SMPTE 170M
suffix; any other source must keep the exact previous line.
This is the transfer tag, not the primaries
(_color_primaries_smpte240m_text reads 'smpte240m' there)
nor the matrix (_color_space_smpte240m_text reads it in
color_space).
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
    from fusion.studio_qt import StudioWindow, _color_transfer_bt1361e_text, _color_transfer_bt2020_10_text, _color_transfer_bt2020_12_text, _color_transfer_bt470bg_text, _color_transfer_bt470m_text, _color_transfer_smpte170m_text, _color_transfer_smpte240m_text
except ImportError:
    QApplication = None
    StudioWindow = None
    _color_transfer_bt2020_10_text = None
    _color_transfer_bt2020_12_text = None
    _color_transfer_bt470bg_text = None
    _color_transfer_smpte240m_text = None
    _color_transfer_bt1361e_text = None
    _color_transfer_smpte170m_text = None
    _color_transfer_bt470m_text = None


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'FFmpeg required')
class MediaInfoBt1361eTransferLabelTests(unittest.TestCase):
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

    def test_log_source_keeps_exact_line(self):
        line, info = self._media_line('log', 'log')
        self.assertEqual(info['color_transfer'], 'log100')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · logarítmica')

    def test_logsqrt_source_keeps_exact_line(self):
        line, info = self._media_line('logsqrt', 'log_sqrt')
        self.assertEqual(info['color_transfer'], 'log316')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · logarítmica raíz')

    def test_xvycc_source_keeps_exact_line(self):
        line, info = self._media_line('xvycc', 'iec61966-2-4')
        self.assertEqual(info['color_transfer'], 'iec61966-2-4')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · xvYCC')

    def test_bt202010_source_keeps_exact_line(self):
        line, info = self._media_line('bt202010', 'bt2020-10')
        self.assertEqual(info['color_transfer'], 'bt2020-10')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · BT.2020 10 bits')

    def test_bt202012_source_keeps_exact_line(self):
        line, info = self._media_line('bt202012', 'bt2020-12')
        self.assertEqual(info['color_transfer'], 'bt2020-12')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · BT.2020 12 bits')

    def test_bt470m_source_keeps_exact_line(self):
        line, info = self._media_line('bt470m', 'gamma22')
        self.assertEqual(info['color_transfer'], 'bt470m')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · BT.470 M')

    def test_bt470bg_source_keeps_exact_line(self):
        line, info = self._media_line('bt470bg', 'gamma28')
        self.assertEqual(info['color_transfer'], 'bt470bg')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · BT.470 BG')

    def test_smpte170m_source_keeps_exact_line(self):
        line, info = self._media_line('smpte170m', 'smpte170m')
        self.assertEqual(info['color_transfer'], 'smpte170m')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · SMPTE 170M')

    def test_smpte240m_source_labels_it(self):
        line, info = self._media_line('smpte240m', 'smpte240m')
        self.assertEqual(info['color_transfer'], 'smpte240m')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · SMPTE 240M')

    def test_bt1361e_source_labels_it(self):
        line, info = self._media_line('bt1361e', 'bt1361e')
        self.assertEqual(info['color_transfer'], 'bt1361e')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · BT.1361 E')

    def test_smpte240m_line_differs(self):
        base = self._media_line('plain4', 'bt709')[0]
        self.assertNotEqual(base, self._media_line('smpte240mb', 'smpte240m')[0])

    def test_bt1361e_line_differs(self):
        base = self._media_line('plain3', 'bt709')[0]
        self.assertNotEqual(base, self._media_line('bt1361eb', 'bt1361e')[0])

    def test_smpte240m_helper_values(self):
        self.assertEqual(_color_transfer_smpte240m_text('smpte240m'), 'SMPTE 240M')
        self.assertEqual(_color_transfer_smpte240m_text(' smpte240m '), 'SMPTE 240M')
        self.assertEqual(_color_transfer_smpte240m_text('bt1361e'), '')
        self.assertEqual(_color_transfer_smpte240m_text('bt470bg'), '')
        self.assertEqual(_color_transfer_smpte240m_text('bt470m'), '')
        self.assertEqual(_color_transfer_smpte240m_text('smpte170m'), '')
        self.assertEqual(_color_transfer_smpte240m_text('bt2020-12'), '')
        self.assertEqual(_color_transfer_smpte240m_text('bt2020-10'), '')
        self.assertEqual(_color_transfer_smpte240m_text('iec61966-2-4'), '')
        self.assertEqual(_color_transfer_smpte240m_text('iec61966-2-1'), '')
        self.assertEqual(_color_transfer_smpte240m_text('log316'), '')
        self.assertEqual(_color_transfer_smpte240m_text('log100'), '')
        self.assertEqual(_color_transfer_smpte240m_text('smpte2084'), '')
        self.assertEqual(_color_transfer_smpte240m_text('arib-std-b67'), '')
        self.assertEqual(_color_transfer_smpte240m_text('linear'), '')
        self.assertEqual(_color_transfer_smpte240m_text('bt709'), '')
        self.assertEqual(_color_transfer_smpte240m_text('unknown'), '')
        self.assertEqual(_color_transfer_smpte240m_text(''), '')
        self.assertEqual(_color_transfer_smpte240m_text(None), '')
        self.assertEqual(_color_transfer_smpte240m_text(1), '')
        self.assertEqual(_color_transfer_smpte240m_text(True), '')

    def test_bt1361e_helper_values(self):
        self.assertEqual(_color_transfer_bt1361e_text('bt1361e'), 'BT.1361 E')
        self.assertEqual(_color_transfer_bt1361e_text(' bt1361e '), 'BT.1361 E')
        self.assertEqual(_color_transfer_bt1361e_text('smpte240m'), '')
        self.assertEqual(_color_transfer_bt1361e_text('smpte170m'), '')
        self.assertEqual(_color_transfer_bt1361e_text('bt470bg'), '')
        self.assertEqual(_color_transfer_bt1361e_text('bt470m'), '')
        self.assertEqual(_color_transfer_bt1361e_text('bt2020-12'), '')
        self.assertEqual(_color_transfer_bt1361e_text('bt2020-10'), '')
        self.assertEqual(_color_transfer_bt1361e_text('iec61966-2-4'), '')
        self.assertEqual(_color_transfer_bt1361e_text('iec61966-2-1'), '')
        self.assertEqual(_color_transfer_bt1361e_text('log316'), '')
        self.assertEqual(_color_transfer_bt1361e_text('log100'), '')
        self.assertEqual(_color_transfer_bt1361e_text('smpte2084'), '')
        self.assertEqual(_color_transfer_bt1361e_text('arib-std-b67'), '')
        self.assertEqual(_color_transfer_bt1361e_text('linear'), '')
        self.assertEqual(_color_transfer_bt1361e_text('bt709'), '')
        self.assertEqual(_color_transfer_bt1361e_text('unknown'), '')
        self.assertEqual(_color_transfer_bt1361e_text(''), '')
        self.assertEqual(_color_transfer_bt1361e_text(None), '')
        self.assertEqual(_color_transfer_bt1361e_text(1), '')
        self.assertEqual(_color_transfer_bt1361e_text(True), '')

    def test_bt470bg_helper_values(self):
        self.assertEqual(_color_transfer_bt470bg_text('bt470bg'), 'BT.470 BG')
        self.assertEqual(_color_transfer_bt470bg_text(' bt470bg '), 'BT.470 BG')
        self.assertEqual(_color_transfer_bt470bg_text('gamma28'), '')
        self.assertEqual(_color_transfer_bt470bg_text('bt2020-12'), '')
        self.assertEqual(_color_transfer_bt470bg_text('bt2020-10'), '')
        self.assertEqual(_color_transfer_bt470bg_text('bt470m'), '')
        self.assertEqual(_color_transfer_bt470bg_text('iec61966-2-4'), '')
        self.assertEqual(_color_transfer_bt470bg_text('iec61966-2-1'), '')
        self.assertEqual(_color_transfer_bt470bg_text('log316'), '')
        self.assertEqual(_color_transfer_bt470bg_text('log100'), '')
        self.assertEqual(_color_transfer_bt470bg_text('smpte2084'), '')
        self.assertEqual(_color_transfer_bt470bg_text('arib-std-b67'), '')
        self.assertEqual(_color_transfer_bt470bg_text('linear'), '')
        self.assertEqual(_color_transfer_bt470bg_text('bt709'), '')
        self.assertEqual(_color_transfer_bt470bg_text('unknown'), '')
        self.assertEqual(_color_transfer_bt470bg_text(''), '')
        self.assertEqual(_color_transfer_bt470bg_text(None), '')
        self.assertEqual(_color_transfer_bt470bg_text(1), '')
        self.assertEqual(_color_transfer_bt470bg_text(True), '')

    def test_smpte170m_helper_values(self):
        self.assertEqual(_color_transfer_smpte170m_text('smpte170m'), 'SMPTE 170M')
        self.assertEqual(_color_transfer_smpte170m_text(' smpte170m '), 'SMPTE 170M')
        self.assertEqual(_color_transfer_smpte170m_text('smpte240m'), '')
        self.assertEqual(_color_transfer_smpte170m_text('bt470bg'), '')
        self.assertEqual(_color_transfer_smpte170m_text('bt470m'), '')
        self.assertEqual(_color_transfer_smpte170m_text('bt2020-12'), '')
        self.assertEqual(_color_transfer_smpte170m_text('bt2020-10'), '')
        self.assertEqual(_color_transfer_smpte170m_text('iec61966-2-4'), '')
        self.assertEqual(_color_transfer_smpte170m_text('iec61966-2-1'), '')
        self.assertEqual(_color_transfer_smpte170m_text('log316'), '')
        self.assertEqual(_color_transfer_smpte170m_text('log100'), '')
        self.assertEqual(_color_transfer_smpte170m_text('smpte2084'), '')
        self.assertEqual(_color_transfer_smpte170m_text('arib-std-b67'), '')
        self.assertEqual(_color_transfer_smpte170m_text('linear'), '')
        self.assertEqual(_color_transfer_smpte170m_text('bt709'), '')
        self.assertEqual(_color_transfer_smpte170m_text('unknown'), '')
        self.assertEqual(_color_transfer_smpte170m_text(''), '')
        self.assertEqual(_color_transfer_smpte170m_text(None), '')
        self.assertEqual(_color_transfer_smpte170m_text(1), '')
        self.assertEqual(_color_transfer_smpte170m_text(True), '')

if __name__ == '__main__':
    unittest.main()
