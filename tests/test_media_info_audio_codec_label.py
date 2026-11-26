"""Tests for fusion-media-info-audio-codec-label (offscreen Qt, real projects).

media.probe already asked ffprobe for the codec_name of every
stream but kept only the video stream's, and the media list info
line built by StudioWindow.open_project named only the audio
presence ('con audio'): two sources of 320x180, 2.0 s and 24 fps
with MPEG-4 video and audio, one encoded as AAC and one as MP3,
read byte-identical there (measured probe: ffprobe audio
codec_name 'aac' vs 'mp3', probe dicts byte-identical with no
audio_codec key, SAME_MEDIA=True). probe() must keep the audio
codec and the line must name it ('audio aac'); a missing, empty
or non-string audio codec must keep the exact previous line.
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
    from fusion.studio_qt import StudioWindow, _audio_codec_text
except ImportError:
    QApplication = None
    StudioWindow = None
    _audio_codec_text = None


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'FFmpeg required')
class MediaInfoAudioCodecLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _media_line(self, tag, acodec):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / f'src_{tag}.mp4'
            cmd = ['ffmpeg', '-hide_banner', '-loglevel', 'error',
                   '-nostdin', '-y', '-f', 'lavfi',
                   '-i', 'testsrc2=size=320x180:rate=24']
            if acodec:
                cmd += ['-f', 'lavfi', '-i',
                        'sine=frequency=440:sample_rate=44100']
            cmd += ['-t', '2.0', '-c:v', 'mpeg4']
            if acodec:
                cmd += ['-c:a', acodec, '-shortest']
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

    def test_aac_source_labels_its_audio_codec(self):
        line, info = self._media_line('aac', 'aac')
        self.assertEqual(info['audio_codec'], 'aac')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · con audio · mpeg4 · audio aac · mono · 44100 Hz · 70 kbps · video 443 kbps')

    def test_mp3_source_labels_its_audio_codec(self):
        line, info = self._media_line('mp3', 'libmp3lame')
        self.assertEqual(info['audio_codec'], 'mp3')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · con audio · mpeg4 · audio mp3 · mono · 44100 Hz · 64 kbps · video 443 kbps')

    def test_audio_codec_lines_differ(self):
        self.assertNotEqual(self._media_line('aac', 'aac')[0],
                            self._media_line('mp3', 'libmp3lame')[0])

    def test_silent_source_has_no_audio_codec(self):
        line, info = self._media_line('silent', None)
        self.assertEqual(info['audio_codec'], '')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · mpeg4 · video 443 kbps')

    def test_helper_values(self):
        self.assertEqual(_audio_codec_text('aac'), 'aac')
        self.assertEqual(_audio_codec_text('mp3'), 'mp3')
        self.assertEqual(_audio_codec_text(' opus '), 'opus')
        self.assertEqual(_audio_codec_text(None), '')
        self.assertEqual(_audio_codec_text(''), '')
        self.assertEqual(_audio_codec_text('   '), '')
        self.assertEqual(_audio_codec_text(123), '')


if __name__ == '__main__':
    unittest.main()
