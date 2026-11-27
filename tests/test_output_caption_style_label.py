"""Tests for fusion-output-caption-style-label (offscreen Qt, real projects).

doc.caption_style already flows through save() into the timeline
and the phase-2 plan, and export_plan burns a non-classic style
as an animated ASS instead of the classic plain SRT, but the
inspector output label built by StudioWindow._refresh named only
the burned subtitles themselves: a subtitled project in classic
and one in karaoke read byte-identical there (measured probe:
same SRT, the bottom band of a 1080x1920 frame at 0.5 s differs
in thousands of bytes between the two exports, SAME_OUTPUT=True).
The label must name a non-classic style alongside its subtitles
('estilo karaoke' / 'estilo punch'); classic, an unknown style,
or a style with no subtitles to style must keep the exact
previous text.
"""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from fusion.project import create_project

try:
    from PySide6.QtWidgets import QApplication
    from fusion.studio_qt import StudioWindow, _caption_style_text
except ImportError:
    QApplication = None
    StudioWindow = None
    _caption_style_text = None


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'FFmpeg required')
class OutputCaptionStyleLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _output_label(self, subs, style):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / 'src.mp4'
            subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error',
                            '-nostdin', '-y', '-f', 'lavfi',
                            '-i', 'testsrc2=size=320x180:rate=24',
                            '-f', 'lavfi',
                            '-i', 'sine=frequency=440:sample_rate=44100',
                            '-t', '2.0', '-c:v', 'mpeg4', '-c:a', 'aac',
                            str(src)], check=True)
            srt = root / 'caps.srt'
            srt.write_text('1\n00:00:00,000 --> 00:00:01,500\n'
                           'HOLA SUBTITULOS HOLA\n', encoding='utf-8')
            folder, _ = create_project(root / 'ws', 'P', str(src),
                                       profile='freefire_short',
                                       platform='youtube')
            data = json.loads((folder / 'project.json').read_text())
            if subs:
                data['subtitle_file'] = str(srt)
            (folder / 'project.json').write_text(json.dumps(data))
            win = StudioWindow()
            try:
                win.open_project(folder)
                win.document.caption_style = style
                win._refresh()
                self.app.processEvents()
                return win.output_label.text()
            finally:
                win.close()

    def test_karaoke_subtitles_label_the_style(self):
        self.assertEqual(self._output_label(True, 'karaoke'),
                         'MP4 · YOUTUBE · H.264 · Subtítulos · estilo karaoke · Efecto: hype')

    def test_punch_subtitles_label_the_style(self):
        self.assertEqual(self._output_label(True, 'punch'),
                         'MP4 · YOUTUBE · H.264 · Subtítulos · estilo punch · Efecto: hype')

    def test_classic_subtitles_keep_exact_old_label(self):
        self.assertEqual(self._output_label(True, 'classic'),
                         'MP4 · YOUTUBE · H.264 · Subtítulos · Efecto: hype')

    def test_karaoke_without_subtitles_keeps_exact_old_label(self):
        self.assertEqual(self._output_label(False, 'karaoke'),
                         'MP4 · YOUTUBE · H.264 · Efecto: hype')

    def test_unknown_style_keeps_exact_old_label(self):
        self.assertEqual(self._output_label(True, 'neon'),
                         'MP4 · YOUTUBE · H.264 · Subtítulos · Efecto: hype')

    def test_labels_differ(self):
        self.assertNotEqual(self._output_label(True, 'classic'),
                            self._output_label(True, 'karaoke'))

    def test_helper_values(self):
        self.assertEqual(_caption_style_text('karaoke'), 'karaoke')
        self.assertEqual(_caption_style_text('punch'), 'punch')
        self.assertEqual(_caption_style_text('classic'), '')
        self.assertEqual(_caption_style_text('neon'), '')
        self.assertEqual(_caption_style_text('Karaoke'), '')
        self.assertEqual(_caption_style_text(None), '')
        self.assertEqual(_caption_style_text(123), '')


if __name__ == '__main__':
    unittest.main()
