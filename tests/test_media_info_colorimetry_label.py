"""Tests for fusion-media-info-colorimetry-label (offscreen Qt, real projects).

media.probe did not ask ffprobe for the video stream's color
primaries or transfer, and the media list info line built by
StudioWindow.open_project named only the coded size, duration,
rate, audio presence, codecs, channels, sample rate, bit rates,
rotation, display aspect and color range: an untagged (BT.709
SDR) source and the same source tagged BT.2020 primaries with a
PQ transfer ('smpte2084', an HDR source every player tone-maps
and expands to the wide gamut) read byte-identical there
(measured probe: stream-copy twins differing only in the
colorimetry tags -- ffprobe primaries/transfer unknown vs
bt2020/smpte2084 -- probe dicts with no color_primaries or
color_transfer key at all, SAME_MEDIA=True).
probe() must keep the stream's color_primaries and
color_transfer and the line must name a wide gamut or HDR
transfer as 'BT.2020 HDR PQ', after the color range suffix; a
BT.709 or untagged source must keep the exact previous line.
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
    from fusion.studio_qt import StudioWindow, _colorimetry_text
except ImportError:
    QApplication = None
    StudioWindow = None
    _colorimetry_text = None


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'FFmpeg required')
class MediaInfoColorimetryLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _media_line(self, tag, colorimetry=None):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / f'src_{tag}.mp4'
            subprocess.run(
                ['ffmpeg', '-hide_banner', '-loglevel', 'error',
                 '-nostdin', '-y', '-f', 'lavfi',
                 '-i', 'testsrc2=size=320x180:rate=24',
                 '-t', '2.0', '-c:v', 'mpeg4', str(src)], check=True)
            if colorimetry:
                space, primaries, transfer = colorimetry
                tagged = root / f'src_{tag}_tagged.mp4'
                subprocess.run(
                    ['ffmpeg', '-hide_banner', '-loglevel', 'error',
                     '-nostdin', '-y', '-i', str(src),
                     '-c', 'copy', '-colorspace', space,
                     '-color_primaries', primaries,
                     '-color_trc', transfer,
                     '-movflags', '+write_colr', str(tagged)],
                    check=True)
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
        self.assertEqual(info['color_primaries'], '')
        self.assertEqual(info['color_transfer'], '')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · mpeg4 · video 443 kbps')

    def test_bt709_source_keeps_exact_line(self):
        line, info = self._media_line(
            'sdr', colorimetry=('bt709', 'bt709', 'bt709'))
        self.assertEqual(info['color_primaries'], 'bt709')
        self.assertEqual(info['color_transfer'], 'bt709')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · mpeg4 · video 443 kbps')

    def test_bt2020_pq_source_labels_its_colorimetry(self):
        line, info = self._media_line(
            'hdr', colorimetry=('bt2020nc', 'bt2020', 'smpte2084'))
        self.assertEqual(info['color_primaries'], 'bt2020')
        self.assertEqual(info['color_transfer'], 'smpte2084')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · mpeg4 · video 443 kbps · BT.2020 HDR PQ · BT.2020 NC')

    def test_colorimetry_lines_differ(self):
        self.assertNotEqual(
            self._media_line('plain2')[0],
            self._media_line('wide', colorimetry=('bt2020nc', 'bt2020', 'smpte2084'))[0])

    def test_helper_values(self):
        self.assertEqual(_colorimetry_text('bt2020', 'smpte2084'), 'BT.2020 HDR PQ')
        self.assertEqual(_colorimetry_text('bt2020', 'arib-std-b67'), 'BT.2020 HDR HLG')
        self.assertEqual(_colorimetry_text('bt2020', 'bt709'), 'BT.2020')
        self.assertEqual(_colorimetry_text('bt709', 'smpte2084'), 'HDR PQ')
        self.assertEqual(_colorimetry_text('bt709', 'arib-std-b67'), 'HDR HLG')
        self.assertEqual(_colorimetry_text(' bt2020 ', ' smpte2084 '), 'BT.2020 HDR PQ')
        self.assertEqual(_colorimetry_text('bt709', 'bt709'), '')
        self.assertEqual(_colorimetry_text('unknown', 'unknown'), '')
        self.assertEqual(_colorimetry_text('', ''), '')
        self.assertEqual(_colorimetry_text(None, 'smpte2084'), '')
        self.assertEqual(_colorimetry_text('bt2020', None), '')
        self.assertEqual(_colorimetry_text('BT2020', 'smpte2084'), 'HDR PQ')
        self.assertEqual(_colorimetry_text(1, 'smpte2084'), '')
        self.assertEqual(_colorimetry_text('bt2020', True), '')


if __name__ == '__main__':
    unittest.main()
