"""Tests for fusion-media-info-audio-sample-rate-label (offscreen Qt, real projects).

media.probe did not ask ffprobe for the audio stream's sample
rate and the media list info line built by
StudioWindow.open_project named only the audio presence, codec
and channel count: two sources of 320x180, 2.0 s and 24 fps with
MPEG-4 video and mono AAC audio, one at 44100 Hz and one at
48000 Hz, read byte-identical there (measured probe: ffprobe
sample_rate 44100 vs 48000, probe dicts byte-identical with no
audio_sample_rate key, SAME_MEDIA=True). probe() must keep the
sample rate and the line must name it ('44100 Hz'); a silent
source or a missing, zero or non-integer rate must keep the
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
    from fusion.studio_qt import StudioWindow, _audio_sample_rate_text
except ImportError:
    QApplication = None
    StudioWindow = None
    _audio_sample_rate_text = None


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'FFmpeg required')
class MediaInfoAudioSampleRateLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _media_line(self, tag, sr):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / f'src_{tag}.mp4'
            cmd = ['ffmpeg', '-hide_banner', '-loglevel', 'error',
                   '-nostdin', '-y', '-f', 'lavfi',
                   '-i', 'testsrc2=size=320x180:rate=24']
            if sr:
                cmd += ['-f', 'lavfi', '-i',
                        f'sine=frequency=440:sample_rate={sr}']
            cmd += ['-t', '2.0', '-c:v', 'mpeg4']
            if sr:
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

    def test_44100_source_labels_its_rate(self):
        line, info = self._media_line('sr44', '44100')
        self.assertEqual(info['audio_sample_rate'], 44100)
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · con audio · mpeg4 · audio aac · mono · 44100 Hz · 70 kbps · video 443 kbps')

    def test_48000_source_labels_its_rate(self):
        line, info = self._media_line('sr48', '48000')
        self.assertEqual(info['audio_sample_rate'], 48000)
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · con audio · mpeg4 · audio aac · mono · 48000 Hz · 70 kbps · video 443 kbps')

    def test_rate_lines_differ(self):
        self.assertNotEqual(self._media_line('sr44', '44100')[0],
                            self._media_line('sr48', '48000')[0])

    def test_silent_source_has_no_rate(self):
        line, info = self._media_line('silent', None)
        self.assertEqual(info['audio_sample_rate'], 0)
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · mpeg4 · video 443 kbps')

    def test_helper_values(self):
        self.assertEqual(_audio_sample_rate_text(44100), '44100 Hz')
        self.assertEqual(_audio_sample_rate_text(48000), '48000 Hz')
        self.assertEqual(_audio_sample_rate_text(0), '')
        self.assertEqual(_audio_sample_rate_text(-44100), '')
        self.assertEqual(_audio_sample_rate_text(None), '')
        self.assertEqual(_audio_sample_rate_text('44100'), '')
        self.assertEqual(_audio_sample_rate_text(True), '')
        self.assertEqual(_audio_sample_rate_text(44100.0), '')


if __name__ == '__main__':
    unittest.main()
