"""V2 flip/mirror tests (fusion-v2-flip).

V2 image layers could be positioned, faded, opacity-enveloped and
rotated but never mirrored: a logo or text overlay that needed a
horizontal/vertical flip had to be pre-flipped outside the program.
Now each layer admits `flip` ('none' by default, 'horizontal',
'vertical', 'both') that the render applies for real with the FFmpeg
hflip/vflip filters right after scaling (before rotation, so flip
and rotation compose in that order). Without a flip the layer chain
is byte-identical to before. `layer_flip_at` gives the same flip
for preview: the layer's flip inside [start, end], 'none' outside.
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
    FLIP_MODES, compose_layers, layer_flip_at, validate_layers,
)
from fusion.studio_model import StudioDocument
from fusion.project import create_project


def _run(args):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE).stdout


def _png(path, width=96, height=32):
    # Left half red, right half green; top half bright, bottom dark:
    # a horizontal flip swaps red/green sides, a vertical flip swaps
    # bright/dark halves, 'both' swaps both.
    def chunk(name, data):
        return (struct.pack('>I', len(data)) + name + data +
                struct.pack('>I', zlib.crc32(name + data) & 0xffffffff))
    rows = []
    for y in range(height):
        row = bytes([0])
        for x in range(width):
            if x < width // 2:
                px = (250, 25, 35) if y < height // 2 else (120, 10, 15)
            else:
                px = (25, 220, 60) if y < height // 2 else (10, 110, 30)
            row += bytes([*px, 255])
        rows.append(row)
    path.write_bytes(
        b'\x89PNG\r\n\x1a\n' +
        chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 6, 0, 0, 0)) +
        chunk(b'IDAT', zlib.compress(b''.join(rows), 9)) +
        chunk(b'IEND', b''))


def _frame(video, time):
    return _run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin',
                 '-ss', str(time), '-i', str(video), '-vf', 'format=rgb24',
                 '-frames:v', '1', '-f', 'rawvideo', 'pipe:1'])


def _quadrants(raw, width=320, height=180):
    # Sample the overlay box (112x38 centered at 160,90): centers of
    # its four quadrants in frame coordinates.
    pts = {'tl': (132, 80), 'tr': (188, 80), 'bl': (132, 100), 'br': (188, 100)}
    out = {}
    for name, (x, y) in pts.items():
        i = (y * width + x) * 3
        out[name] = tuple(raw[i:i + 3])
    return out


def _is_red(px):
    return px[0] > 150 and px[1] < 100 and px[2] < 100


def _is_green(px):
    return px[1] > 120 and px[0] < 100


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'Requires FFmpeg')
class V2FlipTests(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.image = Path(self._dir.name) / 'quad.png'
        _png(self.image)

    def tearDown(self):
        self._dir.cleanup()

    def _layers(self, **extra):
        raw = {'path': str(self.image), 'start': 1, 'end': 4,
               'width': .35, 'x': .5, 'y': .5, 'opacity': 1}
        raw.update(extra)
        return validate_layers({'images': [raw]}, 5)

    def test_flip_defaults_to_none_and_is_canonical(self):
        self.assertEqual(FLIP_MODES, ('none', 'horizontal', 'vertical', 'both'))
        entry = self._layers()['images'][0]
        self.assertEqual(entry['flip'], 'none')
        for mode in FLIP_MODES:
            self.assertEqual(self._layers(flip=mode)['images'][0]['flip'], mode)

    def test_invalid_flips_rejected(self):
        for bad in ['diagonal', 'Horizontal', '', True, 1, ['horizontal']]:
            with self.assertRaises(ValueError, msg=repr(bad)):
                self._layers(flip=bad)

    def test_layer_flip_at_window(self):
        layer = self._layers(flip='horizontal')['images'][0]
        self.assertEqual(layer_flip_at(layer, 0.5), 'none')
        self.assertEqual(layer_flip_at(layer, 2), 'horizontal')
        self.assertEqual(layer_flip_at(layer, 4.5), 'none')
        plain = self._layers()['images'][0]
        self.assertEqual(layer_flip_at(plain, 2), 'none')

    def test_compose_chain_flips_and_unflipped_is_unchanged(self):
        for mode, frag in [('horizontal', 'hflip'), ('vertical', 'vflip')]:
            cmd, filters = [], []
            compose_layers(cmd, filters, '[0:v]', '[0:a]', first_input=1,
                           layers=self._layers(flip=mode), width=320, height=180)
            self.assertIn(frag, filters[0], msg=mode)
        cmd, filters = [], []
        compose_layers(cmd, filters, '[0:v]', '[0:a]', first_input=1,
                       layers=self._layers(flip='both'), width=320, height=180)
        self.assertIn('hflip,vflip', filters[0])
        cmd, filters = [], []
        compose_layers(cmd, filters, '[0:v]', '[0:a]', first_input=1,
                       layers=self._layers(), width=320, height=180)
        self.assertNotIn('hflip', filters[0])
        self.assertNotIn('vflip', filters[0])
        self.assertIn('overlay=x=(W-w)*0.5000:y=(H-h)*0.5000', filters[1])

    def test_flip_composes_before_rotation(self):
        cmd, filters = [], []
        compose_layers(cmd, filters, '[0:v]', '[0:a]', first_input=1,
                       layers=self._layers(flip='horizontal', rotation=90),
                       width=320, height=180)
        self.assertLess(filters[0].index('hflip'), filters[0].index('rotate'))

    def test_add_image_transports_flip(self):
        root = Path(self._dir.name)
        source = root / 'original.mp4'
        _run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin',
              '-y', '-f', 'lavfi', '-i', 'color=c=blue:s=320x180:r=15:d=3',
              '-f', 'lavfi', '-i',
              'sine=frequency=220:sample_rate=48000:duration=3',
              '-c:v', 'mpeg4', '-q:v', '5', '-c:a', 'aac', '-shortest',
              str(source)])
        folder, _ = create_project(root / 'work', 'V2 flip',
                                   str(source), profile='freefire_short',
                                   platform='youtube')
        doc = StudioDocument(folder)
        doc.add_image(str(self.image), start=0, end=3, flip='vertical')
        self.assertEqual(doc.layers['images'][0]['flip'], 'vertical')
        validated = validate_layers(doc.layers, 3)['images'][0]
        self.assertEqual(validated['flip'], 'vertical')
        doc.update_layer('images', 0, flip='both')
        self.assertEqual(doc.layers['images'][0]['flip'], 'both')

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

    def test_real_render_horizontal_flip_swaps_sides(self):
        plain = _quadrants(_frame(self._render('plain.mp4'), 1.5))
        self.assertTrue(_is_red(plain['tl']))
        self.assertTrue(_is_green(plain['tr']))
        flipped = _quadrants(_frame(
            self._render('h.mp4', flip='horizontal'), 1.5))
        self.assertTrue(_is_green(flipped['tl']))
        self.assertTrue(_is_red(flipped['tr']))
        # Vertical relationships untouched by a horizontal flip.
        self.assertGreater(flipped['tl'][1], flipped['bl'][1])

    def test_real_render_vertical_and_both_flip(self):
        plain = _quadrants(_frame(self._render('plain2.mp4'), 1.5))
        vert = _quadrants(_frame(self._render('v.mp4', flip='vertical'), 1.5))
        # Vertical flip: top-left takes the plain bottom-left (dark
        # red) and bottom-left takes the plain top-left (bright red).
        for got, want in [(vert['tl'], plain['bl']), (vert['bl'], plain['tl']),
                          (vert['tr'], plain['br']), (vert['br'], plain['tr'])]:
            for a, b in zip(got, want):
                self.assertLessEqual(abs(a - b), 25)
        both = _quadrants(_frame(self._render('b.mp4', flip='both'), 1.5))
        # Both flips: each quadrant takes the diagonally opposite one.
        for got, want in [(both['tl'], plain['br']), (both['br'], plain['tl']),
                          (both['tr'], plain['bl']), (both['bl'], plain['tr'])]:
            for a, b in zip(got, want):
                self.assertLessEqual(abs(a - b), 25)
        self.assertTrue(_is_green(both['bl']))
        self.assertGreater(both['bl'][1], 180)


if __name__ == '__main__':
    unittest.main()
