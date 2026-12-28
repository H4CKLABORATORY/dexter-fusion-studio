"""A3 gain envelope curve tests (fusion-a3-gain-envelope-curves).

The gain envelope interpolated linearly between keyframes and a
requested curve was dropped without a trace. Now each segment's 0..1
progress is shaped by the layer's gain_envelope_curve, reusing the
fade-curve family (linear/exponential/logarithmic/smooth): 'linear'
(the default) is exactly the pre-curve behaviour in value, expression
and render, and waveform/meters agree via layer_gain_at.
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
    FADE_CURVES, compose_layers, gain_at, gain_envelope_expression,
    layer_gain_at, validate_layers,
)


def _run(args):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE).stdout


def _make_wav(path, seconds=3):
    _run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-y',
          '-f', 'lavfi', '-i', f'sine=frequency=660:sample_rate=48000:duration={seconds}',
          '-c:a', 'pcm_s16le', str(path)])


def _rms(path, start, seconds=0.4):
    raw = _run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin',
                '-ss', str(start), '-t', str(seconds), '-i', str(path),
                '-vn', '-ac', '1', '-ar', '8000', '-f', 's16le', 'pipe:1'])
    samples = struct.unpack('<' + 'h' * (len(raw) // 2), raw)
    return math.sqrt(sum(v * v for v in samples) / max(1, len(samples))) / 32768


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'Requires FFmpeg')
class A3GainEnvelopeCurvesTests(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.music = Path(self._dir.name) / 'music.wav'
        _make_wav(self.music)

    def tearDown(self):
        self._dir.cleanup()

    def _layers(self, **extra):
        raw = {'path': str(self.music), 'start': 0, 'source_start': 0,
               'duration': 3, 'gain': 1.0,
               'gain_envelope': [{'t': 0, 'gain': 0}, {'t': 3, 'gain': 1}]}
        raw.update(extra)
        return validate_layers({'audio': [raw]}, 3)

    def test_default_curve_is_linear_and_always_present(self):
        entry = self._layers()['audio'][0]
        self.assertEqual(entry['gain_envelope_curve'], 'linear')
        plain = validate_layers({'audio': [{
            'path': str(self.music), 'start': 0, 'source_start': 0,
            'duration': 3, 'gain': .5}]}, 3)['audio'][0]
        self.assertEqual(plain['gain_envelope_curve'], 'linear')
        self.assertNotIn('gain_envelope', plain)

    def test_explicit_curve_is_canonicalized(self):
        entry = self._layers(gain_envelope_curve='exponential')['audio'][0]
        self.assertEqual(entry['gain_envelope_curve'], 'exponential')
        self.assertIn('exponential', FADE_CURVES)

    def test_invalid_curves_rejected(self):
        bad = ['wobbly', 'LINEAR', 3, True, '']
        for curve in bad:
            with self.assertRaises(ValueError, msg=repr(curve)):
                self._layers(gain_envelope_curve=curve)

    def test_gain_at_shapes_segment_progress(self):
        env = [{'t': 0.0, 'gain': 0.0}, {'t': 2.0, 'gain': 1.0}]
        self.assertEqual(gain_at(env, 1), 0.5)
        self.assertEqual(gain_at(env, 1, curve='exponential'), 0.25)
        self.assertAlmostEqual(gain_at(env, 1, curve='logarithmic'),
                               round(math.sqrt(0.5), 4))
        self.assertEqual(gain_at(env, 1, curve='smooth'), 0.5)
        self.assertAlmostEqual(gain_at(env, 0.5, curve='smooth'),
                               0.1562, places=3)
        self.assertEqual(gain_at(env, 0.5, curve='exponential'), 0.0625)
        self.assertEqual(gain_at(env, 0.5, curve='logarithmic'), 0.5)

    def test_gain_at_endpoints_preserved_for_all_curves(self):
        env = [{'t': 0.0, 'gain': 0.2}, {'t': 2.0, 'gain': 0.8},
               {'t': 3.0, 'gain': 0.4}]
        for curve in FADE_CURVES:
            self.assertEqual(gain_at(env, 0, curve=curve), 0.2, curve)
            self.assertEqual(gain_at(env, 2, curve=curve), 0.8, curve)
            self.assertEqual(gain_at(env, 3, curve=curve), 0.4, curve)
            self.assertEqual(gain_at(env, 99, curve=curve), 0.4, curve)

    def test_gain_at_second_segment_also_shaped(self):
        env = [{'t': 0.0, 'gain': 0.0}, {'t': 2.0, 'gain': 1.0},
               {'t': 3.0, 'gain': 0.0}]
        # Second segment midpoint: progress .5 falling 1 -> 0.
        self.assertEqual(gain_at(env, 2.5), 0.5)
        self.assertEqual(gain_at(env, 2.5, curve='exponential'), 0.75)

    def test_linear_expression_byte_identical(self):
        env = [{'t': 0.0, 'gain': 0.0}, {'t': 2.0, 'gain': 1.0}]
        self.assertEqual(
            gain_envelope_expression(env),
            'if(lt(t,2.0000),(0.0000+(1.0000-0.0000)*(t-0.0000)/2.0000),1.0000)')
        self.assertEqual(gain_envelope_expression(env, curve='linear'),
                         gain_envelope_expression(env))

    def test_curved_expressions_use_curve_shape(self):
        env = [{'t': 0.0, 'gain': 0.0}, {'t': 2.0, 'gain': 1.0}]
        self.assertIn('pow(', gain_envelope_expression(env, curve='exponential'))
        self.assertIn('sqrt(', gain_envelope_expression(env, curve='logarithmic'))
        smooth = gain_envelope_expression(env, curve='smooth')
        self.assertIn('(3-2*(', smooth)

    def test_layer_gain_at_uses_curve(self):
        curved = self._layers(gain_envelope_curve='exponential')['audio'][0]
        # Envelope 0 -> 1 over 3 s; at t=1.5 progress .5 -> shaped .25.
        self.assertEqual(layer_gain_at(curved, 1.5), 0.25)
        plain = self._layers()['audio'][0]
        self.assertEqual(layer_gain_at(plain, 1.5), 0.5)

    def test_compose_chain_uses_curved_expression(self):
        cmd, filters = [], []
        compose_layers(cmd, filters, '[0:v]', '[0:a]', first_input=1,
                       layers=self._layers(gain_envelope_curve='exponential'),
                       width=320, height=180)
        joined = ';'.join(filters)
        self.assertIn('pow(', joined)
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

    def test_real_render_exponential_below_linear_mid_ramp(self):
        linear = self._render('linear.mp4')
        curved = self._render('exp.mp4', gain_envelope_curve='exponential')
        lin_mid = _rms(linear, 1.1)
        exp_mid = _rms(curved, 1.1)
        self.assertGreater(lin_mid, 0.01)
        self.assertGreater(exp_mid, 0.003)
        self.assertLess(exp_mid, lin_mid * 0.7)
        # Both converge near the plateau at the end of the ramp.
        lin_late = _rms(linear, 2.5)
        exp_late = _rms(curved, 2.5)
        self.assertGreater(lin_late, 0.02)
        self.assertAlmostEqual(exp_late, lin_late,
                               delta=max(lin_late, exp_late) * 0.35)


if __name__ == '__main__':
    unittest.main()
