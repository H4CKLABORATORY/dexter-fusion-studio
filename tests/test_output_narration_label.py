"""Tests for fusion-output-narration-label (offscreen Qt, real projects).

project.json 'narration_file' already flows through save() and the
plan into export_plan, which mixes the voice at volume 1.0 over the
source audio lowered to 0.40, but the inspector output label built
by StudioWindow._refresh named only container, platform, codec, a
crop framing and a watermark: a project with a narration and one
without read byte-identical there (measured probe: mean volume of
a 1080x1920 export is -46.2 dB without a narration and -31.0 dB
with one, SAME_OUTPUT=True).
The label must name the narration ('Narración'), and an absent,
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
    from fusion.studio_qt import StudioWindow, _narration_text
except ImportError:
    QApplication = None
    StudioWindow = None
    _narration_text = None


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'FFmpeg required')
class OutputNarrationLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _output_label(self, narration):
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
            voice = root / 'voice.wav'
            subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error',
                            '-nostdin', '-y', '-f', 'lavfi',
                            '-i', 'sine=frequency=2000:sample_rate=44100',
                            '-t', '2.0', str(voice)], check=True)
            folder, _ = create_project(root / 'ws', 'P', str(src),
                                       profile='freefire_short',
                                       platform='youtube')
            data = json.loads((folder / 'project.json').read_text())
            if narration == 'real':
                data['narration_file'] = str(voice)
            elif narration == 'empty':
                data['narration_file'] = ''
            elif narration == 'absent':
                data.pop('narration_file', None)
            (folder / 'project.json').write_text(json.dumps(data))
            win = StudioWindow()
            try:
                win.open_project(folder)
                self.app.processEvents()
                return win.output_label.text()
            finally:
                win.close()

    def test_narration_project_labels_it(self):
        self.assertEqual(self._output_label('real'),
                         'MP4 · YOUTUBE · H.264 · Narración · Efecto: hype')

    def test_no_narration_keeps_exact_old_label(self):
        self.assertEqual(self._output_label('none'),
                         'MP4 · YOUTUBE · H.264 · Efecto: hype')

    def test_absent_narration_keeps_exact_old_label(self):
        self.assertEqual(self._output_label('absent'),
                         'MP4 · YOUTUBE · H.264 · Efecto: hype')

    def test_empty_narration_keeps_exact_old_label(self):
        self.assertEqual(self._output_label('empty'),
                         'MP4 · YOUTUBE · H.264 · Efecto: hype')

    def test_labels_differ(self):
        self.assertNotEqual(self._output_label('none'),
                            self._output_label('real'))

    def test_helper_values(self):
        self.assertEqual(_narration_text('/tmp/voice.wav'), 'narración')
        self.assertEqual(_narration_text('voice.mp3'), 'narración')
        self.assertEqual(_narration_text(None), '')
        self.assertEqual(_narration_text(''), '')
        self.assertEqual(_narration_text('   '), '')
        self.assertEqual(_narration_text(123), '')


if __name__ == '__main__':
    unittest.main()
