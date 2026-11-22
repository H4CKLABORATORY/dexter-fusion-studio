"""V2 size-envelope tests (fusion-v2-size-envelope).

V2 image layers had a fixed width for the whole layer and envelopes
for opacity, position, flip and rotation, but the size could not
change mid-layer. The SIZE envelope was declared blocked because the
FFmpeg `scale` filter with eval=frame does not re-evaluate w/h
between frames (measured in fusion-v2-rotation). A raw probe on this
FFmpeg 6.1.1 found the clean route the flip/rotation envelopes
already use: `geq` coordinate sampling. The layer is scaled ONCE to
the envelope's widest keyframe on a fixed canvas; per frame, geq
samples the source around the center at (X-cx)/f with an explicit
bounds guard -- geq clamps out-of-range coordinates to the edge, so
without the guard a f=0.5 shrink still paints the full canvas
(measured raw). With the guard: f=1 -> bbox 112x38, f=0.5 -> 56x18
with the center exact, switching exactly at the keyframe time.

Now each layer admits `size_envelope`: 2-32 keyframes {'t', 'width'}
(t from the layer start, first at t=0, strictly increasing, width in
the fixed-width range .04..85) with an optional
`size_envelope_curve` from the FADE_CURVES family ('linear' by
default). The envelope REPLACES the fixed width over time, as the
opacity envelope replaces the fixed opacity. Placement is
center-anchored (the point x/y fixes is the image center, as with
rotation), so a shrinking layer stays centered. Without an envelope
the layer chain is byte-identical to before and the key does not
appear in the project. `layer_width_at` gives the same effective
width for preview.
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
    compose_layers, layer_width_at, size_at, size_envelope_expression,
    validate_layers,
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


ENV = [{'t': 0, 'width': .35}, {'t': 3, 'width': .175}]


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'Requires FFmpeg')
class V2SizeEnvelopeTests(unittest.TestCase):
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
        self.assertNotIn('size_envelope', plain)
        self.assertEqual(plain['size_envelope_curve'], 'linear')
        entry = self._layers(size_envelope=ENV)['images'][0]
        self.assertEqual(entry['size_envelope'], ENV)
        curved = self._layers(
            size_envelope=ENV, size_envelope_curve='smooth')['images'][0]
        self.assertEqual(curved['size_envelope_curve'], 'smooth')

    def test_invalid_envelopes_rejected(self):
        bad = [
            [{'t': 0, 'width': .3}],                            # <2
            [{'t': .5, 'width': .3}, {'t': 1, 'width': .2}],    # first != 0
            [{'t': 0, 'width': .3}, {'t': 0, 'width': .2}],     # not increasing
            [{'t': 0, 'width': .3}, {'t': 9, 'width': .2}],     # beyond layer
            [{'t': 0, 'width': .3}, {'t': 1, 'width': .9}],     # out of range
            [{'t': 0, 'width': .3}, {'t': 1, 'width': .01}],    # below range
            [{'t': 0, 'width': .3}, 'x'],                       # non-dict
        ]
        for env in bad:
            with self.assertRaises(ValueError, msg=repr(env)):
                self._layers(size_envelope=env)
        with self.assertRaises(ValueError):
            self._layers(size_envelope=ENV, size_envelope_curve='wobbly')

    def test_size_at_interpolates_and_curves(self):
        self.assertEqual(size_at(ENV, 0), .35)
        self.assertEqual(size_at(ENV, 1.5), .2625)
        self.assertEqual(size_at(ENV, 3), .175)
        self.assertEqual(size_at(ENV, 9), .175)
        self.assertEqual(size_at(None, 1.5, base_width=.2), .2)
        # exponential shapes progress: frac .5 -> .25
        self.assertEqual(size_at(ENV, 1.5, curve='exponential'), .3062)
        # every curve keeps the keyframe values at the endpoints
        for curve in ('linear', 'exponential', 'logarithmic', 'smooth'):
            self.assertEqual(size_at(ENV, 0, curve=curve), .35)
            self.assertEqual(size_at(ENV, 3, curve=curve), .175)

    def test_expression_is_piecewise_in_t(self):
        expr = size_envelope_expression(ENV, start=1)
        self.assertIn('if(lt((T-1.0000),3.0000)', expr)
        self.assertIn('0.1750', expr)
        plain = size_envelope_expression(ENV)
        self.assertIn('if(lt(T,3.0000)', plain)

    def test_layer_width_at_envelope_wins(self):
        layer = self._layers(width=.2, size_envelope=ENV)['images'][0]
        self.assertEqual(layer_width_at(layer, 0.5), .2)     # outside
        self.assertEqual(layer_width_at(layer, 1), .35)      # t=0 local
        self.assertEqual(layer_width_at(layer, 2.5), .2625)  # midpoint
        self.assertEqual(layer_width_at(layer, 4), .175)     # end
        self.assertEqual(layer_width_at(layer, 4.5), .2)     # outside
        fixed = self._layers(width=.2)['images'][0]
        self.assertEqual(layer_width_at(fixed, 2.5), .2)

    def test_compose_chain_scales_to_max_and_samples_geq(self):
        cmd, filters = [], []
        compose_layers(cmd, filters, '[0:v]', '[0:a]', first_input=1,
                       layers=self._layers(width=.2, size_envelope=ENV),
                       width=320, height=180)
        # scaled once to the MAX keyframe width (.35 of 320 = 112),
        # not to the fixed width (.2 of 320 = 64)
        self.assertIn('scale=112:-2', filters[0])
        self.assertIn('geq=', filters[0])
        self.assertIn('1-lt(', filters[0])  # the bounds guard
        self.assertIn('-w/2', filters[1])   # center-anchored placement
        cmd, filters = [], []
        compose_layers(cmd, filters, '[0:v]', '[0:a]', first_input=1,
                       layers=self._layers(), width=320, height=180)
        self.assertNotIn('geq', filters[0])
        self.assertIn('overlay=x=(W-w)*0.5000:y=(H-h)*0.5000',
                      filters[1])

    def test_composes_with_position_envelope(self):
        layers = self._layers(
            size_envelope=ENV,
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
        folder, _ = create_project(root / 'work', 'V2 size env',
                                   str(source), profile='freefire_short',
                                   platform='youtube')
        doc = StudioDocument(folder)
        doc.add_image(str(self.image), start=0, end=3,
                      size_envelope=ENV, size_envelope_curve='smooth')
        self.assertEqual(doc.layers['images'][0]['size_envelope'], ENV)
        validated = validate_layers(doc.layers, 3)['images'][0]
        self.assertEqual(validated['size_envelope'], ENV)
        self.assertEqual(validated['size_envelope_curve'], 'smooth')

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

    def test_real_render_shrinks_around_center(self):
        video = self._render('env.mp4', size_envelope=ENV)
        n0, b0 = _red_stats(_frame(video, 0.2))
        self.assertGreater(b0[1] - b0[0], 100)       # near full width
        self.assertLess(b0[3] - b0[2], 45)           # still flat
        n1, b1 = _red_stats(_frame(video, 2.9))
        w1 = b1[1] - b1[0] + 1
        h1 = b1[3] - b1[2] + 1
        self.assertGreaterEqual(w1, 48)              # ~half of 112
        self.assertLessEqual(w1, 66)
        self.assertGreaterEqual(h1, 13)
        self.assertLessEqual(h1, 24)
        # center-anchored: the shrunk bar stays on the frame center
        self.assertLessEqual(abs((b1[0] + b1[1]) // 2 - 160), 3)
        self.assertLessEqual(abs((b1[2] + b1[3]) // 2 - 90), 3)
        # area roughly quarters (half width x half height), no smear
        self.assertLess(n1, n0 * .45)
        self.assertGreater(n1, 400)


if __name__ == '__main__':
    unittest.main()
