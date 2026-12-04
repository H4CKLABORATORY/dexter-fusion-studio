"""Tests for fusion-media-info-ebu3213-label (offscreen Qt, real projects).

media.probe already kept the video stream's color_primaries, and
the media list info line built by StudioWindow.open_project named
the colorimetry through _colorimetry_text, the P3 gamut through
_color_primaries_p3_text, the XYZ primaries through
_color_primaries_xyz_text, the film primaries through
_color_primaries_film_text, the NTSC primaries through
_color_primaries_ntsc_text, the PAL primaries through
_color_primaries_pal_text, the BT.470 M primaries through
_color_primaries_bt470m_text and the SMPTE 240M primaries through
_color_primaries_smpte240m_text, but the first helper reads the
primaries only for a BT.2020 gamut or an HDR transfer, the
second only for P3, the third only for XYZ, the fourth only
for film, the fifth only for NTSC, the sixth only for PAL, the
seventh only for BT.470 M and the eighth only for SMPTE 240M,
so all of them discard the EBU Tech 3213 primaries: a BT.709
source and the same content tagged with EBU Tech 3213
primaries ('ebu3213', the primaries of the EBU Tech 3213
standard, which ffprobe also reports under the alias
'jedec-p22', the same numeric value, that classic European
broadcasts and masters and archived transfers tagged with
that label carry) read byte-identical there (measured probe:
Matroska twins of the same content differing only in the
color primaries tag, with the range, transfer and matrix
forced equal on both twins -- ffprobe color_primaries bt709
vs ebu3213 under the same FFV1 codec --
SAME_MEDIA_EBU3213=True; Matroska carries no per-stream bit
rate, so no line names one). The line must name an EBU Tech
3213 source as 'EBU 3213', after the SMPTE 240M suffix; any
other source must keep the exact previous line.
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
    from fusion.studio_qt import StudioWindow, _color_primaries_ebu3213_text
except ImportError:
    QApplication = None
    StudioWindow = None
    _color_primaries_ebu3213_text = None


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'FFmpeg required')
class MediaInfoEbu3213LabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _media_line(self, tag, primaries):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / f'src_{tag}.mkv'
            subprocess.run(
                ['ffmpeg', '-hide_banner', '-loglevel', 'error',
                 '-nostdin', '-y', '-f', 'lavfi',
                 '-i', 'testsrc2=size=320x180:rate=24',
                 '-t', '2.0', '-c:v', 'ffv1',
                 '-pix_fmt', 'yuv420p', '-color_range', 'tv',
                 '-color_primaries', primaries,
                 '-color_trc', 'bt709', '-colorspace', 'bt709',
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
        self.assertEqual(info['color_primaries'], 'bt709')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1')

    def test_smpte240m_source_keeps_exact_line(self):
        line, info = self._media_line('smpte240m', 'smpte240m')
        self.assertEqual(info['color_primaries'], 'smpte240m')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · SMPTE 240M')

    def test_ebu3213_source_labels_ebu3213(self):
        line, info = self._media_line('ebu3213', 'ebu3213')
        self.assertEqual(info['color_primaries'], 'ebu3213')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · EBU 3213')

    def test_ntsc_source_keeps_exact_line(self):
        line, info = self._media_line('ntsc', 'smpte170m')
        self.assertEqual(info['color_primaries'], 'smpte170m')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · NTSC')

    def test_ebu3213_line_differs(self):
        base = self._media_line('plain2', 'bt709')[0]
        self.assertNotEqual(base, self._media_line('ebu3213b', 'ebu3213')[0])

    def test_helper_values(self):
        self.assertEqual(_color_primaries_ebu3213_text('ebu3213'), 'EBU 3213')
        self.assertEqual(_color_primaries_ebu3213_text(' ebu3213 '), 'EBU 3213')
        self.assertEqual(_color_primaries_ebu3213_text('smpte240m'), '')
        self.assertEqual(_color_primaries_ebu3213_text('bt470m'), '')
        self.assertEqual(_color_primaries_ebu3213_text('bt470bg'), '')
        self.assertEqual(_color_primaries_ebu3213_text('smpte170m'), '')
        self.assertEqual(_color_primaries_ebu3213_text('film'), '')
        self.assertEqual(_color_primaries_ebu3213_text('smpte432'), '')
        self.assertEqual(_color_primaries_ebu3213_text('smpte428'), '')
        self.assertEqual(_color_primaries_ebu3213_text('bt2020'), '')
        self.assertEqual(_color_primaries_ebu3213_text('bt709'), '')
        self.assertEqual(_color_primaries_ebu3213_text('unknown'), '')
        self.assertEqual(_color_primaries_ebu3213_text(''), '')
        self.assertEqual(_color_primaries_ebu3213_text(None), '')
        self.assertEqual(_color_primaries_ebu3213_text(1), '')
        self.assertEqual(_color_primaries_ebu3213_text(True), '')


if __name__ == '__main__':
    unittest.main()
