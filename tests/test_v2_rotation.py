"""V2 fixed rotation tests (fusion-v2-rotation).

V2 image layers could be positioned, faded and opacity-enveloped
but never rotated: a tilted overlay was impossible. Now each layer
admits a fixed `rotation` in degrees (-180..180, 0 by default;
positive = clockwise, the FFmpeg rotate convention) that the render
applies for real with the rotate filter on a transparent diagonal
canvas, so the whole image survives at any angle. Placement stays
center-anchored: the point implied by x/y (or by the position
envelope) is the image center before and after rotating, so preview
and render agree. Without rotation the layer chain is byte-identical
to before.

The rotation ENVELOPE is deliberately not included: measured on
this FFmpeg 6.1.1, rotate with a per-frame angle expression renders
a swept union of every intermediate angle (red-pixel count of a
rotating bar, rotate filter alone on raw output: 3,514 at ~4
degrees -> 6,768 at ~84 degrees, the bar area is 3,072), while a
fixed angle is exact (90 degrees: bbox 38x112, center exact).
"""
from __future__ import annotations

import shutil
import struct
import subprocess
import tempfile
import unittest
import zlib
from pathlib import Path

from fusion.composition_layers import (
    compose_layers, image_size, layer_rotation_at, validate_layers,
)
from fusion.studio_model import StudioDocument
from fusion.project import create_project


def _run(args):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE).stdout


def _png(path, color=(250, 25, 35), width=96, height=32, dot=False):
    def chunk(name, data):
        return (struct.pack('>I', len(data)) + name + data +
                struct.pack('>I', zlib.crc32(name + data) & 0xffffffff))
    rows = []
    for y in range(height):
        row = bytes([0])
        for x in range(width):
            if dot and 4 <= x < 12 and 12 <= y < 20:
                row += bytes([250, 250, 250, 255])
            else:
                row += bytes([*color, 255])
        rows.append(row)
    path.write_bytes(
        b'\x89PNG\r\n\x1a\n' +
        chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 6, 0, 0, 0)) +
        chunk(b'IDAT', zlib.compress(b''.join(rows), 9)) +
        chunk(b'IEND', b''))


def _frame(video, time):
    raw = _run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin',
                '-ss', str(time), '-i', str(video), '-vf', 'format=rgb24',
                '-frames:v', '1', '-f', 'rawvideo', 'pipe:1'])
    return raw


def _red_bbox(raw, width=320, height=180):
    xs, ys = [], []
    for y in range(height):
        for x in range(width):
            i = (y * width + x) * 3
            if raw[i] > 200 and raw[i + 2] < 100:
                xs.append(x)
                ys.append(y)
    return (min(xs), max(xs), min(ys), max(ys))


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'Requires FFmpeg')
class V2RotationTests(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.image = Path(self._dir.name) / 'bar.png'
        _png(self.image)

    def tearDown(self):
        self._dir.cleanup()

    def _layers(self, **extra):
        raw = {'path': str(self.image), 'start': 1, 'end': 4,
               'width': .35, 'x': .5, 'y': .5, 'opacity': 1}
        raw.update(extra)
        return validate_layers({'images': [raw]}, 5)

    def test_rotation_defaults_to_zero_and_is_canonical(self):
        entry = self._layers()['images'][0]
        self.assertEqual(entry['rotation'], 0.0)
        self.assertEqual(self._layers(rotation=-45.5)['images'][0]
                         ['rotation'], -45.5)
        self.assertEqual(self._layers(rotation=180)['images'][0]
                         ['rotation'], 180.0)

    def test_invalid_rotations_rejected(self):
        for bad in [181, -181, 360, True, 'fast', None.__class__]:
            with self.assertRaises(ValueError, msg=repr(bad)):
                self._layers(rotation=bad)

    def test_image_size_probe(self):
        self.assertEqual(image_size(str(self.image)), (96, 32))

    def test_layer_rotation_at_window(self):
        layer = self._layers(rotation=30)['images'][0]
        self.assertEqual(layer_rotation_at(layer, 0.5), 0.0)
        self.assertEqual(layer_rotation_at(layer, 2), 30.0)
        self.assertEqual(layer_rotation_at(layer, 4.5), 0.0)
        plain = self._layers()['images'][0]
        self.assertEqual(layer_rotation_at(plain, 2), 0.0)

    def test_compose_chain_rotates_and_unrotated_is_unchanged(self):
        cmd, filters = [], []
        compose_layers(cmd, filters, '[0:v]', '[0:a]', first_input=1,
                       layers=self._layers(rotation=90), width=320,
                       height=180)
        self.assertIn('rotate=a=1.570796', filters[0])
        self.assertIn("ow='ceil(hypot(iw,ih))'", filters[0])
        self.assertIn('c=none', filters[0])
        self.assertIn("-w/2", filters[1])
        self.assertIn("-h/2", filters[1])
        cmd, filters = [], []
        compose_layers(cmd, filters, '[0:v]', '[0:a]', first_input=1,
                       layers=self._layers(), width=320, height=180)
        self.assertNotIn('rotate', filters[0])
        self.assertIn('overlay=x=(W-w)*0.5000:y=(H-h)*0.5000',
                      filters[1])

    def test_rotation_composes_with_position_envelope(self):
        layers = self._layers(
            rotation=45,
            position_envelope=[{'t': 0, 'x': 0, 'y': .5},
                               {'t': 3, 'x': 1, 'y': .5}])
        cmd, filters = [], []
        compose_layers(cmd, filters, '[0:v]', '[0:a]', first_input=1,
                       layers=layers, width=320, height=180)
        self.assertIn('rotate=a=0.785398', filters[0])
        self.assertIn('if(lt((t-1.0000),3.0000)', filters[1])
        self.assertIn('-w/2', filters[1])

    def test_add_image_transports_rotation(self):
        root = Path(self._dir.name)
        source = root / 'original.mp4'
        _run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin',
              '-y', '-f', 'lavfi', '-i', 'color=c=blue:s=320x180:r=15:d=3',
              '-f', 'lavfi', '-i',
              'sine=frequency=220:sample_rate=48000:duration=3',
              '-c:v', 'mpeg4', '-q:v', '5', '-c:a', 'aac', '-shortest',
              str(source)])
        folder, _ = create_project(root / 'work', 'V2 rotation',
                                   str(source), profile='freefire_short',
                                   platform='youtube')
        doc = StudioDocument(folder)
        doc.add_image(str(self.image), start=0, end=3, rotation=25)
        self.assertEqual(doc.layers['images'][0]['rotation'], 25)
        validated = validate_layers(doc.layers, 3)['images'][0]
        self.assertEqual(validated['rotation'], 25.0)
        doc.update_layer('images', 0, rotation=-10)
        self.assertEqual(doc.layers['images'][0]['rotation'], -10)

    def _render(self, name, **extra):
        raw = {'path': str(self.image), 'start': 0, 'end': 3,
               'width': .35, 'x': .5, 'y': .5, 'opacity': 1}
        raw.update(extra)
        layers = validate_layers({'images': [raw]}, 3)
        out = Path(self._dir.name) / name
        cmd = ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin',
               '-y', '-f', 'lavfi', '-i',
               'color=c=blue:s=320x180:r=15:d=3',
               '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo']
        filters = ['[0:v]null[vbase]']
        video, audio, _ = compose_layers(
            cmd, filters, '[vbase]', '1:a', first_input=2,
            layers=layers, width=320, height=180)
        cmd += ['-filter_complex', ';'.join(filters), '-map', video,
                '-map', audio, '-t', '3', '-c:v', 'mpeg4', '-q:v', '5',
                '-c:a', 'aac', str(out)]
        _run(cmd)
        return out

    def test_real_render_quarter_turn_swaps_axes_keeps_center(self):
        plain = self._render('plain.mp4')
        turned = self._render('turned.mp4', rotation=90)
        x0, x1, y0, y1 = _red_bbox(_frame(plain, 1.5))
        self.assertEqual((x1 - x0 + 1), 112)
        self.assertLessEqual(abs((y1 - y0 + 1) - 38), 2)
        self.assertLessEqual(abs((x0 + x1) // 2 - 160), 2)
        self.assertLessEqual(abs((y0 + y1) // 2 - 90), 2)
        x0, x1, y0, y1 = _red_bbox(_frame(turned, 1.5))
        self.assertLessEqual(abs((x1 - x0 + 1) - 38), 2)
        self.assertEqual((y1 - y0 + 1), 112)
        self.assertLessEqual(abs((x0 + x1) // 2 - 160), 2)
        self.assertLessEqual(abs((y0 + y1) // 2 - 90), 2)

    def test_real_render_positive_rotation_is_clockwise(self):
        dotted = Path(self._dir.name) / 'dotted.png'
        _png(dotted, dot=True)
        out = self._render('clockwise.mp4', rotation=90,
                           path=str(dotted))
        raw = _frame(out, 1.5)
        # The white dot starts at the bar's left end; a clockwise
        # quarter turn carries it to the TOP end of the vertical bar.
        whites_top = whites_bottom = 0
        for y in range(180):
            for x in range(320):
                i = (y * 320 + x) * 3
                if raw[i] > 200 and raw[i + 1] > 200 and raw[i + 2] > 200:
                    if y < 90:
                        whites_top += 1
                    else:
                        whites_bottom += 1
        self.assertGreater(whites_top, 20)
        self.assertEqual(whites_bottom, 0)


if __name__ == '__main__':
    unittest.main()
