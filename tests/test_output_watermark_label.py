"""Tests for fusion-output-watermark-label (offscreen Qt, real projects).

project.json 'watermark_file' already flows through save() and the
plan into export_plan, which overlays the image at the top-right of
every rendered frame, but the inspector output label built by
StudioWindow._refresh named only container, platform, codec and a
crop framing: a project with a watermark and one without read
byte-identical there (measured probe: watermark-area pixel
(900, 100) of a 1080x1920 export is (0, 0, 0) without a
watermark and the watermark magenta (252, 0, 251) with one,
SAME_OUTPUT=True).
The label must name the watermark ('Marca de agua'), and an absent,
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
    from fusion.studio_qt import StudioWindow, _watermark_text
except ImportError:
    QApplication = None
    StudioWindow = None
    _watermark_text = None


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'FFmpeg required')
class OutputWatermarkLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _output_label(self, watermark):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / 'src.mp4'
            subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error',
                            '-nostdin', '-y', '-f', 'lavfi',
                            '-i', 'testsrc2=size=320x180:rate=24',
                            '-t', '2.0', '-c:v', 'mpeg4', str(src)],
                           check=True)
            wm = root / 'wm.png'
            subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error',
                            '-nostdin', '-y', '-f', 'lavfi',
                            '-i', 'color=c=magenta:s=200x200',
                            '-frames:v', '1', str(wm)], check=True)
            folder, _ = create_project(root / 'ws', 'P', str(src),
                                       profile='freefire_short',
                                       platform='youtube')
            data = json.loads((folder / 'project.json').read_text())
            if watermark == 'real':
                data['watermark_file'] = str(wm)
            elif watermark == 'empty':
                data['watermark_file'] = ''
            elif watermark == 'absent':
                data.pop('watermark_file', None)
            (folder / 'project.json').write_text(json.dumps(data))
            win = StudioWindow()
            try:
                win.open_project(folder)
                self.app.processEvents()
                return win.output_label.text()
            finally:
                win.close()

    def test_watermark_project_labels_it(self):
        self.assertEqual(self._output_label('real'),
                         'MP4 · YOUTUBE · H.264 · Marca de agua · Efecto: hype')

    def test_no_watermark_keeps_exact_old_label(self):
        self.assertEqual(self._output_label('none'),
                         'MP4 · YOUTUBE · H.264 · Efecto: hype')

    def test_absent_watermark_keeps_exact_old_label(self):
        self.assertEqual(self._output_label('absent'),
                         'MP4 · YOUTUBE · H.264 · Efecto: hype')

    def test_empty_watermark_keeps_exact_old_label(self):
        self.assertEqual(self._output_label('empty'),
                         'MP4 · YOUTUBE · H.264 · Efecto: hype')

    def test_labels_differ(self):
        self.assertNotEqual(self._output_label('none'),
                            self._output_label('real'))

    def test_helper_values(self):
        self.assertEqual(_watermark_text('/tmp/wm.png'), 'marca de agua')
        self.assertEqual(_watermark_text('wm.webp'), 'marca de agua')
        self.assertEqual(_watermark_text(None), '')
        self.assertEqual(_watermark_text(''), '')
        self.assertEqual(_watermark_text('   '), '')
        self.assertEqual(_watermark_text(123), '')


if __name__ == '__main__':
    unittest.main()
