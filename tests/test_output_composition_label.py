"""Tests for fusion-output-composition-label (offscreen Qt, real projects).

project.json 'composition' already selected the engine's framing
(fit_filter: 'fit' pads with black bars, 'crop' scales up and crops
to fill the frame) and flows through save() and the plan into every
rendered clip, but the inspector output label built by
StudioWindow._refresh named only container, platform and codec: a
fit project and a crop project on the same source read byte-identical
there (measured probe: corner pixel of a rendered 64x64 frame
(0, 0, 0) black bar vs (0, 196, 0) image, SAME_OUTPUT=True). The
label must name a crop framing ('Encuadre: recorte'), and 'fit'
(the default, including an absent key) or any other value must keep
the exact previous text.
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
    from fusion.studio_qt import StudioWindow, _composition_text
except ImportError:
    QApplication = None
    StudioWindow = None
    _composition_text = None


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'FFmpeg required')
class OutputCompositionLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _output_label(self, composition):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / 'src.mp4'
            subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error',
                            '-nostdin', '-y', '-f', 'lavfi',
                            '-i', 'testsrc2=size=320x180:rate=24',
                            '-t', '2.0', '-c:v', 'mpeg4', str(src)],
                           check=True)
            folder, _ = create_project(root / 'ws', 'P', str(src),
                                       profile='freefire_short',
                                       platform='youtube')
            if composition is not None:
                data = json.loads((folder / 'project.json').read_text())
                data['composition'] = composition
                (folder / 'project.json').write_text(json.dumps(data))
            win = StudioWindow()
            try:
                win.open_project(folder)
                self.app.processEvents()
                return win.output_label.text()
            finally:
                win.close()

    def test_crop_project_labels_its_framing(self):
        self.assertEqual(self._output_label('crop'),
                         'MP4 · YOUTUBE · H.264 · Encuadre: recorte · Efecto: hype')

    def test_fit_project_keeps_exact_old_label(self):
        self.assertEqual(self._output_label('fit'),
                         'MP4 · YOUTUBE · H.264 · Efecto: hype')

    def test_absent_composition_keeps_exact_old_label(self):
        self.assertEqual(self._output_label(None),
                         'MP4 · YOUTUBE · H.264 · Efecto: hype')

    def test_fit_and_crop_labels_differ(self):
        self.assertNotEqual(self._output_label('fit'),
                            self._output_label('crop'))

    def test_helper_values(self):
        self.assertEqual(_composition_text('crop'), 'recorte')
        self.assertEqual(_composition_text('fit'), '')
        self.assertEqual(_composition_text(None), '')
        self.assertEqual(_composition_text('fill'), '')


if __name__ == '__main__':
    unittest.main()
