"""A3 pan automation tests (fusion-a3-pan-envelope).

Validation/interpolation/expression/chain tests plus measured renders:
a -1 -> +1 envelope sweeps the tone from the left channel to the right
one, a constant +1 envelope keeps it on the right throughout, and the
sweep midpoint is balanced. Without an envelope the static pan chain
is byte-for-byte the pre-envelope one.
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
    compose_layers, layer_pan_at, pan_at, pan_envelope_expressions,
    pan_filter, validate_layers,
)


def _run(args):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE).stdout


def _make_wav(path, seconds=3):
    _run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-y',
          '-f', 'lavfi', '-i', f'sine=frequency=660:sample_rate=48000:duration={seconds}',
          '-c:a', 'pcm_s16le', str(path)])


def _channel_rms(path, start=0.5, seconds=1.0):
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
class A3PanEnvelopeTests(unittest.TestCase):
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

    def test_valid_envelope_is_canonicalized(self):
        entry = self._layers(pan_envelope=[
            {'t': 0, 'pan': -1}, {'t': 1.5, 'pan': 0},
            {'t': 3, 'pan': 1}])['audio'][0]
        self.assertEqual(entry['pan_envelope'], [
            {'t': 0.0, 'pan': -1.0}, {'t': 1.5, 'pan': 0.0},
            {'t': 3.0, 'pan': 1.0}])

    def test_without_envelope_no_key_is_added(self):
        entry = self._layers(pan=0.5)['audio'][0]
        self.assertNotIn('pan_envelope', entry)
        self.assertEqual(entry['pan'], 0.5)

    def test_invalid_envelopes_rejected(self):
        bad = [
            [{'t': 0, 'pan': 0}],                                   # <2 keyframes
            [{'t': .5, 'pan': 0}, {'t': 2, 'pan': 1}],              # first not at 0
            [{'t': 0, 'pan': 0}, {'t': 0, 'pan': 1}],               # not increasing
            [{'t': 0, 'pan': 0}, {'t': 2, 'pan': 1}, {'t': 1, 'pan': .5}],
            [{'t': 0, 'pan': 0}, {'t': 4, 'pan': 1}],               # beyond duration
            [{'t': 0, 'pan': 0}, {'t': 2, 'pan': 1.5}],             # pan out of range
            [{'t': 0, 'pan': True}, {'t': 2, 'pan': 1}],            # bool pan
            [{'t': 0}, {'t': 2, 'pan': 1}],                         # missing pan
            'not-a-list',
            [{'t': 0, 'pan': 0}] + [{'t': i + 1, 'pan': 0} for i in range(32)],
        ]
        for envelope in bad:
            with self.assertRaises(ValueError, msg=str(envelope)[:60]):
                self._layers(pan_envelope=envelope)

    def test_pan_at_interpolates_linearly(self):
        env = [{'t': 0.0, 'pan': -1.0}, {'t': 2.0, 'pan': 1.0},
               {'t': 3.0, 'pan': .2}]
        self.assertEqual(pan_at(env, 0), -1.0)
        self.assertEqual(pan_at(env, 1), 0.0)
        self.assertEqual(pan_at(env, 2), 1.0)
        self.assertAlmostEqual(pan_at(env, 2.5), .6)
        self.assertEqual(pan_at(env, 99), .2)
        self.assertEqual(pan_at(None, 1, base_pan=.35), .35)
        self.assertEqual(pan_at([], 1, base_pan=-.5), -.5)

    def test_layer_pan_at_envelope_wins_over_static(self):
        layer = {'pan': -1, 'pan_envelope': [
            {'t': 0.0, 'pan': 1.0}, {'t': 2.0, 'pan': 1.0}]}
        self.assertEqual(layer_pan_at(layer, 0), 1.0)
        self.assertEqual(layer_pan_at({'pan': -.5}, 0), -.5)
        self.assertEqual(layer_pan_at({}, 0), 0)

    def test_expressions_follow_balance_law(self):
        env = [{'t': 0.0, 'pan': -1.0}, {'t': 2.0, 'pan': 1.0}]
        left, right = pan_envelope_expressions(env)
        self.assertIn('if(lt(t,2.0000)', left)
        self.assertIn('max(0,', left)
        self.assertIn('max(0,-(', right)

    def test_pan_filter_empty_when_envelope_present(self):
        self.assertEqual(pan_filter({'pan': 1, 'pan_envelope': [
            {'t': 0.0, 'pan': 0.0}, {'t': 1.0, 'pan': 0.0}]}), '')

    def test_compose_chain_envelope_uses_split_join(self):
        cmd, filters = [], []
        compose_layers(cmd, filters, '[0:v]', '[0:a]', first_input=1,
                       layers=self._layers(pan_envelope=[
                           {'t': 0, 'pan': -1}, {'t': 3, 'pan': 1}]),
                       width=320, height=180)
        joined = ';'.join(filters)
        self.assertIn('channelsplit=channel_layout=stereo', joined)
        self.assertIn('join=inputs=2:channel_layout=stereo', joined)
        self.assertIn(':eval=frame', joined)
        self.assertNotIn('pan=stereo', joined)

    def test_compose_chain_static_pan_unchanged(self):
        cmd, filters = [], []
        compose_layers(cmd, filters, '[0:v]', '[0:a]', first_input=1,
                       layers=self._layers(pan=1), width=320, height=180)
        joined = ';'.join(filters)
        self.assertIn('pan=stereo|c0=0.0000*c0|c1=1.0000*c1', joined)
        self.assertNotIn('channelsplit', joined)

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

    def test_real_render_sweep_left_to_right(self):
        out = self._render('sweep.mp4', pan_envelope=[
            {'t': 0, 'pan': -1}, {'t': 2.5, 'pan': 1}])
        # Window t=0.05..0.45: pan -0.96..-0.64, right gain 0.04..0.36
        # (RMS ratio ~0.22 measured against the balance law).
        left, right = _channel_rms(out, start=0.05, seconds=0.4)
        self.assertGreater(left, 0.02)
        self.assertLess(right, left * 0.35)
        left, right = _channel_rms(out, start=2.35, seconds=0.6)
        self.assertGreater(right, 0.02)
        self.assertLess(left, right * 0.35)

    def test_real_render_constant_right_envelope(self):
        out = self._render('right.mp4', pan_envelope=[
            {'t': 0, 'pan': 1}, {'t': 3, 'pan': 1}])
        left, right = _channel_rms(out, start=0.5, seconds=1.0)
        self.assertGreater(right, 0.02)
        self.assertLess(left, right * 0.05)

    def test_real_render_sweep_midpoint_balanced(self):
        out = self._render('mid.mp4', pan_envelope=[
            {'t': 0, 'pan': -1}, {'t': 2, 'pan': 1}])
        left, right = _channel_rms(out, start=0.8, seconds=0.4)
        self.assertGreater(left, 0.02)
        self.assertGreater(right, 0.02)
        self.assertAlmostEqual(left, right,
                               delta=max(left, right) * 0.45)


if __name__ == '__main__':
    unittest.main()
