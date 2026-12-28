"""Tests for fusion-media-info-xyz-label (offscreen Qt, real projects).

media.probe already kept the video stream's color_primaries, and
the media list info line built by StudioWindow.open_project named
the colorimetry through _colorimetry_text and the P3 gamut
through _color_primaries_p3_text, but the first helper reads the
primaries only for a BT.2020 gamut or an HDR transfer and the
second only for P3, so both discard the XYZ primaries: a BT.709
source and the same content tagged with XYZ primaries
('smpte428', the X'Y'Z' primaries of SMPTE ST 428-1, the ones
digital cinema masters (DCDM) carry) read byte-identical there
(measured probe: Matroska twins of the same content differing
only in the color primaries tag, with the range, transfer and
matrix forced equal on both twins -- ffprobe color_primaries
bt709 vs smpte428 under the same FFV1 codec --
SAME_MEDIA_XYZ=True; Matroska carries no per-stream bit rate,
so no line names one). The line must name an XYZ source as
'XYZ', after the P3 suffix; any other source must keep the
exact previous line.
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
    from fusion.studio_qt import StudioWindow, _color_primaries_xyz_text
except ImportError:
    QApplication = None
    StudioWindow = None
    _color_primaries_xyz_text = None


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'FFmpeg required')
class MediaInfoXyzLabelTests(unittest.TestCase):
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

    def test_bt2020_source_keeps_exact_line(self):
        line, info = self._media_line('wide', 'bt2020')
        self.assertEqual(info['color_primaries'], 'bt2020')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · BT.2020')

    def test_xyz_source_labels_xyz(self):
        line, info = self._media_line('xyz', 'smpte428')
        self.assertEqual(info['color_primaries'], 'smpte428')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · XYZ')

    def test_display_p3_source_keeps_exact_line(self):
        line, info = self._media_line('disp', 'smpte432')
        self.assertEqual(info['color_primaries'], 'smpte432')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · Display P3')

    def test_xyz_line_differs(self):
        base = self._media_line('plain2', 'bt709')[0]
        self.assertNotEqual(base, self._media_line('xyzb', 'smpte428')[0])

    def test_helper_values(self):
        self.assertEqual(_color_primaries_xyz_text('smpte428'), 'XYZ')
        self.assertEqual(_color_primaries_xyz_text(' smpte428 '), 'XYZ')
        self.assertEqual(_color_primaries_xyz_text('smpte432'), '')
        self.assertEqual(_color_primaries_xyz_text('smpte431'), '')
        self.assertEqual(_color_primaries_xyz_text('bt709'), '')
        self.assertEqual(_color_primaries_xyz_text('bt2020'), '')
        self.assertEqual(_color_primaries_xyz_text('unknown'), '')
        self.assertEqual(_color_primaries_xyz_text(''), '')
        self.assertEqual(_color_primaries_xyz_text(None), '')
        self.assertEqual(_color_primaries_xyz_text(1), '')
        self.assertEqual(_color_primaries_xyz_text(True), '')


if __name__ == '__main__':
    unittest.main()
