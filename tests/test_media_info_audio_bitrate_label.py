"""Tests for fusion-media-info-audio-bitrate-label (offscreen Qt, real projects).

media.probe did not ask ffprobe for the audio stream's bit rate
and the media list info line built by StudioWindow.open_project
named only the audio presence, codec, channel count and sample
rate: two sources of 320x180, 2.0 s and 24 fps with MPEG-4 video
and mono AAC audio at 44100 Hz, one encoded at 64k audio bit rate
and one at 192k (ffprobe reports 64914 vs 130160), read
byte-identical there (measured probe: probe dicts byte-identical
with no audio_bit_rate key, SAME_MEDIA=True). probe() must keep
the bit rate and the line must name it in kbps ('65 kbps' /
'130 kbps'); a silent source or a missing, zero or non-integer
rate must keep the exact previous line.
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
    from fusion.studio_qt import StudioWindow, _audio_bit_rate_text
except ImportError:
    QApplication = None
    StudioWindow = None
    _audio_bit_rate_text = None


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'FFmpeg required')
class MediaInfoAudioBitrateLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _media_line(self, tag, br):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / f'src_{tag}.mp4'
            cmd = ['ffmpeg', '-hide_banner', '-loglevel', 'error',
                   '-nostdin', '-y', '-f', 'lavfi',
                   '-i', 'testsrc2=size=320x180:rate=24']
            if br:
                cmd += ['-f', 'lavfi', '-i',
                        'sine=frequency=440:sample_rate=44100']
            cmd += ['-t', '2.0', '-c:v', 'mpeg4']
            if br:
                cmd += ['-c:a', 'aac', '-ac', '1', '-b:a', br, '-shortest']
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

    def test_64k_source_labels_its_bit_rate(self):
        line, info = self._media_line('br64', '64k')
        self.assertEqual(info['audio_bit_rate'], 64914)
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · con audio · mpeg4 · audio aac · mono · 44100 Hz · 65 kbps · video 443 kbps')

    def test_192k_source_labels_its_bit_rate(self):
        line, info = self._media_line('br192', '192k')
        self.assertEqual(info['audio_bit_rate'], 130160)
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · con audio · mpeg4 · audio aac · mono · 44100 Hz · 130 kbps · video 443 kbps')

    def test_bit_rate_lines_differ(self):
        self.assertNotEqual(self._media_line('br64', '64k')[0],
                            self._media_line('br192', '192k')[0])

    def test_silent_source_has_no_bit_rate(self):
        line, info = self._media_line('silent', None)
        self.assertEqual(info['audio_bit_rate'], 0)
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · mpeg4 · video 443 kbps')

    def test_helper_values(self):
        self.assertEqual(_audio_bit_rate_text(64000), '64 kbps')
        self.assertEqual(_audio_bit_rate_text(128000), '128 kbps')
        self.assertEqual(_audio_bit_rate_text(64914), '65 kbps')
        self.assertEqual(_audio_bit_rate_text(130160), '130 kbps')
        self.assertEqual(_audio_bit_rate_text(400), '')
        self.assertEqual(_audio_bit_rate_text(0), '')
        self.assertEqual(_audio_bit_rate_text(-64000), '')
        self.assertEqual(_audio_bit_rate_text(None), '')
        self.assertEqual(_audio_bit_rate_text('64000'), '')
        self.assertEqual(_audio_bit_rate_text(True), '')
        self.assertEqual(_audio_bit_rate_text(64000.0), '')


if __name__ == '__main__':
    unittest.main()
