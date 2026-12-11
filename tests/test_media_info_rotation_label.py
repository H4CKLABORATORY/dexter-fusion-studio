"""Tests for fusion-media-info-rotation-label (offscreen Qt, real projects).

media.probe did not ask ffprobe for the video stream's display
matrix, and the media list info line built by
StudioWindow.open_project named only the size, duration, rate,
audio presence, codecs, channels, sample rate and bit rates:
a source stored upright and the same source stored sideways
(a phone-style recording whose tkhd display matrix ffprobe
reports as rotation -90) read byte-identical there (measured
probe: stream-copy twins differing only in the tkhd matrix --
ffmpeg 6.1's muxer drops the legacy rotate tag, so the matrix
is patched by atom walk and the media bytes are untouched --
probe dicts byte-identical with no rotation key,
SAME_MEDIA=True). probe() must keep the rotation and the line
must name it as 'rotación N°' with the value as ffprobe
reports it, after the video bit rate suffix; a missing or
zero rotation must keep the exact previous line.
"""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import shutil
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

from fusion.media import probe
from fusion.project import create_project

try:
    from PySide6.QtWidgets import QApplication
    from fusion.studio_qt import StudioWindow, _rotation_text
except ImportError:
    QApplication = None
    StudioWindow = None
    _rotation_text = None


def _atoms(buf, start, end):
    pos = start
    while pos + 8 <= end:
        size = struct.unpack('>I', buf[pos:pos + 4])[0]
        typ = buf[pos + 4:pos + 8].decode('latin1')
        yield pos, size, typ
        if size == 0:
            break
        pos += size


def _find(buf, start, end, path):
    for pos, size, typ in _atoms(buf, start, end):
        if typ == path[0]:
            if len(path) == 1:
                return pos, size
            return _find(buf, pos + 8, pos + size, path[1:])
    return None


def _rotated_copy(src, dst):
    raw = src.read_bytes()
    moov = _find(raw, 0, len(raw), ['moov'])
    trak = _find(raw, moov[0] + 8, moov[0] + moov[1], ['trak'])
    tkhd_pos, _ = _find(raw, trak[0] + 8, trak[0] + trak[1], ['tkhd'])
    off = tkhd_pos + 48  # tkhd v0 display matrix offset
    data = bytearray(raw)
    data[off:off + 36] = struct.pack(
        '>9i', 0, 0x10000, 0, -0x10000, 0, 0, 0, 0, 0x40000000)
    dst.write_bytes(bytes(data))


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'FFmpeg required')
class MediaInfoRotationLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _media_line(self, tag, rotated=False):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / f'src_{tag}.mp4'
            subprocess.run(
                ['ffmpeg', '-hide_banner', '-loglevel', 'error',
                 '-nostdin', '-y', '-f', 'lavfi',
                 '-i', 'testsrc2=size=320x180:rate=24',
                 '-t', '2.0', '-c:v', 'mpeg4', str(src)], check=True)
            if rotated:
                turned = root / f'src_{tag}_rot.mp4'
                _rotated_copy(src, turned)
                src = turned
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

    def test_upright_source_keeps_exact_line(self):
        line, info = self._media_line('upright')
        self.assertEqual(info['rotation'], 0)
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · mpeg4 · video 443 kbps')

    def test_rotated_source_labels_its_rotation(self):
        line, info = self._media_line('sideways', rotated=True)
        self.assertEqual(info['rotation'], -90)
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · mpeg4 · video 443 kbps · rotación -90°')

    def test_rotation_lines_differ(self):
        self.assertNotEqual(self._media_line('plain')[0],
                            self._media_line('turned', rotated=True)[0])

    def test_helper_values(self):
        self.assertEqual(_rotation_text(-90), 'rotación -90°')
        self.assertEqual(_rotation_text(90), 'rotación 90°')
        self.assertEqual(_rotation_text(180), 'rotación 180°')
        self.assertEqual(_rotation_text(0), '')
        self.assertEqual(_rotation_text(None), '')
        self.assertEqual(_rotation_text('-90'), '')
        self.assertEqual(_rotation_text(True), '')
        self.assertEqual(_rotation_text(-90.0), '')


if __name__ == '__main__':
    unittest.main()
