"""Tests for fusion-output-subtitles-label (offscreen Qt, real projects).

project.json 'subtitle_file' already flows through save() into the
timeline and the phase-2 plan, whose mapped subtitles export_plan
burns into the rendered frames, but the inspector output label
built by StudioWindow._refresh named only container, platform,
codec, a crop framing, a watermark and a narration: a project with
subtitles and one without read byte-identical there (measured
probe: the plan carries 1 mapped subtitle vs 0, and the bottom
third of a 1080x1920 frame at 0.5 s holds 20,624 near-white pixels
with subtitles vs 0 without, SAME_OUTPUT=True).
The label must name the subtitles ('Subtítulos'), and an absent,
empty or non-string value must keep the exact previous text.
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
    from fusion.studio_qt import StudioWindow, _subtitles_text
except ImportError:
    QApplication = None
    StudioWindow = None
    _subtitles_text = None


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'FFmpeg required')
class OutputSubtitlesLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _output_label(self, subs):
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
            if subs == 'real':
                data['subtitle_file'] = str(srt)
            elif subs == 'empty':
                data['subtitle_file'] = ''
            elif subs == 'absent':
                data.pop('subtitle_file', None)
            (folder / 'project.json').write_text(json.dumps(data))
            win = StudioWindow()
            try:
                win.open_project(folder)
                self.app.processEvents()
                return win.output_label.text()
            finally:
                win.close()

    def test_subtitled_project_labels_it(self):
        self.assertEqual(self._output_label('real'),
                         'MP4 · YOUTUBE · H.264 · Subtítulos · Efecto: hype')

    def test_no_subtitles_keeps_exact_old_label(self):
        self.assertEqual(self._output_label('none'),
                         'MP4 · YOUTUBE · H.264 · Efecto: hype')

    def test_absent_subtitles_keeps_exact_old_label(self):
        self.assertEqual(self._output_label('absent'),
                         'MP4 · YOUTUBE · H.264 · Efecto: hype')

    def test_empty_subtitles_keeps_exact_old_label(self):
        self.assertEqual(self._output_label('empty'),
                         'MP4 · YOUTUBE · H.264 · Efecto: hype')

    def test_labels_differ(self):
        self.assertNotEqual(self._output_label('none'),
                            self._output_label('real'))

    def test_helper_values(self):
        self.assertEqual(_subtitles_text('/tmp/caps.srt'), 'subtítulos')
        self.assertEqual(_subtitles_text('caps.srt'), 'subtítulos')
        self.assertEqual(_subtitles_text(None), '')
        self.assertEqual(_subtitles_text(''), '')
        self.assertEqual(_subtitles_text('   '), '')
        self.assertEqual(_subtitles_text(123), '')


if __name__ == '__main__':
    unittest.main()
