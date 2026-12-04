"""A3 fade_in/fade_out tests (NEXT_TASK: medidores, fades y gain envelopes).

Pure validation/factor/expression tests plus measured checks: the meter
of a faded layer follows the fade, and real renders rise with fade-in
and fall with fade-out.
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
    compose_layers, fade_expression, fade_factor_at, layer_gain_at,
    validate_layers,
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
class A3FadesTests(unittest.TestCase):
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

    def test_defaults_are_zero_and_always_present(self):
        entry = self._layers()['audio'][0]
        self.assertEqual(entry['fade_in'], 0.0)
        self.assertEqual(entry['fade_out'], 0.0)

    def test_explicit_fades_are_canonicalized(self):
        entry = self._layers(fade_in=1, fade_out=.5)['audio'][0]
        self.assertEqual(entry['fade_in'], 1.0)
        self.assertEqual(entry['fade_out'], 0.5)
        # Sum exactly equal to the duration is allowed (no plateau).
        entry = self._layers(fade_in=2, fade_out=1)['audio'][0]
        self.assertEqual(entry['fade_in'] + entry['fade_out'], 3.0)

    def test_invalid_fades_rejected(self):
        bad = [
            {'fade_in': -0.1}, {'fade_out': -1},
            {'fade_in': 3.1}, {'fade_out': 4},
            {'fade_in': 2, 'fade_out': 1.5},   # sum beyond duration
            {'fade_in': True}, {'fade_out': 'x'},
        ]
        for extra in bad:
            with self.assertRaises(ValueError, msg=str(extra)):
                self._layers(**extra)

    def test_fade_factor_ramps(self):
        self.assertEqual(fade_factor_at(0, 0, 3, 0), 1.0)
        self.assertEqual(fade_factor_at(2, 0, 3, 0), 0.0)
        self.assertEqual(fade_factor_at(2, 0, 3, 1), 0.5)
        self.assertEqual(fade_factor_at(2, 0, 3, 2), 1.0)
        self.assertEqual(fade_factor_at(0, 2, 3, 3), 0.0)
        self.assertEqual(fade_factor_at(0, 2, 3, 2), 0.5)
        self.assertEqual(fade_factor_at(0, 2, 3, 1), 1.0)
        # Both fades: the smaller factor wins in the overlap zone.
        self.assertEqual(fade_factor_at(2, 2, 3, 1.5), 0.75)
        # Outside the layer the factor never goes negative or above 1.
        self.assertEqual(fade_factor_at(0, 1, 3, 99), 0.0)
        self.assertEqual(fade_factor_at(1, 0, 3, -5), 0.0)

    def test_layer_gain_combines_gain_envelope_and_fades(self):
        layer = self._layers(gain=.8, fade_in=2)['audio'][0]
        self.assertEqual(layer_gain_at(layer, 0), 0.0)
        self.assertEqual(layer_gain_at(layer, 1), 0.4)
        self.assertEqual(layer_gain_at(layer, 2), 0.8)
        env_layer = self._layers(
            gain=.35, fade_out=1,
            gain_envelope=[{'t': 0, 'gain': 0}, {'t': 3, 'gain': 1}])['audio'][0]
        self.assertEqual(layer_gain_at(env_layer, 0), 0.0)
        self.assertAlmostEqual(layer_gain_at(env_layer, 1.5), 0.5)
        self.assertEqual(layer_gain_at(env_layer, 3), 0.0)
        plain = self._layers(gain=.5)['audio'][0]
        self.assertEqual(layer_gain_at(plain, 1), 0.5)

    def test_fade_expression(self):
        self.assertEqual(fade_expression(0, 0, 3), '1')
        self.assertEqual(fade_expression(2, 0, 3), 'min(1,t/2.0000)')
        self.assertEqual(fade_expression(0, 1, 3),
                         'min(1,max(0,(3.0000-t)/1.0000))')
        both = fade_expression(2, 1, 3)
        self.assertTrue(both.startswith('min(min(1,t/2.0000),'))
        self.assertIn('(3.0000-t)/1.0000', both)

    def test_filter_unchanged_without_fades(self):
        cmd, filters = [], []
        compose_layers(cmd, filters, '[0:v]', '[0:a]', first_input=1,
                       layers=self._layers(gain=.5), width=320, height=180)
        self.assertIn('volume=0.5000', ';'.join(filters))

    def test_filter_uses_fade_expression(self):
        cmd, filters = [], []
        compose_layers(cmd, filters, '[0:v]', '[0:a]', first_input=1,
                       layers=self._layers(fade_in=1.5), width=320, height=180)
        joined = ';'.join(filters)
        self.assertIn("volume='(1.0000)*(min(1,t/1.5000))':eval=frame", joined)

    def test_meter_follows_fade_in(self):
        layer = self._layers(fade_in=2.7)['audio'][0]
        levels = levels_for_layer(layer, windows=12)
        self.assertEqual(len(levels), 12)
        self.assertLess(levels[0]['peak'], levels[-1]['peak'] * 0.25)
        plain = levels_for_layer(self._layers()['audio'][0], windows=12)
        self.assertGreater(plain[0]['peak'], levels[0]['peak'] * 4)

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

    def test_real_render_fade_in_rises_and_fade_out_falls(self):
        fade_in = self._render('in.mp4', fade_in=2.5)
        self.assertLess(_rms(fade_in, 0.1), .01)
        self.assertGreater(_rms(fade_in, 2.5), .025)
        fade_out = self._render('out.mp4', fade_out=2.5)
        self.assertGreater(_rms(fade_out, 0.1), .025)
        self.assertLess(_rms(fade_out, 2.5), .01)


if __name__ == '__main__':
    unittest.main()
