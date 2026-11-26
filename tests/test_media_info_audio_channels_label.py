"""Tests for fusion-media-info-audio-channels-label (offscreen Qt, real projects).

media.probe did not ask ffprobe for the audio stream's channel
count and the media list info line built by
StudioWindow.open_project named only the audio presence and
codec: two sources of 320x180, 2.0 s and 24 fps with MPEG-4
video and AAC audio, one mono and one stereo, read
byte-identical there (measured probe: ffprobe channels 1 vs 2,
probe dicts byte-identical with no audio_channels key,
SAME_MEDIA=True). probe() must keep the channel count and the
line must name it ('mono' / 'estéreo' / 'N canales'); a silent
source or a missing, zero or non-integer count must keep the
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
    from fusion.studio_qt import StudioWindow, _audio_channels_text
except ImportError:
    QApplication = None
    StudioWindow = None
    _audio_channels_text = None


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'FFmpeg required')
class MediaInfoAudioChannelsLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _media_line(self, tag, ac):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / f'src_{tag}.mp4'
            cmd = ['ffmpeg', '-hide_banner', '-loglevel', 'error',
                   '-nostdin', '-y', '-f', 'lavfi',
                   '-i', 'testsrc2=size=320x180:rate=24']
            if ac:
                cmd += ['-f', 'lavfi', '-i',
                        'sine=frequency=440:sample_rate=44100']
            cmd += ['-t', '2.0', '-c:v', 'mpeg4']
            if ac:
                cmd += ['-c:a', 'aac', '-ac', ac, '-shortest']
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

    def test_mono_source_labels_mono(self):
        line, info = self._media_line('mono', '1')
        self.assertEqual(info['audio_channels'], 1)
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · con audio · mpeg4 · audio aac · mono · 44100 Hz · 70 kbps · video 443 kbps')

    def test_stereo_source_labels_stereo(self):
        line, info = self._media_line('stereo', '2')
        self.assertEqual(info['audio_channels'], 2)
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · con audio · mpeg4 · audio aac · estéreo · 44100 Hz · 128 kbps · video 443 kbps')

    def test_channel_lines_differ(self):
        self.assertNotEqual(self._media_line('mono', '1')[0],
                            self._media_line('stereo', '2')[0])

    def test_silent_source_has_no_channels(self):
        line, info = self._media_line('silent', None)
        self.assertEqual(info['audio_channels'], 0)
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · mpeg4 · video 443 kbps')

    def test_helper_values(self):
        self.assertEqual(_audio_channels_text(1), 'mono')
        self.assertEqual(_audio_channels_text(2), 'estéreo')
        self.assertEqual(_audio_channels_text(6), '6 canales')
        self.assertEqual(_audio_channels_text(0), '')
        self.assertEqual(_audio_channels_text(-1), '')
        self.assertEqual(_audio_channels_text(None), '')
        self.assertEqual(_audio_channels_text('2'), '')
        self.assertEqual(_audio_channels_text(True), '')
        self.assertEqual(_audio_channels_text(2.0), '')


if __name__ == '__main__':
    unittest.main()
