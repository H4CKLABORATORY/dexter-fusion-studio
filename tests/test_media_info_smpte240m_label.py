"""Tests for fusion-media-info-smpte240m-label (offscreen Qt, real projects).

media.probe already kept the video stream's color_primaries, and
the media list info line built by StudioWindow.open_project named
the colorimetry through _colorimetry_text, the P3 gamut through
_color_primaries_p3_text, the XYZ primaries through
_color_primaries_xyz_text, the film primaries through
_color_primaries_film_text, the NTSC primaries through
_color_primaries_ntsc_text, the PAL primaries through
_color_primaries_pal_text and the BT.470 M primaries through
_color_primaries_bt470m_text, but the first helper reads the
primaries only for a BT.2020 gamut or an HDR transfer, the
second only for P3, the third only for XYZ, the fourth only
for film, the fifth only for NTSC, the sixth only for PAL and
the seventh only for BT.470 M, so all of them discard the
SMPTE 240M primaries: a BT.709 source and the same content
tagged with SMPTE 240M primaries ('smpte240m', the primaries
of the early HDTV standard SMPTE 240M, the 1125-line system
modern HD descends from, that early HD masters and archived
transfers tagged with that label carry) read byte-identical
there (measured probe: Matroska twins of the same content
differing only in the color primaries tag, with the range,
transfer and matrix forced equal on both twins -- ffprobe
color_primaries bt709 vs smpte240m under the same FFV1
codec -- SAME_MEDIA_SMPTE240M=True; Matroska carries no
per-stream bit rate, so no line names one). The line must
name a SMPTE 240M source as 'SMPTE 240M', after the BT.470 M
suffix; any other source must keep the exact previous line.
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
    from fusion.studio_qt import StudioWindow, _color_primaries_smpte240m_text
except ImportError:
    QApplication = None
    StudioWindow = None
    _color_primaries_smpte240m_text = None


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'FFmpeg required')
class MediaInfoSmpte240mLabelTests(unittest.TestCase):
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

    def test_bt470m_source_keeps_exact_line(self):
        line, info = self._media_line('bt470m', 'bt470m')
        self.assertEqual(info['color_primaries'], 'bt470m')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · BT.470 M')

    def test_smpte240m_source_labels_smpte240m(self):
        line, info = self._media_line('smpte240m', 'smpte240m')
        self.assertEqual(info['color_primaries'], 'smpte240m')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · SMPTE 240M')

    def test_ntsc_source_keeps_exact_line(self):
        line, info = self._media_line('ntsc', 'smpte170m')
        self.assertEqual(info['color_primaries'], 'smpte170m')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · NTSC')

    def test_smpte240m_line_differs(self):
        base = self._media_line('plain2', 'bt709')[0]
        self.assertNotEqual(base, self._media_line('smpte240mb', 'smpte240m')[0])

    def test_helper_values(self):
        self.assertEqual(_color_primaries_smpte240m_text('smpte240m'), 'SMPTE 240M')
        self.assertEqual(_color_primaries_smpte240m_text(' smpte240m '), 'SMPTE 240M')
        self.assertEqual(_color_primaries_smpte240m_text('bt470m'), '')
        self.assertEqual(_color_primaries_smpte240m_text('bt470bg'), '')
        self.assertEqual(_color_primaries_smpte240m_text('smpte170m'), '')
        self.assertEqual(_color_primaries_smpte240m_text('film'), '')
        self.assertEqual(_color_primaries_smpte240m_text('smpte432'), '')
        self.assertEqual(_color_primaries_smpte240m_text('smpte428'), '')
        self.assertEqual(_color_primaries_smpte240m_text('bt2020'), '')
        self.assertEqual(_color_primaries_smpte240m_text('bt709'), '')
        self.assertEqual(_color_primaries_smpte240m_text('unknown'), '')
        self.assertEqual(_color_primaries_smpte240m_text(''), '')
        self.assertEqual(_color_primaries_smpte240m_text(None), '')
        self.assertEqual(_color_primaries_smpte240m_text(1), '')
        self.assertEqual(_color_primaries_smpte240m_text(True), '')


if __name__ == '__main__':
    unittest.main()
