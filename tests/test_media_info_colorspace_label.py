"""Tests for fusion-media-info-colorspace-label (offscreen Qt, real projects).

media.probe did not ask ffprobe for the video stream's color
space (its matrix coefficients), and the media list info line
built by StudioWindow.open_project named only the coded size,
duration, rate, audio presence, codecs, channels, sample rate,
bit rates, rotation, display aspect, color range and
colorimetry: an untagged (BT.709) source and the same source
tagged with a BT.2020 matrix ('bt2020nc', the
non-constant-luminance matrix every player uses to decode a
BT.2020 source's components) read byte-identical there
(measured probe: stream-copy twins differing only in the
color space tag -- ffprobe color_space unknown vs bt2020nc --
probe dicts with no color_space key at all, SAME_MEDIA=True).
probe() must keep the stream's color_space and the line must
name a BT.2020 matrix as 'BT.2020 NC', after the colorimetry
suffix; a BT.709 or untagged source must keep the exact
previous line.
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
    from fusion.studio_qt import StudioWindow, _color_space_text
except ImportError:
    QApplication = None
    StudioWindow = None
    _color_space_text = None


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'FFmpeg required')
class MediaInfoColorSpaceLabelTests(unittest.TestCase):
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

    def test_bt2020nc_only_source_labels_its_space(self):
        line, info = self._media_line(
            'wide', tags=[('-colorspace', 'bt2020nc')])
        self.assertEqual(info['color_space'], 'bt2020nc')
        self.assertEqual(info['color_primaries'], '')
        self.assertEqual(info['color_transfer'], '')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · mpeg4 · video 443 kbps · BT.2020 NC')

    def test_bt2020_hdr_source_labels_space_after_colorimetry(self):
        line, info = self._media_line(
            'hdr', tags=[('-colorspace', 'bt2020nc'),
                         ('-color_primaries', 'bt2020'),
                         ('-color_trc', 'smpte2084')])
        self.assertEqual(info['color_space'], 'bt2020nc')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · mpeg4 · video 443 kbps · BT.2020 HDR PQ · BT.2020 NC')

    def test_color_space_lines_differ(self):
        self.assertNotEqual(
            self._media_line('plain2')[0],
            self._media_line('wide2', tags=[('-colorspace', 'bt2020nc')])[0])

    def test_helper_values(self):
        self.assertEqual(_color_space_text('bt2020nc'), 'BT.2020 NC')
        self.assertEqual(_color_space_text('bt2020c'), 'BT.2020 C')
        self.assertEqual(_color_space_text(' bt2020nc '), 'BT.2020 NC')
        self.assertEqual(_color_space_text('bt709'), '')
        self.assertEqual(_color_space_text('smpte170m'), '')
        self.assertEqual(_color_space_text('unknown'), '')
        self.assertEqual(_color_space_text(''), '')
        self.assertEqual(_color_space_text(None), '')
        self.assertEqual(_color_space_text('BT2020NC'), '')
        self.assertEqual(_color_space_text(1), '')
        self.assertEqual(_color_space_text(True), '')


if __name__ == '__main__':
    unittest.main()
