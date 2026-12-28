"""Tests for fusion-media-info-bottom-field-label (offscreen Qt, real projects).

media.probe already kept the video stream's field_order, and
the media list info line built by StudioWindow.open_project
named an interlaced scan through _field_order_text, but that
helper names every interlaced order the same ('entrelazado')
and discards which field is displayed first: a
top-field-first source and the same content encoded
bottom-field-first read byte-identical there (measured
probe: Matroska twins of the same content differing only in
the encoded field order -- ffprobe field_order tb vs bt
under the same libx264 codec -- SAME_MEDIA_BOTTOM_FIELD=True;
Matroska carries no per-stream bit rate, so neither line
names one). Field dominance decides how a deinterlacer must
weave the fields (the wrong dominance swaps them and the
motion judders). The line must name a bottom-field-first
source as 'campo inferior primero', after the field order
suffix; a top-field-first or progressive source must keep
the exact previous line. This is the field_order tag, in
the 'bt' (top coded first, bottom displayed first) and
'bb' (bottom coded first, bottom displayed first) values.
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
    from fusion.studio_qt import StudioWindow, _field_order_text, _field_order_bottom_text
except ImportError:
    QApplication = None
    StudioWindow = None
    _field_order_text = None
    _field_order_bottom_text = None


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'FFmpeg required')
class MediaInfoBottomFieldLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _media_line(self, tag, top):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / f'src_{tag}.mkv'
            extra = (['-flags', '+ilme+ildct', '-top', str(top)]
                     if top is not None else [])
            subprocess.run(
                ['ffmpeg', '-hide_banner', '-loglevel', 'error',
                 '-nostdin', '-y', '-f', 'lavfi',
                 '-i', 'testsrc2=size=320x180:rate=24',
                 '-t', '2.0', '-c:v', 'libx264', '-preset',
                 'ultrafast', '-pix_fmt', 'yuv420p'] + extra +
                [str(src)],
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

    def test_progressive_source_keeps_exact_line(self):
        line, info = self._media_line('plain', None)
        self.assertEqual(info['field_order'], 'progressive')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · h264')

    def test_top_field_first_source_keeps_exact_line(self):
        line, info = self._media_line('tff', 1)
        self.assertEqual(info['field_order'], 'tb')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · h264'
                         ' · entrelazado')

    def test_bottom_field_first_source_labels_its_dominance(self):
        line, info = self._media_line('bff', 0)
        self.assertEqual(info['field_order'], 'bt')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · h264'
                         ' · entrelazado · campo inferior primero')

    def test_field_dominance_lines_differ(self):
        self.assertNotEqual(
            self._media_line('tff2', 1)[0],
            self._media_line('bff2', 0)[0])

    def test_helper_values(self):
        self.assertEqual(_field_order_bottom_text('bt'),
                         'campo inferior primero')
        self.assertEqual(_field_order_bottom_text('bb'),
                         'campo inferior primero')
        self.assertEqual(_field_order_bottom_text(' bt '),
                         'campo inferior primero')
        self.assertEqual(_field_order_bottom_text('tt'), '')
        self.assertEqual(_field_order_bottom_text('tb'), '')
        self.assertEqual(_field_order_bottom_text('progressive'), '')
        self.assertEqual(_field_order_bottom_text('unknown'), '')
        self.assertEqual(_field_order_bottom_text(''), '')
        self.assertEqual(_field_order_bottom_text(None), '')
        self.assertEqual(_field_order_bottom_text(1), '')
        self.assertEqual(_field_order_bottom_text(True), '')

    def test_sister_helper_unchanged(self):
        self.assertEqual(_field_order_text('bt'), 'entrelazado')
        self.assertEqual(_field_order_text('bb'), 'entrelazado')
        self.assertEqual(_field_order_text('tb'), 'entrelazado')
        self.assertEqual(_field_order_text('progressive'), '')


if __name__ == '__main__':
    unittest.main()
