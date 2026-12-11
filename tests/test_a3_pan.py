"""A3 stereo pan tests (fusion-a3-pan; NEXT_TASK DAW-level A3 mixing).

Validation/law/filter tests plus measured checks: a hard-right render
puts the tone in the right channel only, hard-left mirrors it, and the
center (default) render keeps both channels equal and unchanged.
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
    compose_layers, pan_filter, pan_gains, validate_layers,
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
class A3PanTests(unittest.TestCase):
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

    def test_default_pan_is_center_and_always_present(self):
        entry = self._layers()['audio'][0]
        self.assertEqual(entry['pan'], 0)

    def test_explicit_pan_is_canonicalized(self):
        self.assertEqual(self._layers(pan=-1)['audio'][0]['pan'], -1)
        self.assertEqual(self._layers(pan=1)['audio'][0]['pan'], 1)
        self.assertEqual(self._layers(pan=0.25)['audio'][0]['pan'], 0.25)

    def test_invalid_pan_rejected(self):
        for bad in (1.01, -2, True, 'derecha', float('nan')):
            with self.assertRaises(ValueError, msg=str(bad)):
                self._layers(pan=bad)

    def test_pan_gains_law(self):
        self.assertEqual(pan_gains(0), (1.0, 1.0))
        self.assertEqual(pan_gains(1), (0.0, 1.0))
        self.assertEqual(pan_gains(-1), (1.0, 0.0))
        self.assertEqual(pan_gains(0.5), (0.5, 1.0))
        self.assertEqual(pan_gains(-0.5), (1.0, 0.5))

    def test_pan_filter_center_is_empty(self):
        self.assertEqual(pan_filter({'pan': 0}), '')
        self.assertEqual(pan_filter({}), '')

    def test_pan_filter_expression(self):
        self.assertEqual(pan_filter({'pan': 1}),
                         'pan=stereo|c0=0.0000*c0|c1=1.0000*c1')
        self.assertEqual(pan_filter({'pan': -0.5}),
                         'pan=stereo|c0=1.0000*c0|c1=0.5000*c1')

    def test_compose_chain_center_has_no_pan(self):
        cmd, filters = [], []
        compose_layers(cmd, filters, '[0:v]', '[0:a]', first_input=1,
                       layers=self._layers(), width=320, height=180)
        self.assertNotIn('pan=stereo', ';'.join(filters))

    def test_compose_chain_panned_includes_pan_after_volume(self):
        cmd, filters = [], []
        compose_layers(cmd, filters, '[0:v]', '[0:a]', first_input=1,
                       layers=self._layers(pan=1), width=320, height=180)
        joined = ';'.join(filters)
        self.assertIn('pan=stereo|c0=0.0000*c0|c1=1.0000*c1', joined)
        self.assertLess(joined.index('volume='), joined.index('pan=stereo'))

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

    def test_real_render_hard_right(self):
        left, right = _channel_rms(self._render('right.mp4', pan=1))
        self.assertGreater(right, 0.02)
        self.assertLess(left, right * 0.05)

    def test_real_render_hard_left(self):
        left, right = _channel_rms(self._render('left.mp4', pan=-1))
        self.assertGreater(left, 0.02)
        self.assertLess(right, left * 0.05)

    def test_real_render_center_balanced(self):
        left, right = _channel_rms(self._render('center.mp4'))
        self.assertGreater(left, 0.02)
        self.assertAlmostEqual(left, right, delta=max(left, right) * 0.1)

    def test_real_render_half_right_attenuates_left(self):
        left, right = _channel_rms(self._render('half.mp4', pan=0.5))
        self.assertGreater(right, 0.02)
        self.assertLess(left, right * 0.75)
        self.assertGreater(left, right * 0.25)


if __name__ == '__main__':
    unittest.main()
