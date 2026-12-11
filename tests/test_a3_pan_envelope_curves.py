"""A3 pan envelope curve tests (fusion-a3-pan-envelope-curves).

The pan envelope interpolated linearly between keyframes and a
requested curve was dropped without a trace. Now each segment's 0..1
progress is shaped by the layer's pan_envelope_curve, reusing the
fade-curve family (linear/exponential/logarithmic/smooth): 'linear'
(the default) is exactly the pre-curve behaviour in value, expression
and render, and layer_pan_at agrees with the render.
"""
from __future__ import annotations

import math
import shutil
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

from fusion.composition_layers import (
    FADE_CURVES, compose_layers, layer_pan_at, pan_at,
    pan_envelope_expression, pan_envelope_expressions, validate_layers,
)


def _run(args):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE).stdout


def _make_wav(path, seconds=3):
    _run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-y',
          '-f', 'lavfi', '-i', f'sine=frequency=660:sample_rate=48000:duration={seconds}',
          '-c:a', 'pcm_s16le', str(path)])


def _channel_rms(path, start=0.5, seconds=0.4):
    raw = _run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin',
                '-ss', str(start), '-t', str(seconds), '-i', str(path),
                '-vn', '-ac', '2', '-ar', '8000', '-f', 's16le', 'pipe:1'])
    samples = struct.unpack('<' + 'h' * (len(raw) // 2), raw)
    left = samples[0::2]
    right = samples[1::2]
    def rms(vals):
        return math.sqrt(sum(v * v for v in vals) / max(1, len(vals))) / 32768
    return rms(left), rms(right)


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'Requires FFmpeg')
class A3PanEnvelopeCurvesTests(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.music = Path(self._dir.name) / 'music.wav'
        _make_wav(self.music)

    def tearDown(self):
        self._dir.cleanup()

    def _layers(self, **extra):
        raw = {'path': str(self.music), 'start': 0, 'source_start': 0,
               'duration': 3, 'gain': 1.0,
               'pan_envelope': [{'t': 0, 'pan': -1}, {'t': 3, 'pan': 1}]}
        raw.update(extra)
        return validate_layers({'audio': [raw]}, 3)

    def test_default_curve_is_linear_and_always_present(self):
        entry = self._layers()['audio'][0]
        self.assertEqual(entry['pan_envelope_curve'], 'linear')
        plain = validate_layers({'audio': [{
            'path': str(self.music), 'start': 0, 'source_start': 0,
            'duration': 3, 'gain': .5}]}, 3)['audio'][0]
        self.assertEqual(plain['pan_envelope_curve'], 'linear')
        self.assertNotIn('pan_envelope', plain)

    def test_explicit_curve_is_canonicalized(self):
        entry = self._layers(pan_envelope_curve='exponential')['audio'][0]
        self.assertEqual(entry['pan_envelope_curve'], 'exponential')
        self.assertIn('exponential', FADE_CURVES)

    def test_invalid_curves_rejected(self):
        bad = ['wobbly', 'LINEAR', 3, True, '']
        for curve in bad:
            with self.assertRaises(ValueError, msg=repr(curve)):
                self._layers(pan_envelope_curve=curve)

    def test_pan_at_shapes_segment_progress(self):
        env = [{'t': 0.0, 'pan': -1.0}, {'t': 2.0, 'pan': 1.0}]
        self.assertEqual(pan_at(env, 1), 0.0)
        self.assertEqual(pan_at(env, 1, curve='exponential'), -0.5)
        self.assertAlmostEqual(pan_at(env, 1, curve='logarithmic'), 0.4142)
        self.assertEqual(pan_at(env, 1, curve='smooth'), 0.0)
        self.assertAlmostEqual(pan_at(env, 0.5, curve='smooth'), -0.6875)
        self.assertEqual(pan_at(env, 0.5, curve='exponential'), -0.875)
        self.assertEqual(pan_at(env, 0.5, curve='logarithmic'), 0.0)

    def test_pan_at_endpoints_preserved_for_all_curves(self):
        env = [{'t': 0.0, 'pan': -0.6}, {'t': 2.0, 'pan': 0.8},
               {'t': 3.0, 'pan': 0.2}]
        for curve in FADE_CURVES:
            self.assertEqual(pan_at(env, 0, curve=curve), -0.6, curve)
            self.assertEqual(pan_at(env, 2, curve=curve), 0.8, curve)
            self.assertEqual(pan_at(env, 3, curve=curve), 0.2, curve)
            self.assertEqual(pan_at(env, 99, curve=curve), 0.2, curve)

    def test_pan_at_second_segment_also_shaped(self):
        env = [{'t': 0.0, 'pan': -1.0}, {'t': 2.0, 'pan': 1.0},
               {'t': 3.0, 'pan': -1.0}]
        # Second segment midpoint: progress .5 falling 1 -> -1.
        self.assertEqual(pan_at(env, 2.5), 0.0)
        self.assertEqual(pan_at(env, 2.5, curve='exponential'), 0.5)

    def test_linear_expression_byte_identical(self):
        env = [{'t': 0.0, 'pan': -1.0}, {'t': 2.0, 'pan': 1.0}]
        self.assertEqual(
            pan_envelope_expression(env),
            'if(lt(t,2.0000),(-1.0000+(1.0000--1.0000)*(t-0.0000)/2.0000),1.0000)')
        self.assertEqual(pan_envelope_expression(env, curve='linear'),
                         pan_envelope_expression(env))

    def test_curved_expressions_use_curve_shape(self):
        env = [{'t': 0.0, 'pan': -1.0}, {'t': 2.0, 'pan': 1.0}]
        left, _ = pan_envelope_expressions(env, curve='exponential')
        self.assertIn('pow(', left)
        left, _ = pan_envelope_expressions(env, curve='logarithmic')
        self.assertIn('sqrt(', left)
        left, _ = pan_envelope_expressions(env, curve='smooth')
        self.assertIn('(3-2*(', left)

    def test_layer_pan_at_uses_curve(self):
        curved = self._layers(pan_envelope_curve='exponential')['audio'][0]
        # Envelope -1 -> 1 over 3 s; at t=1.5 progress .5 -> shaped .25.
        self.assertEqual(layer_pan_at(curved, 1.5), -0.5)
        plain = self._layers()['audio'][0]
        self.assertEqual(layer_pan_at(plain, 1.5), 0.0)

    def test_compose_chain_uses_curved_expression(self):
        cmd, filters = [], []
        compose_layers(cmd, filters, '[0:v]', '[0:a]', first_input=1,
                       layers=self._layers(pan_envelope_curve='exponential'),
                       width=320, height=180)
        joined = ';'.join(filters)
        self.assertIn('pow(', joined)
        self.assertIn('channelsplit=channel_layout=stereo', joined)
        self.assertIn(':eval=frame', joined)

    def _render(self, name, **extra):
        layers = self._layers(**extra)
        out = Path(self._dir.name) / name
        cmd = ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-y',
               '-f', 'lavfi', '-i', 'color=c=blue:s=320x180:r=15:d=3',
               '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo']
        filters = ['[0:v]null[vbase]']
        video, audio, _ = compose_layers(
            cmd, filters, '[vbase]', '[1:a]', first_input=2,
            layers=layers, width=320, height=180)
        cmd += ['-filter_complex', ';'.join(filters), '-map', video,
                '-map', audio, '-t', '3', '-c:v', 'mpeg4', '-q:v', '5',
                '-c:a', 'aac', str(out)]
        _run(cmd)
        return out

    def test_real_render_exponential_stays_left_longer(self):
        linear = self._render('linear.mp4')
        curved = self._render('exp.mp4', pan_envelope_curve='exponential')
        # Window t=1.3..1.7 of a -1 -> 1 sweep over 3 s: linear is
        # near center (balanced), exponential is still left of center
        # (progress shaped .19.. .32, pan -.63.. -.36, right gain
        # .37.. .64 against left 1.0).
        lin_left, lin_right = _channel_rms(linear, start=1.3, seconds=0.4)
        self.assertGreater(lin_left, 0.02)
        self.assertGreater(lin_right, 0.02)
        self.assertAlmostEqual(lin_left, lin_right,
                               delta=max(lin_left, lin_right) * 0.45)
        exp_left, exp_right = _channel_rms(curved, start=1.3, seconds=0.4)
        self.assertGreater(exp_left, 0.02)
        self.assertLess(exp_right, exp_left * 0.75)


if __name__ == '__main__':
    unittest.main()
