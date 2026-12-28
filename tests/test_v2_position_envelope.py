"""V2 position envelope tests (fusion-v2-position-envelope).

V2 image layers had a fixed x/y for their whole life: an overlay
could fade and change opacity over time but never move. Now each
layer admits a position_envelope of 2-32 keyframes {'t', 'x', 'y'}
(first at t=0, x/y in 0-1) that REPLACES the fixed position over
time, shaped per segment by position_envelope_curve from the same
FADE_CURVES family as every other envelope in the house. The render
applies it through per-frame overlay x/y expressions in absolute
time t; layer_position_at gives the same position for preview.
Without an envelope the overlay string is byte-identical to before
and the envelope keys do not appear in the project.
"""
from __future__ import annotations

import math
import shutil
import struct
import subprocess
import tempfile
import unittest
import zlib
from pathlib import Path

from fusion.composition_layers import (
    FADE_CURVES, compose_layers, layer_position_at, position_at,
    position_envelope_expressions, validate_layers,
)
from fusion.studio_model import StudioDocument
from fusion.project import create_project


def _run(args):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE).stdout


def _png(path, color=(250, 25, 35), width=96, height=64):
    def chunk(name, data):
        return (struct.pack('>I', len(data)) + name + data +
                struct.pack('>I', zlib.crc32(name + data) & 0xffffffff))
    pixels = (bytes([0]) + bytes([*color, 255]) * width) * height
    path.write_bytes(
        b'\x89PNG\r\n\x1a\n' +
        chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 6, 0, 0, 0)) +
        chunk(b'IDAT', zlib.compress(pixels, 9)) + chunk(b'IEND', b''))


def _pixel_at(video, time, x, y):
    raw = _run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin',
                '-ss', str(time), '-i', str(video), '-vf',
                f'crop=2:2:{x}:{y},format=rgb24',
                '-frames:v', '1', '-f', 'rawvideo', 'pipe:1'])
    return raw[:3]


ENVELOPE = [{'t': 0, 'x': 0, 'y': 0}, {'t': 2, 'x': 1, 'y': 1},
            {'t': 3, 'x': 0.5, 'y': 0.5}]


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'Requires FFmpeg')
class V2PositionEnvelopeTests(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.image = Path(self._dir.name) / 'banner.png'
        _png(self.image)

    def tearDown(self):
        self._dir.cleanup()

    def _layers(self, **extra):
        raw = {'path': str(self.image), 'start': 1, 'end': 4,
               'width': .35, 'x': .5, 'y': .5, 'opacity': 1,
               'position_envelope': ENVELOPE}
        raw.update(extra)
        return validate_layers({'images': [raw]}, 5)

    def test_default_curve_linear_and_envelope_absent_without_request(self):
        entry = self._layers()['images'][0]
        self.assertEqual(entry['position_envelope_curve'], 'linear')
        self.assertEqual(entry['position_envelope'],
                         [{'t': 0.0, 'x': 0.0, 'y': 0.0},
                          {'t': 2.0, 'x': 1.0, 'y': 1.0},
                          {'t': 3.0, 'x': 0.5, 'y': 0.5}])
        plain = validate_layers({'images': [{
            'path': str(self.image), 'start': 0, 'end': 3,
            'width': .35, 'x': .5, 'y': .5, 'opacity': .5}]},
            5)['images'][0]
        self.assertEqual(plain['position_envelope_curve'], 'linear')
        self.assertNotIn('position_envelope', plain)

    def test_invalid_envelopes_rejected(self):
        bad = [
            [{'t': 0, 'x': 0, 'y': 0}],
            [{'t': 0.5, 'x': 0, 'y': 0}, {'t': 2, 'x': 1, 'y': 1}],
            [{'t': 0, 'x': 0, 'y': 0}, {'t': 0, 'x': 1, 'y': 1}],
            [{'t': 0, 'x': 0, 'y': 0}, {'t': 9, 'x': 1, 'y': 1}],
            [{'t': 0, 'x': 0, 'y': 0}, {'t': 2, 'x': 1.5, 'y': 1}],
            [{'t': 0, 'x': 0, 'y': -0.1}, {'t': 2, 'x': 1, 'y': 1}],
            [{'t': 0, 'x': 0}, {'t': 2, 'x': 1, 'y': 1}],
            'not-a-list',
        ]
        for envelope in bad:
            with self.assertRaises(ValueError, msg=repr(envelope)):
                self._layers(position_envelope=envelope)

    def test_invalid_curves_rejected(self):
        for curve in ['wobbly', 'LINEAR', 3, True, '']:
            with self.assertRaises(ValueError, msg=repr(curve)):
                self._layers(position_envelope_curve=curve)
            with self.assertRaises(ValueError, msg=repr(curve)):
                position_at(ENVELOPE, 1, curve=curve)

    def test_position_at_linear_and_curved(self):
        env = [{'t': 0.0, 'x': 0.0, 'y': 1.0},
               {'t': 2.0, 'x': 1.0, 'y': 0.0}]
        self.assertEqual(position_at(env, 1), (0.5, 0.5))
        self.assertEqual(position_at(env, 1, curve='exponential'),
                         (0.25, 0.75))
        self.assertEqual(position_at(env, 0.5, curve='logarithmic'),
                         (0.5, 0.5))
        for curve in FADE_CURVES:
            self.assertEqual(position_at(env, 0, curve=curve), (0.0, 1.0))
            self.assertEqual(position_at(env, 2, curve=curve), (1.0, 0.0))
            self.assertEqual(position_at(env, 99, curve=curve), (1.0, 0.0))
        self.assertEqual(position_at(None, 1, base_x=.3, base_y=.7),
                         (0.3, 0.7))
        # Second segment midpoint falling 1 -> 0.5 on both axes.
        self.assertEqual(position_at(ENVELOPE, 2.5), (0.75, 0.75))
        self.assertEqual(position_at(ENVELOPE, 2.5,
                                     curve='exponential'), (0.875, 0.875))

    def test_linear_expression_byte_identical_and_curved_shapes(self):
        x_expr, y_expr = position_envelope_expressions(ENVELOPE, start=1)
        self.assertEqual(
            x_expr,
            'if(lt((t-1.0000),2.0000),'
            '(0.0000+(1.0000-0.0000)*((t-1.0000)-0.0000)/2.0000),'
            'if(lt((t-1.0000),3.0000),'
            '(1.0000+(0.5000-1.0000)*((t-1.0000)-2.0000)/1.0000),'
            '0.5000))')
        self.assertEqual(
            position_envelope_expressions(ENVELOPE, start=1,
                                          curve='linear'),
            (x_expr, y_expr))
        curved_x, _ = position_envelope_expressions(
            ENVELOPE, start=1, curve='exponential')
        self.assertIn('pow(', curved_x)
        smooth_x, _ = position_envelope_expressions(
            ENVELOPE, start=1, curve='smooth')
        self.assertIn('(3-2*(', smooth_x)

    def test_layer_position_at_absolute_time(self):
        layer = self._layers()['images'][0]
        # Outside the layer window the fixed position is reported.
        self.assertEqual(layer_position_at(layer, 0.5), (0.5, 0.5))
        self.assertEqual(layer_position_at(layer, 4.5), (0.5, 0.5))
        # Local t=1 (abs 2): halfway from (0,0) to (1,1).
        self.assertEqual(layer_position_at(layer, 2), (0.5, 0.5))
        curved = self._layers(
            position_envelope_curve='exponential')['images'][0]
        self.assertEqual(layer_position_at(curved, 2), (0.25, 0.25))

    def test_compose_chain_moves_overlay_and_static_is_unchanged(self):
        cmd, filters = [], []
        compose_layers(cmd, filters, '[0:v]', '[0:a]', first_input=1,
                       layers=self._layers(), width=320, height=180)
        self.assertIn("overlay=x='(W-w)*(", filters[1])
        self.assertIn("if(lt((t-1.0000),2.0000)", filters[1])
        plain = validate_layers({'images': [{
            'path': str(self.image), 'start': 1, 'end': 4,
            'width': .35, 'x': .5, 'y': .5, 'opacity': 1}]}, 5)
        cmd, filters = [], []
        compose_layers(cmd, filters, '[0:v]', '[0:a]', first_input=1,
                       layers=plain, width=320, height=180)
        self.assertIn('overlay=x=(W-w)*0.5000:y=(H-h)*0.5000',
                      filters[1])

    def test_add_image_transports_envelope(self):
        root = Path(self._dir.name)
        source = root / 'original.mp4'
        _run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin',
              '-y', '-f', 'lavfi', '-i', 'color=c=blue:s=320x180:r=15:d=3',
              '-f', 'lavfi', '-i',
              'sine=frequency=220:sample_rate=48000:duration=3',
              '-c:v', 'mpeg4', '-q:v', '5', '-c:a', 'aac', '-shortest',
              str(source)])
        folder, _ = create_project(root / 'work', 'V2 position',
                                   str(source), profile='freefire_short',
                                   platform='youtube')
        doc = StudioDocument(folder)
        doc.add_image(str(self.image), start=0, end=3,
                      position_envelope=ENVELOPE,
                      position_envelope_curve='smooth')
        entry = doc.layers['images'][0]
        self.assertEqual(entry['position_envelope'][1],
                         {'t': 2.0, 'x': 1.0, 'y': 1.0})
        self.assertEqual(entry['position_envelope_curve'], 'smooth')
        validated = validate_layers(doc.layers, 3)['images'][0]
        self.assertEqual(validated['position_envelope_curve'], 'smooth')
        doc.update_layer('images', 0,
                         position_envelope=[{'t': 0, 'x': 1, 'y': 1},
                                            {'t': 3, 'x': 1, 'y': 1}])
        self.assertEqual(doc.layers['images'][0]['position_envelope'][0],
                         {'t': 0.0, 'x': 1.0, 'y': 1.0})

    def _render(self, name, **extra):
        raw = {'path': str(self.image), 'start': 0, 'end': 3,
               'width': .35, 'x': .5, 'y': .5, 'opacity': 1,
               'position_envelope': [{'t': 0, 'x': 0, 'y': .5},
                                     {'t': 3, 'x': 1, 'y': .5}]}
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

    def test_real_render_overlay_moves_left_to_right(self):
        moving = self._render('moving.mp4')
        # Early: overlay hugs the left edge; late: the right edge.
        early_left = _pixel_at(moving, 0.3, 30, 88)
        early_right = _pixel_at(moving, 0.3, 288, 88)
        late_left = _pixel_at(moving, 2.7, 30, 88)
        late_right = _pixel_at(moving, 2.7, 288, 88)
        self.assertGreater(early_left[0], 200)
        self.assertGreater(early_right[2], 200)
        self.assertGreater(late_left[2], 200)
        self.assertGreater(late_right[0], 200)

    def test_real_render_exponential_lags_linear(self):
        linear = self._render('linear.mp4')
        curved = self._render('exp.mp4',
                              position_envelope_curve='exponential')
        # At mid-time linear is centered (x offset ~104..216),
        # exponential lags at progress .25 (offset ~52..164).
        lin_mid = _pixel_at(linear, 1.5, 200, 88)
        exp_mid = _pixel_at(curved, 1.5, 200, 88)
        exp_left = _pixel_at(curved, 1.5, 70, 88)
        self.assertGreater(lin_mid[0], 200)
        self.assertGreater(exp_mid[2], 200)
        self.assertGreater(exp_left[0], 200)


if __name__ == '__main__':
    unittest.main()
