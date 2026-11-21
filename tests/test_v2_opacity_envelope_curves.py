"""V2 opacity envelope curve tests (fusion-v2-opacity-envelope-curves).

The opacity envelope interpolated linearly between keyframes and a
requested curve was dropped without a trace. Now each segment's 0..1
progress is shaped by the layer's opacity_envelope_curve, reusing the
fade-curve family (linear/exponential/logarithmic/smooth): 'linear'
(the default) is exactly the pre-curve behaviour in value, expression
and render, and preview agrees via layer_opacity_at.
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
    FADE_CURVES, compose_layers, layer_opacity_at, opacity_at,
    opacity_envelope_expression, validate_layers,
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


def _pixel(video, time):
    raw = _run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin',
                '-ss', str(time), '-i', str(video), '-vf',
                'crop=2:2:(iw-2)/2:(ih-2)/2,format=rgb24',
                '-frames:v', '1', '-f', 'rawvideo', 'pipe:1'])
    return raw[:3]


ENVELOPE = [{'t': 0, 'opacity': 0}, {'t': 2, 'opacity': 1},
            {'t': 3, 'opacity': 0}]


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'Requires FFmpeg')
class V2OpacityEnvelopeCurvesTests(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.image = Path(self._dir.name) / 'banner.png'
        _png(self.image)

    def tearDown(self):
        self._dir.cleanup()

    def _layers(self, **extra):
        raw = {'path': str(self.image), 'start': 1, 'end': 4,
               'width': .35, 'x': .5, 'y': .5, 'opacity': 1,
               'opacity_envelope': ENVELOPE}
        raw.update(extra)
        return validate_layers({'images': [raw]}, 5)

    def test_default_curve_is_linear_and_always_present(self):
        entry = self._layers()['images'][0]
        self.assertEqual(entry['opacity_envelope_curve'], 'linear')
        plain = validate_layers({'images': [{
            'path': str(self.image), 'start': 0, 'end': 3,
            'width': .35, 'x': .5, 'y': .5, 'opacity': .5}]},
            5)['images'][0]
        self.assertEqual(plain['opacity_envelope_curve'], 'linear')
        self.assertNotIn('opacity_envelope', plain)

    def test_explicit_curve_is_canonicalized(self):
        entry = self._layers(
            opacity_envelope_curve='exponential')['images'][0]
        self.assertEqual(entry['opacity_envelope_curve'], 'exponential')
        self.assertIn('exponential', FADE_CURVES)

    def test_invalid_curves_rejected(self):
        bad = ['wobbly', 'LINEAR', 3, True, '']
        for curve in bad:
            with self.assertRaises(ValueError, msg=repr(curve)):
                self._layers(opacity_envelope_curve=curve)
            with self.assertRaises(ValueError, msg=repr(curve)):
                opacity_at(ENVELOPE, 1, curve=curve)

    def test_opacity_at_shapes_segment_progress(self):
        env = [{'t': 0.0, 'opacity': 0.0}, {'t': 2.0, 'opacity': 1.0}]
        self.assertEqual(opacity_at(env, 1), 0.5)
        self.assertEqual(opacity_at(env, 1, curve='exponential'), 0.25)
        self.assertAlmostEqual(opacity_at(env, 1, curve='logarithmic'),
                               round(math.sqrt(0.5), 4))
        self.assertEqual(opacity_at(env, 1, curve='smooth'), 0.5)
        self.assertEqual(opacity_at(env, 0.5, curve='exponential'), 0.0625)
        self.assertEqual(opacity_at(env, 0.5, curve='logarithmic'), 0.5)

    def test_opacity_at_endpoints_preserved_for_all_curves(self):
        env = [{'t': 0.0, 'opacity': 0.2}, {'t': 2.0, 'opacity': 0.8},
               {'t': 3.0, 'opacity': 0.4}]
        for curve in FADE_CURVES:
            self.assertEqual(opacity_at(env, 0, curve=curve), 0.2, curve)
            self.assertEqual(opacity_at(env, 2, curve=curve), 0.8, curve)
            self.assertEqual(opacity_at(env, 3, curve=curve), 0.4, curve)
            self.assertEqual(opacity_at(env, 99, curve=curve), 0.4, curve)

    def test_opacity_at_second_segment_also_shaped(self):
        # Second segment midpoint: progress .5 falling 1 -> 0.
        self.assertEqual(opacity_at(ENVELOPE, 2.5), 0.5)
        self.assertEqual(opacity_at(ENVELOPE, 2.5, curve='exponential'),
                         0.75)

    def test_linear_expression_byte_identical(self):
        self.assertEqual(
            opacity_envelope_expression(ENVELOPE, start=1),
            'if(lt((T-1.0000),2.0000),'
            '(0.0000+(1.0000-0.0000)*((T-1.0000)-0.0000)/2.0000),'
            'if(lt((T-1.0000),3.0000),'
            '(1.0000+(0.0000-1.0000)*((T-1.0000)-2.0000)/1.0000),'
            '0.0000))')
        self.assertEqual(
            opacity_envelope_expression(ENVELOPE, start=1, curve='linear'),
            opacity_envelope_expression(ENVELOPE, start=1))

    def test_curved_expressions_use_curve_shape(self):
        self.assertIn('pow(', opacity_envelope_expression(
            ENVELOPE, start=1, curve='exponential'))
        self.assertIn('sqrt(', opacity_envelope_expression(
            ENVELOPE, start=1, curve='logarithmic'))
        smooth = opacity_envelope_expression(
            ENVELOPE, start=1, curve='smooth')
        self.assertIn('(3-2*(', smooth)

    def test_layer_opacity_at_uses_curve(self):
        curved = self._layers(
            opacity_envelope_curve='exponential')['images'][0]
        # Local t=1 (abs 2): envelope progress .5 -> shaped .25.
        self.assertEqual(layer_opacity_at(curved, 2), 0.25)
        plain = self._layers()['images'][0]
        self.assertEqual(layer_opacity_at(plain, 2), 0.5)

    def test_compose_chain_uses_curved_expression(self):
        cmd, filters = [], []
        compose_layers(cmd, filters, '[0:v]', '[0:a]', first_input=1,
                       layers=self._layers(
                           opacity_envelope_curve='exponential'),
                       width=320, height=180)
        self.assertIn('pow(', filters[0])
        self.assertIn("geq=r='r(X,Y)'", filters[0])
        cmd, filters = [], []
        compose_layers(cmd, filters, '[0:v]', '[0:a]', first_input=1,
                       layers=self._layers(), width=320, height=180)
        self.assertNotIn('pow(', filters[0])

    def _render(self, name, **extra):
        raw = {'path': str(self.image), 'start': 0, 'end': 3,
               'width': .35, 'x': .5, 'y': .5, 'opacity': 1,
               'opacity_envelope': [{'t': 0, 'opacity': 0},
                                     {'t': 3, 'opacity': 1}]}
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

    def test_real_render_exponential_below_linear_mid_ramp(self):
        linear = self._render('linear.mp4')
        curved = self._render('exp.mp4',
                              opacity_envelope_curve='exponential')
        lin_mid = _pixel(linear, 1.5)
        exp_mid = _pixel(curved, 1.5)
        # Mid-ramp the red overlay is half-blended linearly, quarter
        # with the exponential curve: red lower, blue higher.
        self.assertGreater(lin_mid[0], 80)
        self.assertLess(exp_mid[0], lin_mid[0] * 0.7)
        self.assertGreater(exp_mid[2], lin_mid[2])
        # Both converge at the envelope peak.
        lin_late = _pixel(linear, 2.9)
        exp_late = _pixel(curved, 2.9)
        self.assertGreater(lin_late[0], 200)
        self.assertGreater(exp_late[0], 200)


if __name__ == '__main__':
    unittest.main()
