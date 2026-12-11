"""Tests for fusion-media-info-fcc-matrix-label (offscreen Qt, real projects).

media.probe already kept the video stream's color_space, and the
media list info line built by StudioWindow.open_project named the
color space through _color_space_text, _color_space_ictcp_text,
_color_space_ycgco_text, _color_space_bt601_text and
_color_space_smpte240m_text, but the first helper reads the
matrix only when it is a BT.2020 one, the second only for ICtCp,
the third only for YCgCo, the fourth only for BT.601 and the
fifth only for SMPTE 240M, so all five discard the FCC matrix
('fcc', the matrix coefficients of the FCC 73.682 primaries, the
1953 NTSC broadcast standard of the United States Federal
Communications Commission, that early color television masters
and archived broadcast transfers tagged with that label carry):
a BT.709 source and the same content tagged with an FCC matrix
read byte-identical there (measured probe: Matroska twins of
the same content differing only in the color space tag, with
the range, primaries and transfer forced equal on both twins --
ffprobe color_space bt709 vs fcc under the same FFV1 codec --
SAME_MEDIA_FCC_MATRIX=True; Matroska carries no per-stream bit
rate, so no line names one). The line must name an FCC source
as 'FCC', after the SMPTE 240M matrix suffix; any other source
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
    from fusion.studio_qt import StudioWindow, _color_space_fcc_text
except ImportError:
    QApplication = None
    StudioWindow = None
    _color_space_fcc_text = None


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'FFmpeg required')
class MediaInfoFccMatrixLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _media_line(self, tag, space):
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
                 '-color_trc', 'bt709', '-colorspace', space,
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
        self.assertEqual(info['color_space'], 'bt709')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1')

    def test_bt2020nc_source_keeps_exact_line(self):
        line, info = self._media_line('nc', 'bt2020nc')
        self.assertEqual(info['color_space'], 'bt2020nc')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · BT.2020 NC')

    def test_ycgco_source_keeps_exact_line(self):
        line, info = self._media_line('ycgco', 'smpte2085')
        self.assertEqual(info['color_space'], 'smpte2085')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · YCgCo')

    def test_bt601_source_keeps_exact_line(self):
        line, info = self._media_line('bt601', 'smpte170m')
        self.assertEqual(info['color_space'], 'smpte170m')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · BT.601')

    def test_smpte240m_source_keeps_exact_line(self):
        line, info = self._media_line('s240', 'smpte240m')
        self.assertEqual(info['color_space'], 'smpte240m')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · SMPTE 240M')

    def test_fcc_source_labels_fcc(self):
        line, info = self._media_line('fcc', 'fcc')
        self.assertEqual(info['color_space'], 'fcc')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · FCC')

    def test_fcc_line_differs(self):
        base = self._media_line('plain2', 'bt709')[0]
        self.assertNotEqual(base, self._media_line('fccb', 'fcc')[0])

    def test_helper_values(self):
        self.assertEqual(_color_space_fcc_text('fcc'), 'FCC')
        self.assertEqual(_color_space_fcc_text(' fcc '), 'FCC')
        self.assertEqual(_color_space_fcc_text('bt2020nc'), '')
        self.assertEqual(_color_space_fcc_text('bt2020c'), '')
        self.assertEqual(_color_space_fcc_text('ictcp'), '')
        self.assertEqual(_color_space_fcc_text('smpte2085'), '')
        self.assertEqual(_color_space_fcc_text('smpte170m'), '')
        self.assertEqual(_color_space_fcc_text('smpte240m'), '')
        self.assertEqual(_color_space_fcc_text('bt709'), '')
        self.assertEqual(_color_space_fcc_text('unknown'), '')
        self.assertEqual(_color_space_fcc_text(''), '')
        self.assertEqual(_color_space_fcc_text(None), '')
        self.assertEqual(_color_space_fcc_text(1), '')
        self.assertEqual(_color_space_fcc_text(True), '')


if __name__ == '__main__':
    unittest.main()
