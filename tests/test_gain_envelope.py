"""A3 gain envelope tests (NEXT_TASK: fades y gain envelopes, min 2 keyframes).

Pure validation/interpolation/filter tests plus one real render check that a
fade-in envelope actually raises the music level over time.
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
    compose_layers, gain_at, gain_envelope_expression, validate_layers,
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
class GainEnvelopeTests(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.music = Path(self._dir.name) / 'music.wav'
        _make_wav(self.music)

    def tearDown(self):
        self._dir.cleanup()

    def _layers(self, envelope, gain=.35):
        return validate_layers({'audio': [{
            'path': str(self.music), 'start': 0, 'source_start': 0,
            'duration': 3, 'gain': gain, 'gain_envelope': envelope,
        }]}, 3)

    def test_valid_envelope_is_canonicalized(self):
        layers = self._layers([{'t': 0, 'gain': 0}, {'t': 1.5, 'gain': .8},
                               {'t': 3, 'gain': .2}])
        env = layers['audio'][0]['gain_envelope']
        self.assertEqual(env, [{'t': 0.0, 'gain': 0.0},
                               {'t': 1.5, 'gain': 0.8}, {'t': 3.0, 'gain': 0.2}])

    def test_without_envelope_no_key_is_added(self):
        layers = validate_layers({'audio': [{
            'path': str(self.music), 'start': 0, 'source_start': 0,
            'duration': 3, 'gain': .5}]}, 3)
        self.assertNotIn('gain_envelope', layers['audio'][0])
        self.assertEqual(layers['audio'][0]['gain'], .5)

    def test_invalid_envelopes_rejected(self):
        bad = [
            [{'t': 0, 'gain': .5}],                                  # <2 keyframes
            [{'t': .5, 'gain': 0}, {'t': 2, 'gain': 1}],             # first not at 0
            [{'t': 0, 'gain': 0}, {'t': 0, 'gain': 1}],              # not increasing
            [{'t': 0, 'gain': 0}, {'t': 2, 'gain': 1}, {'t': 1, 'gain': .5}],
            [{'t': 0, 'gain': 0}, {'t': 4, 'gain': 1}],              # beyond duration
            [{'t': 0, 'gain': 0}, {'t': 2, 'gain': 3}],              # gain out of range
            'not-a-list',
        ]
        for envelope in bad:
            with self.assertRaises(ValueError, msg=str(envelope)):
                self._layers(envelope)

    def test_gain_at_interpolates_linearly(self):
        env = [{'t': 0.0, 'gain': 0.0}, {'t': 2.0, 'gain': 1.0},
               {'t': 3.0, 'gain': .2}]
        self.assertEqual(gain_at(env, 0), 0.0)
        self.assertEqual(gain_at(env, 1), .5)
        self.assertEqual(gain_at(env, 2), 1.0)
        self.assertAlmostEqual(gain_at(env, 2.5), .6)
        self.assertEqual(gain_at(env, 99), .2)
        self.assertEqual(gain_at(None, 1, base_gain=.35), .35)
        self.assertEqual(gain_at([], 1, base_gain=.35), .35)

    def test_expression_and_filter_use_envelope(self):
        env = [{'t': 0.0, 'gain': 0.0}, {'t': 2.0, 'gain': 1.0}]
        expr = gain_envelope_expression(env)
        self.assertIn('if(lt(t,2.0000)', expr)
        cmd, filters = [], []
        compose_layers(cmd, filters, '[0:v]', '[0:a]', first_input=1,
                       layers=self._layers(env), width=320, height=180)
        joined = ';'.join(filters)
        self.assertIn("volume='", joined)
        self.assertIn(':eval=frame', joined)

    def test_fixed_gain_filter_unchanged_without_envelope(self):
        layers = validate_layers({'audio': [{
            'path': str(self.music), 'start': 0, 'source_start': 0,
            'duration': 3, 'gain': .5}]}, 3)
        cmd, filters = [], []
        compose_layers(cmd, filters, '[0:v]', '[0:a]', first_input=1,
                       layers=layers, width=320, height=180)
        self.assertIn('volume=0.5000', ';'.join(filters))

    def test_real_render_fade_in_rises(self):
        # Render only the A3 chain: silent base + music with fade-in envelope.
        layers = self._layers([{'t': 0, 'gain': 0}, {'t': 2.5, 'gain': 1.0}])
        out = Path(self._dir.name) / 'out.mp4'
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
        early = _rms(out, 0.1)
        late = _rms(out, 2.5)
        # Measured on this sine source: ~0.004 early vs ~0.031 late.
        self.assertLess(early, .01)
        self.assertGreater(late, .025)
        self.assertGreater(late, early * 4)


if __name__ == '__main__':
    unittest.main()
