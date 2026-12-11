"""A3 fade curve tests (fusion-a3-fade-curves; NEXT_TASK fades follow-up).

Validation/shape/expression tests plus measured checks: an exponential
fade-in render sits measurably below the linear one mid-ramp and both
converge at the plateau; the meter follows the curved gain.
"""
from __future__ import annotations

import math
import shutil
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

from fusion.audio_meters import levels_for_layer
from fusion.composition_layers import (
    FADE_CURVES, compose_layers, fade_expression, fade_factor_at,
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
class A3FadeCurvesTests(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.music = Path(self._dir.name) / 'music.wav'
        _make_wav(self.music)

    def tearDown(self):
        self._dir.cleanup()

    def _layers(self, **extra):
        raw = {'path': str(self.music), 'start': 0, 'source_start': 0,
               'duration': 3, 'gain': 1.0}
        raw.update(extra)
        return validate_layers({'audio': [raw]}, 3)

    def test_defaults_are_linear_and_always_present(self):
        entry = self._layers(fade_in=1)['audio'][0]
        self.assertEqual(entry['fade_in_curve'], 'linear')
        self.assertEqual(entry['fade_out_curve'], 'linear')

    def test_explicit_curves_are_canonicalized(self):
        entry = self._layers(fade_in=1, fade_out=1,
                             fade_in_curve='exponential',
                             fade_out_curve='smooth')['audio'][0]
        self.assertEqual(entry['fade_in_curve'], 'exponential')
        self.assertEqual(entry['fade_out_curve'], 'smooth')
        self.assertEqual(FADE_CURVES,
                         ('linear', 'exponential', 'logarithmic', 'smooth'))

    def test_invalid_curves_rejected(self):
        bad = [{'fade_in_curve': 'wobbly'}, {'fade_out_curve': 'LINEAR'},
               {'fade_in_curve': 3}, {'fade_out_curve': True},
               {'fade_in_curve': ''}]
        for extra in bad:
            with self.assertRaises(ValueError, msg=str(extra)):
                self._layers(fade_in=1, **extra)

    def test_curve_shapes_at_midpoint(self):
        # fade_in of 2 s sampled at t=1 -> progress 0.5 for every curve.
        self.assertEqual(fade_factor_at(2, 0, 3, 1), 0.5)
        self.assertEqual(fade_factor_at(2, 0, 3, 1, 'exponential'), 0.25)
        self.assertAlmostEqual(fade_factor_at(2, 0, 3, 1, 'logarithmic'),
                               round(math.sqrt(0.5), 4))
        self.assertEqual(fade_factor_at(2, 0, 3, 1, 'smooth'), 0.5)
        self.assertAlmostEqual(fade_factor_at(2, 0, 3, 0.5, 'smooth'),
                               0.15625, places=3)

    def test_curve_endpoints_preserved(self):
        for curve in FADE_CURVES:
            self.assertEqual(fade_factor_at(2, 0, 3, 0, curve), 0.0, curve)
            self.assertEqual(fade_factor_at(2, 0, 3, 2, curve), 1.0, curve)
            self.assertEqual(fade_factor_at(0, 2, 3, 3, 'linear', curve),
                             0.0, curve)
            self.assertEqual(fade_factor_at(0, 2, 3, 1, 'linear', curve),
                             1.0, curve)

    def test_fade_out_curves_mirror_fade_in(self):
        # fade_out exponential at the tail midpoint (t=2 of a 3 s layer
        # with a 2 s fade_out): remaining progress 0.5 -> 0.25.
        self.assertEqual(
            fade_factor_at(0, 2, 3, 2, 'linear', 'exponential'), 0.25)
        self.assertAlmostEqual(
            fade_factor_at(0, 2, 3, 2, 'linear', 'logarithmic'),
            round(math.sqrt(0.5), 4))

    def test_layer_gain_uses_curves(self):
        layer = self._layers(gain=.8, fade_in=2,
                             fade_in_curve='exponential')['audio'][0]
        self.assertEqual(layer_gain_at(layer, 0), 0.0)
        self.assertEqual(layer_gain_at(layer, 1), 0.2)   # .8 * .25
        self.assertEqual(layer_gain_at(layer, 2), 0.8)
        plain = self._layers(gain=.8, fade_in=2)['audio'][0]
        self.assertEqual(layer_gain_at(plain, 1), 0.4)   # linear unchanged

    def test_linear_expression_byte_identical(self):
        self.assertEqual(fade_expression(2, 0, 3), 'min(1,t/2.0000)')
        self.assertEqual(fade_expression(2, 0, 3, 'linear', 'linear'),
                         'min(1,t/2.0000)')
        self.assertEqual(fade_expression(0, 1, 3),
                         'min(1,max(0,(3.0000-t)/1.0000))')

    def test_curve_expressions(self):
        self.assertEqual(fade_expression(2, 0, 3, 'exponential'),
                         'pow(min(1,t/2.0000),2)')
        self.assertEqual(fade_expression(2, 0, 3, 'logarithmic'),
                         'sqrt(min(1,t/2.0000))')
        smooth = fade_expression(2, 0, 3, 'smooth')
        self.assertIn('(min(1,t/2.0000))*(min(1,t/2.0000))', smooth)
        self.assertIn('(3-2*(min(1,t/2.0000)))', smooth)
        out = fade_expression(0, 1, 3, 'linear', 'exponential')
        self.assertEqual(out, 'pow(min(1,max(0,(3.0000-t)/1.0000)),2)')

    def test_filter_uses_curve_expression(self):
        cmd, filters = [], []
        compose_layers(cmd, filters, '[0:v]', '[0:a]', first_input=1,
                       layers=self._layers(fade_in=1.5,
                                           fade_in_curve='exponential'),
                       width=320, height=180)
        joined = ';'.join(filters)
        self.assertIn("volume='(1.0000)*(pow(min(1,t/1.5000),2))':eval=frame",
                      joined)

    def test_meter_follows_exponential_fade(self):
        curved = levels_for_layer(
            self._layers(fade_in=2.7, fade_in_curve='exponential')['audio'][0],
            windows=12)
        linear = levels_for_layer(
            self._layers(fade_in=2.7)['audio'][0], windows=12)
        self.assertLess(curved[3]['peak'], linear[3]['peak'] * 0.6)
        self.assertAlmostEqual(curved[-1]['peak'], linear[-1]['peak'],
                               delta=linear[-1]['peak'] * 0.3)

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
        linear = self._render('lin.mp4', fade_in=2.5)
        curved = self._render('exp.mp4', fade_in=2.5,
                              fade_in_curve='exponential')
        mid_linear = _rms(linear, 1.05)
        mid_curved = _rms(curved, 1.05)
        self.assertGreater(mid_linear, .01)
        self.assertLess(mid_curved, mid_linear * 0.75)
        # Both converge once the ramp is over.
        self.assertGreater(_rms(linear, 2.5), .025)
        self.assertGreater(_rms(curved, 2.5), .025)


if __name__ == '__main__':
    unittest.main()
