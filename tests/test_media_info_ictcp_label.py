"""Tests for fusion-media-info-ictcp-label (offscreen Qt, real projects).

media.probe already kept the video stream's color_space, and the
media list info line built by StudioWindow.open_project named the
color space through _color_space_text, but that helper reads the
matrix only when it is a BT.2020 one, so it discards the ICtCp
matrix (the constant-intensity matrix of BT.2100, the one Dolby
Vision masters carry): an untagged source and the same content
tagged with an ICtCp matrix read byte-identical there (measured
probe: stream-copy twins differing only in the color space tag --
ffprobe color_space empty vs ictcp -- SAME_MEDIA_ICTCP=True).
The line must name an ICtCp source as 'ICtCp', after the color
space suffix; any other source must keep the exact previous line.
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
    from fusion.studio_qt import StudioWindow, _color_space_ictcp_text
except ImportError:
    QApplication = None
    StudioWindow = None
    _color_space_ictcp_text = None


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'FFmpeg required')
class MediaInfoIctcpLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _media_line(self, tag, tags=None):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / f'src_{tag}.mp4'
            subprocess.run(
                ['ffmpeg', '-hide_banner', '-loglevel', 'error',
                 '-nostdin', '-y', '-f', 'lavfi',
                 '-i', 'testsrc2=size=320x180:rate=24',
                 '-t', '2.0', '-c:v', 'mpeg4', str(src)], check=True)
            if tags:
                tagged = root / f'src_{tag}_tagged.mp4'
                cmd = ['ffmpeg', '-hide_banner', '-loglevel', 'error',
                       '-nostdin', '-y', '-i', str(src), '-c', 'copy']
                for flag, value in tags:
                    cmd += [flag, value]
                cmd += ['-movflags', '+write_colr', str(tagged)]
                subprocess.run(cmd, check=True)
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
        self.assertEqual(info['color_space'], '')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · mpeg4 · video 443 kbps')

    def test_bt709_source_keeps_exact_line(self):
        line, info = self._media_line(
            'sdr', tags=[('-colorspace', 'bt709'),
                         ('-color_primaries', 'bt709'),
                         ('-color_trc', 'bt709')])
        self.assertEqual(info['color_space'], 'bt709')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · mpeg4 · video 443 kbps')

    def test_bt2020nc_source_keeps_exact_line(self):
        line, info = self._media_line(
            'wide', tags=[('-colorspace', 'bt2020nc')])
        self.assertEqual(info['color_space'], 'bt2020nc')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · mpeg4 · video 443 kbps · BT.2020 NC')

    def test_ictcp_source_labels_ictcp(self):
        line, info = self._media_line(
            'ictcp', tags=[('-colorspace', 'ictcp')])
        self.assertEqual(info['color_space'], 'ictcp')
        self.assertEqual(info['color_primaries'], '')
        self.assertEqual(info['color_transfer'], '')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · mpeg4 · video 443 kbps · ICtCp')

    def test_ictcp_hdr_source_labels_ictcp_after_colorimetry(self):
        line, info = self._media_line(
            'icthdr', tags=[('-colorspace', 'ictcp'),
                            ('-color_primaries', 'bt2020'),
                            ('-color_trc', 'smpte2084')])
        self.assertEqual(info['color_space'], 'ictcp')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · mpeg4 · video 443 kbps · BT.2020 HDR PQ · ICtCp')

    def test_ictcp_line_differs(self):
        self.assertNotEqual(
            self._media_line('plain2')[0],
            self._media_line('ictcp2', tags=[('-colorspace', 'ictcp')])[0])

    def test_helper_values(self):
        self.assertEqual(_color_space_ictcp_text('ictcp'), 'ICtCp')
        self.assertEqual(_color_space_ictcp_text(' ictcp '), 'ICtCp')
        self.assertEqual(_color_space_ictcp_text('bt2020nc'), '')
        self.assertEqual(_color_space_ictcp_text('bt2020c'), '')
        self.assertEqual(_color_space_ictcp_text('bt709'), '')
        self.assertEqual(_color_space_ictcp_text('unknown'), '')
        self.assertEqual(_color_space_ictcp_text(''), '')
        self.assertEqual(_color_space_ictcp_text(None), '')
        self.assertEqual(_color_space_ictcp_text('ICTCP'), '')
        self.assertEqual(_color_space_ictcp_text(1), '')
        self.assertEqual(_color_space_ictcp_text(True), '')


if __name__ == '__main__':
    unittest.main()
