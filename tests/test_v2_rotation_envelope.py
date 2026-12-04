"""V2 rotation-envelope tests (fusion-v2-rotation-envelope).

V2 image layers had a fixed rotation for the whole layer
(fusion-v2-rotation) and envelopes for opacity, position and flip,
but the angle could not change mid-layer. The rotation ENVELOPE was
declared blocked because the FFmpeg `rotate` filter with a per-frame
angle renders a swept union of every intermediate angle (measured in
fusion-v2-rotation: a 3,072 px bar grew to 6,768 px). A raw probe on
this FFmpeg 6.1.1 found the clean route the flip envelope already
uses: a `geq` coordinate rotation on a transparent diagonal canvas
keeps the bar's pixel count stable (~2,850 of 3,072 at every angle,
compression/interpolation edges), evolves its bbox 96x32 -> ~87x88
-> 34x96 over 0->90 degrees, and moves the left-side marker dot to
the top (clockwise, the house convention).

Now each layer admits `rotation_envelope`: 2-32 keyframes
{'t', 'rotation'} (t from the layer start, first at t=0, strictly
increasing, rotation -180..180) with an optional
`rotation_envelope_curve` from the FADE_CURVES family ('linear' by
default). The envelope REPLACES the fixed rotation over time, as the
opacity envelope replaces the fixed opacity. Without an envelope the
layer chain is byte-identical to before and the key does not appear
in the project. `layer_rotation_at` gives the same effective angle
for preview. The SIZE envelope stays blocked (scale eval=frame does
not re-evaluate w/h, measured in fusion-v2-rotation).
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
    compose_layers, layer_rotation_at, rotation_at,
    rotation_envelope_expression, validate_layers,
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
    return _run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin',
                 '-ss', str(time), '-i', str(video), '-vf', 'format=rgb24',
                 '-frames:v', '1', '-f', 'rawvideo', 'pipe:1'])


def _red_stats(raw, width=320, height=180):
    xs, ys, n = [], [], 0
    for y in range(height):
        for x in range(width):
            i = (y * width + x) * 3
            if raw[i] > 200 and raw[i + 1] < 100 and raw[i + 2] < 100:
                xs.append(x); ys.append(y); n += 1
    return n, (min(xs), max(xs), min(ys), max(ys))


def _white_center(raw, width=320, height=180):
    pts = []
    for y in range(height):
        for x in range(width):
            i = (y * width + x) * 3
            if raw[i] > 200 and raw[i + 1] > 200 and raw[i + 2] > 200:
                pts.append((x, y))
    if not pts:
        return None
    return (sum(p[0] for p in pts) / len(pts),
            sum(p[1] for p in pts) / len(pts))


ENV = [{'t': 0, 'rotation': 0}, {'t': 3, 'rotation': 90}]


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'Requires FFmpeg')
class V2RotationEnvelopeTests(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.image = Path(self._dir.name) / 'bar.png'
        _png(self.image, dot=True)

    def tearDown(self):
        self._dir.cleanup()

    def _layers(self, **extra):
        raw = {'path': str(self.image), 'start': 1, 'end': 4,
               'width': .35, 'x': .5, 'y': .5, 'opacity': 1}
        raw.update(extra)
        return validate_layers({'images': [raw]}, 5)

    def test_envelope_canonical_and_absent_by_default(self):
        plain = self._layers()['images'][0]
        self.assertNotIn('rotation_envelope', plain)
        self.assertEqual(plain['rotation_envelope_curve'], 'linear')
        entry = self._layers(rotation_envelope=ENV)['images'][0]
        self.assertEqual(entry['rotation_envelope'], ENV)
        curved = self._layers(
            rotation_envelope=ENV,
            rotation_envelope_curve='smooth')['images'][0]
        self.assertEqual(curved['rotation_envelope_curve'], 'smooth')

    def test_invalid_envelopes_rejected(self):
        bad = [
            [{'t': 0, 'rotation': 0}],                              # <2
            [{'t': .5, 'rotation': 0}, {'t': 1, 'rotation': 9}],    # first != 0
            [{'t': 0, 'rotation': 0}, {'t': 0, 'rotation': 9}],     # not increasing
            [{'t': 0, 'rotation': 0}, {'t': 9, 'rotation': 9}],     # beyond layer
            [{'t': 0, 'rotation': 0}, {'t': 1, 'rotation': 181}],   # out of range
            [{'t': 0, 'rotation': 0}, 'x'],                         # non-dict
        ]
        for env in bad:
            with self.assertRaises(ValueError, msg=repr(env)):
                self._layers(rotation_envelope=env)
        with self.assertRaises(ValueError):
            self._layers(rotation_envelope=ENV,
                         rotation_envelope_curve='wobbly')

    def test_rotation_at_interpolates_and_curves(self):
        self.assertEqual(rotation_at(ENV, 0), 0.0)
        self.assertEqual(rotation_at(ENV, 1.5), 45.0)
        self.assertEqual(rotation_at(ENV, 3), 90.0)
        self.assertEqual(rotation_at(ENV, 9), 90.0)
        self.assertEqual(rotation_at(None, 1.5, base_rotation=30), 30)
        # exponential shapes progress: frac .5 -> .25 -> 22.5 degrees
        self.assertEqual(rotation_at(ENV, 1.5, curve='exponential'), 22.5)
        # every curve keeps the keyframe values at the endpoints
        for curve in ('linear', 'exponential', 'logarithmic', 'smooth'):
            self.assertEqual(rotation_at(ENV, 0, curve=curve), 0.0)
            self.assertEqual(rotation_at(ENV, 3, curve=curve), 90.0)

    def test_expression_is_piecewise_in_radians(self):
        expr = rotation_envelope_expression(ENV, start=1)
        self.assertIn('if(lt((T-1.0000),3.0000)', expr)
        self.assertIn('1.5708', expr)  # 90 degrees in radians
        plain = rotation_envelope_expression(ENV)
        self.assertIn('if(lt(T,3.0000)', plain)

    def test_layer_rotation_at_envelope_wins(self):
        layer = self._layers(rotation=10,
                             rotation_envelope=ENV)['images'][0]
        self.assertEqual(layer_rotation_at(layer, 0.5), 0.0)   # outside
        self.assertEqual(layer_rotation_at(layer, 1), 0.0)     # t=0 local
        self.assertEqual(layer_rotation_at(layer, 2.5), 45.0)  # midpoint
        self.assertEqual(layer_rotation_at(layer, 4), 90.0)    # end
        self.assertEqual(layer_rotation_at(layer, 4.5), 0.0)   # outside
        fixed = self._layers(rotation=10)['images'][0]
        self.assertEqual(layer_rotation_at(fixed, 2.5), 10.0)

    def test_compose_chain_uses_geq_not_rotate_filter(self):
        cmd, filters = [], []
        compose_layers(cmd, filters, '[0:v]', '[0:a]', first_input=1,
                       layers=self._layers(rotation_envelope=ENV),
                       width=320, height=180)
        self.assertIn('pad=', filters[0])
        self.assertIn('geq=', filters[0])
        self.assertNotIn('rotate=a=', filters[0])
        self.assertIn('-w/2', filters[1])
        cmd, filters = [], []
        compose_layers(cmd, filters, '[0:v]', '[0:a]', first_input=1,
                       layers=self._layers(), width=320, height=180)
        self.assertNotIn('geq', filters[0])
        self.assertNotIn('pad=', filters[0])
        self.assertIn('overlay=x=(W-w)*0.5000:y=(H-h)*0.5000',
                      filters[1])

    def test_composes_with_position_envelope(self):
        layers = self._layers(
            rotation_envelope=ENV,
            position_envelope=[{'t': 0, 'x': 0, 'y': .5},
                               {'t': 3, 'x': 1, 'y': .5}])
        cmd, filters = [], []
        compose_layers(cmd, filters, '[0:v]', '[0:a]', first_input=1,
                       layers=layers, width=320, height=180)
        self.assertIn('geq=', filters[0])
        self.assertIn('if(lt((t-1.0000),3.0000)', filters[1])
        self.assertIn('-w/2', filters[1])

    def test_add_image_transports_envelope(self):
        root = Path(self._dir.name)
        source = root / 'original.mp4'
        _run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin',
              '-y', '-f', 'lavfi', '-i', 'color=c=blue:s=320x180:r=15:d=3',
              '-f', 'lavfi', '-i',
              'sine=frequency=220:sample_rate=48000:duration=3',
              '-c:v', 'mpeg4', '-q:v', '5', '-c:a', 'aac', '-shortest',
              str(source)])
        folder, _ = create_project(root / 'work', 'V2 rotation env',
                                   str(source), profile='freefire_short',
                                   platform='youtube')
        doc = StudioDocument(folder)
        doc.add_image(str(self.image), start=0, end=3,
                      rotation_envelope=ENV,
                      rotation_envelope_curve='smooth')
        self.assertEqual(doc.layers['images'][0]['rotation_envelope'], ENV)
        validated = validate_layers(doc.layers, 3)['images'][0]
        self.assertEqual(validated['rotation_envelope'], ENV)
        self.assertEqual(validated['rotation_envelope_curve'], 'smooth')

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

    def test_real_render_rotates_without_sweep(self):
        video = self._render('env.mp4', rotation_envelope=ENV)
        n0, b0 = _red_stats(_frame(video, 0.2))
        self.assertGreater(b0[1] - b0[0], 100)       # still wide
        self.assertLess(b0[3] - b0[2], 60)           # still flat
        n45, b45 = _red_stats(_frame(video, 1.5))
        self.assertGreater(b45[1] - b45[0], 85)      # diagonal bbox
        self.assertGreater(b45[3] - b45[2], 85)
        # the rotate-filter sweep measured 5,213 px for a 3,072 px bar
        # at ~45 degrees; a clean rotation keeps the area ~constant
        self.assertLess(n45, 5600)
        self.assertGreater(n45, 3000)
        n90, b90 = _red_stats(_frame(video, 2.9))
        self.assertLessEqual(abs((b90[1] - b90[0] + 1) - 38), 4)
        self.assertLessEqual(abs((b90[3] - b90[2] + 1) - 112), 4)
        self.assertLessEqual(abs((b90[0] + b90[1]) // 2 - 160), 3)
        self.assertLessEqual(abs((b90[2] + b90[3]) // 2 - 90), 3)
        # clockwise: the left-side white dot ends up at the TOP
        wc = _white_center(_frame(video, 2.9))
        self.assertIsNotNone(wc)
        self.assertLess(wc[1], 55)
        self.assertLessEqual(abs(wc[0] - 160), 12)


if __name__ == '__main__':
    unittest.main()
