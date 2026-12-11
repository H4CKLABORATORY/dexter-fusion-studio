"""Tests for fusion-media-info-video-bitrate-label (offscreen Qt, real projects).

media.probe already asked ffprobe for every stream's bit_rate
(since the audio-bitrate piece) but kept only the audio
stream's, and the media list info line built by
StudioWindow.open_project named only the size, duration, rate,
audio presence, codecs, channels, sample rate and audio bit
rate: two silent sources of 320x180, 2.0 s and 24 fps with
MPEG-4 video, one encoded at 400k video bit rate and one at
2000k (ffprobe reports 698340 vs 1325704), read byte-identical
there (measured probe: probe dicts byte-identical with no
video_bit_rate key, SAME_MEDIA=True). probe() must keep the
video bit rate and the line must name it as 'video N kbps'
('video 698 kbps' / 'video 1326 kbps'), read after the audio
suffixes so it never merges with the audio bit rate; a missing,
zero or non-integer rate must keep the exact previous line.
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
    from fusion.studio_qt import StudioWindow, _video_bit_rate_text
except ImportError:
    QApplication = None
    StudioWindow = None
    _video_bit_rate_text = None


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'FFmpeg required')
class MediaInfoVideoBitrateLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _media_line(self, tag, bv, audio=False):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / f'src_{tag}.mp4'
            cmd = ['ffmpeg', '-hide_banner', '-loglevel', 'error',
                   '-nostdin', '-y', '-f', 'lavfi',
                   '-i', 'testsrc2=size=320x180:rate=24']
            if audio:
                cmd += ['-f', 'lavfi', '-i',
                        'sine=frequency=440:sample_rate=44100']
            cmd += ['-t', '2.0', '-c:v', 'mpeg4']
            if bv:
                cmd += ['-b:v', bv]
            if audio:
                cmd += ['-c:a', 'aac', '-ac', '1', '-shortest']
            cmd += [str(src)]
            subprocess.run(cmd, check=True)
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

    def test_400k_source_labels_its_video_bit_rate(self):
        line, info = self._media_line('v400', '400k')
        self.assertEqual(info['video_bit_rate'], 698340)
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · mpeg4 · video 698 kbps')

    def test_2000k_source_labels_its_video_bit_rate(self):
        line, info = self._media_line('v2000', '2000k')
        self.assertEqual(info['video_bit_rate'], 1325704)
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · mpeg4 · video 1326 kbps')

    def test_video_bit_rate_lines_differ(self):
        self.assertNotEqual(self._media_line('v400', '400k')[0],
                            self._media_line('v2000', '2000k')[0])

    def test_default_source_labels_encoder_default_after_audio(self):
        line, info = self._media_line('defaudio', None, audio=True)
        self.assertEqual(info['video_bit_rate'], 443080)
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · con audio · mpeg4 · audio aac · mono · 44100 Hz · 70 kbps · video 443 kbps')

    def test_helper_values(self):
        self.assertEqual(_video_bit_rate_text(443080), '443 kbps')
        self.assertEqual(_video_bit_rate_text(698340), '698 kbps')
        self.assertEqual(_video_bit_rate_text(1325704), '1326 kbps')
        self.assertEqual(_video_bit_rate_text(400), '')
        self.assertEqual(_video_bit_rate_text(0), '')
        self.assertEqual(_video_bit_rate_text(-2000000), '')
        self.assertEqual(_video_bit_rate_text(None), '')
        self.assertEqual(_video_bit_rate_text('2000000'), '')
        self.assertEqual(_video_bit_rate_text(True), '')
        self.assertEqual(_video_bit_rate_text(2000000.0), '')


if __name__ == '__main__':
    unittest.main()
