"""Tests for fusion-media-info-field-order-label (offscreen Qt, real projects).

media.probe did not ask ffprobe for the video stream's field
order, and the media list info line built by
StudioWindow.open_project named only the coded size, duration,
rate, audio presence, codecs, channels, sample rate, bit rates,
rotation, display aspect, color range, colorimetry, color
space and pixel format depth: a progressive source and the
same content encoded interlaced (broadcast and archival
footage, which a progressive render mishandles without
deinterlacing) read byte-identical there (measured probe:
Matroska twins of the same content differing only in the
encoded field order -- ffprobe field_order progressive vs
tb -- probe dicts with no field_order key at all,
SAME_MEDIA=True; Matroska carries no per-stream bit rate, so
neither line names one). probe() must keep the stream's
field_order and the line must name an interlaced scan as
'entrelazado', after the pixel format suffix; a progressive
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
    from fusion.studio_qt import StudioWindow, _field_order_text
except ImportError:
    QApplication = None
    StudioWindow = None
    _field_order_text = None


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'FFmpeg required')
class MediaInfoFieldOrderLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _media_line(self, tag, interlaced):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / f'src_{tag}.mkv'
            extra = (['-flags', '+ilme+ildct', '-top', '1']
                     if interlaced else [])
            subprocess.run(
                ['ffmpeg', '-hide_banner', '-loglevel', 'error',
                 '-nostdin', '-y', '-f', 'lavfi',
                 '-i', 'testsrc2=size=320x180:rate=24',
                 '-t', '2.0', '-c:v', 'libx264', '-preset',
                 'ultrafast', '-pix_fmt', 'yuv420p'] + extra +
                [str(src)], check=True)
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

    def test_progressive_source_keeps_exact_line(self):
        line, info = self._media_line('plain', False)
        self.assertEqual(info['field_order'], 'progressive')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · h264')

    def test_interlaced_source_labels_its_scan(self):
        line, info = self._media_line('inter', True)
        self.assertEqual(info['field_order'], 'tb')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · h264'
                         ' · entrelazado')

    def test_field_order_lines_differ(self):
        self.assertNotEqual(
            self._media_line('plain2', False)[0],
            self._media_line('inter2', True)[0])

    def test_helper_values(self):
        self.assertEqual(_field_order_text('tt'), 'entrelazado')
        self.assertEqual(_field_order_text('tb'), 'entrelazado')
        self.assertEqual(_field_order_text('bt'), 'entrelazado')
        self.assertEqual(_field_order_text('bb'), 'entrelazado')
        self.assertEqual(_field_order_text(' tb '), 'entrelazado')
        self.assertEqual(_field_order_text('progressive'), '')
        self.assertEqual(_field_order_text('unknown'), '')
        self.assertEqual(_field_order_text(''), '')
        self.assertEqual(_field_order_text(None), '')
        self.assertEqual(_field_order_text(1), '')
        self.assertEqual(_field_order_text(True), '')


if __name__ == '__main__':
    unittest.main()
