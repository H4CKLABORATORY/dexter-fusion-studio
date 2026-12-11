"""V2 flip-envelope tests (fusion-v2-flip-envelope).

V2 image layers had a fixed flip for the whole layer (fusion-v2-flip)
and envelopes for opacity and position, but the mirror could not
change mid-layer: an overlay that had to un-mirror at a moment (a
logo reveal, a before/after) needed two separate layers. Now each
layer admits `flip_envelope`: 2-32 keyframes {'t', 'flip'} (t from
the layer start, first at t=0, strictly increasing) with STEP
interpolation -- a flip is discrete, so each keyframe's mode holds
until the next keyframe. The envelope REPLACES the fixed flip, as
the opacity envelope replaces the fixed opacity. The render applies
it for real per frame with a geq coordinate mirror (hflip/vflip have
no per-frame eval; a raw probe on this FFmpeg 6.1.1 measured the geq
mirror switching cleanly at the keyframe time). Without an envelope
the layer chain is byte-identical to before and the key does not
appear in the project. `layer_flip_at` gives the same effective flip
for preview.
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
    compose_layers, flip_at, flip_envelope_expressions, layer_flip_at,
    validate_layers,
)
from fusion.studio_model import StudioDocument
from fusion.project import create_project


def _run(args):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE).stdout


def _png(path, width=96, height=32):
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


ENV = [{'t': 0, 'flip': 'none'}, {'t': 1, 'flip': 'horizontal'},
       {'t': 2, 'flip': 'vertical'}]


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'Requires FFmpeg')
class V2FlipEnvelopeTests(unittest.TestCase):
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

    def test_envelope_canonical_and_absent_by_default(self):
        plain = self._layers()['images'][0]
        self.assertNotIn('flip_envelope', plain)
        entry = self._layers(flip_envelope=ENV)['images'][0]
        self.assertEqual(entry['flip_envelope'], ENV)

    def test_invalid_envelopes_rejected(self):
        bad = [
            [{'t': 0, 'flip': 'none'}],                          # <2
            [{'t': .5, 'flip': 'none'}, {'t': 1, 'flip': 'both'}],  # first != 0
            [{'t': 0, 'flip': 'none'}, {'t': 0, 'flip': 'both'}],   # not increasing
            [{'t': 0, 'flip': 'none'}, {'t': 9, 'flip': 'both'}],   # beyond layer
            [{'t': 0, 'flip': 'none'}, {'t': 1, 'flip': 'diag'}],   # bad mode
            [{'t': 0, 'flip': 'none'}, 'x'],                     # non-dict
            [{'t': 0, 'flip': 'none'}] * 33,                     # >32
        ]
        for env in bad:
            with self.assertRaises(ValueError, msg=repr(env)[:60]):
                self._layers(flip_envelope=env)

    def test_flip_at_step_semantics(self):
        self.assertEqual(flip_at(None, 1.5, base_flip='both'), 'both')
        self.assertEqual(flip_at(ENV, 0), 'none')
        self.assertEqual(flip_at(ENV, .999), 'none')
        self.assertEqual(flip_at(ENV, 1), 'horizontal')
        self.assertEqual(flip_at(ENV, 1.999), 'horizontal')
        self.assertEqual(flip_at(ENV, 2), 'vertical')
        self.assertEqual(flip_at(ENV, 99), 'vertical')

    def test_layer_flip_at_envelope_replaces_fixed(self):
        layer = self._layers(flip='both', flip_envelope=ENV)['images'][0]
        self.assertEqual(layer_flip_at(layer, .5), 'none')    # outside window
        self.assertEqual(layer_flip_at(layer, 1), 'none')     # kf0, not fixed 'both'
        self.assertEqual(layer_flip_at(layer, 2), 'horizontal')
        self.assertEqual(layer_flip_at(layer, 3.5), 'vertical')
        self.assertEqual(layer_flip_at(layer, 4.5), 'none')   # outside window

    def test_expressions_switch_by_local_time(self):
        h_expr, v_expr = flip_envelope_expressions(ENV, start=1)
        self.assertIn('if(lt((T-1.0000),2.0000)', h_expr)
        self.assertIn('if(lt((T-1.0000),1.0000)', v_expr)

    def test_compose_chain_envelope_uses_geq_mirror(self):
        cmd, filters = [], []
        compose_layers(cmd, filters, '[0:v]', '[0:a]', first_input=1,
                       layers=self._layers(flip_envelope=ENV),
                       width=320, height=180)
        self.assertIn('W-1-X', filters[0])
        self.assertNotIn('hflip', filters[0])
        self.assertNotIn('vflip', filters[0])
        cmd, filters = [], []
        compose_layers(cmd, filters, '[0:v]', '[0:a]', first_input=1,
                       layers=self._layers(), width=320, height=180)
        self.assertNotIn('W-1-X', filters[0])

    def test_add_image_transports_envelope(self):
        root = Path(self._dir.name)
        source = root / 'original.mp4'
        _run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin',
              '-y', '-f', 'lavfi', '-i', 'color=c=blue:s=320x180:r=15:d=3',
              '-f', 'lavfi', '-i',
              'sine=frequency=220:sample_rate=48000:duration=3',
              '-c:v', 'mpeg4', '-q:v', '5', '-c:a', 'aac', '-shortest',
              str(source)])
        folder, _ = create_project(root / 'work', 'V2 flip env',
                                   str(source), profile='freefire_short',
                                   platform='youtube')
        doc = StudioDocument(folder)
        doc.add_image(str(self.image), start=0, end=3, flip_envelope=ENV)
        self.assertEqual(doc.layers['images'][0]['flip_envelope'], ENV)
        validated = validate_layers(doc.layers, 3)['images'][0]
        self.assertEqual(validated['flip_envelope'], ENV)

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

    def test_real_render_switches_mirror_at_keyframe(self):
        env = [{'t': 0, 'flip': 'none'}, {'t': 1.5, 'flip': 'horizontal'}]
        video = self._render('env.mp4', flip_envelope=env)
        before = _quadrants(_frame(video, .75))
        self.assertTrue(_is_red(before['tl']))
        self.assertTrue(_is_green(before['tr']))
        after = _quadrants(_frame(video, 2.25))
        self.assertTrue(_is_green(after['tl']))
        self.assertTrue(_is_red(after['tr']))

    def test_real_render_vertical_step(self):
        env = [{'t': 0, 'flip': 'none'}, {'t': 1.5, 'flip': 'vertical'}]
        plain = _quadrants(_frame(self._render('plain.mp4'), 2.25))
        vert = _quadrants(_frame(self._render('venv.mp4', flip_envelope=env), 2.25))
        for got, want in [(vert['tl'], plain['bl']), (vert['bl'], plain['tl'])]:
            for a, b in zip(got, want):
                self.assertLessEqual(abs(a - b), 25)


if __name__ == '__main__':
    unittest.main()
