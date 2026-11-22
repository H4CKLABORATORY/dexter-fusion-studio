"""Pan-aware A3 meter tests (piece fusion-a3-pan-aware-meters).

The stereo WAV is written sample by sample (left sine amp .5, right
sine amp .25) so every figure is measured: at pan 0 the channels read
their own amplitudes, a hard pan silences the opposite channel
(SILENCE_DB) exactly as the render does, and a pan envelope is
evaluated at each window centre. The mono keys keep their pre-piece
values (downmix mean .375 at gain 1).
"""
from __future__ import annotations

import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import math
import struct
import tempfile
import unittest
import wave
from pathlib import Path

from fusion.audio_meters import (
    SILENCE_DB, audio_levels_stereo, levels_for_layer, samples_levels_stereo,
)


def _write_stereo_wav(path, seconds=2.0, rate=8000, amp_l=0.5, amp_r=0.25):
    frames = int(seconds * rate)
    with wave.open(str(path), 'wb') as out:
        out.setnchannels(2)
        out.setsampwidth(2)
        out.setframerate(rate)
        data = bytearray()
        for i in range(frames):
            left = int(amp_l * 32767 * math.sin(2 * math.pi * 440 * i / rate))
            right = int(amp_r * 32767 * math.sin(2 * math.pi * 440 * i / rate))
            data += struct.pack('<hh', left, right)
        out.writeframes(bytes(data))


class PureStereoTests(unittest.TestCase):
    def test_samples_levels_stereo_channels(self):
        left = [int(0.5 * 32767 * math.sin(i / 3)) for i in range(8000)]
        right = [int(0.25 * 32767 * math.sin(i / 3)) for i in range(8000)]
        levels = samples_levels_stereo(left, right, 8)
        self.assertEqual(len(levels), 8)
        self.assertAlmostEqual(levels[0]['left_peak'], 0.5, delta=0.01)
        self.assertAlmostEqual(levels[0]['right_peak'], 0.25, delta=0.01)
        self.assertAlmostEqual(levels[0]['left_peak_db'], -6.02, delta=0.3)
        self.assertAlmostEqual(levels[0]['right_peak_db'], -12.04, delta=0.3)


class LayerPanMeterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.wav = Path(cls.tmp.name) / 'stereo.wav'
        _write_stereo_wav(cls.wav)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def _layer(self, **extra):
        layer = {'path': str(self.wav), 'source_start': 0,
                 'duration': 2.0, 'gain': 1.0}
        layer.update(extra)
        return layer

    def test_audio_levels_stereo_measures_each_channel(self):
        levels = audio_levels_stereo(str(self.wav), duration=2.0, windows=4)
        self.assertEqual(len(levels), 4)
        self.assertAlmostEqual(levels[0]['left_peak'], 0.5, delta=0.01)
        self.assertAlmostEqual(levels[0]['right_peak'], 0.25, delta=0.01)

    def test_center_pan_keeps_channels_and_mono_unchanged(self):
        levels = levels_for_layer(self._layer(pan=0), windows=4)
        self.assertAlmostEqual(levels[0]['peak'], 0.375, delta=0.01)
        self.assertAlmostEqual(levels[0]['left_peak'], 0.5, delta=0.01)
        self.assertAlmostEqual(levels[0]['right_peak'], 0.25, delta=0.01)

    def test_hard_right_pan_silences_left_channel(self):
        levels = levels_for_layer(self._layer(pan=1), windows=4)
        self.assertEqual(levels[0]['left_peak'], 0.0)
        self.assertEqual(levels[0]['left_peak_db'], SILENCE_DB)
        self.assertAlmostEqual(levels[0]['right_peak'], 0.25, delta=0.01)
        # The mono meter is untouched by pan, as before the piece.
        self.assertAlmostEqual(levels[0]['peak'], 0.375, delta=0.01)

    def test_hard_left_pan_silences_right_and_gain_scales_channels(self):
        levels = levels_for_layer(self._layer(pan=-1, gain=0.5), windows=4)
        self.assertEqual(levels[0]['right_peak'], 0.0)
        self.assertEqual(levels[0]['right_peak_db'], SILENCE_DB)
        self.assertAlmostEqual(levels[0]['left_peak'], 0.25, delta=0.01)

    def test_pan_envelope_evaluated_at_window_centres(self):
        envelope = [{'t': 0, 'pan': -1}, {'t': 2, 'pan': 1}]
        levels = levels_for_layer(self._layer(pan_envelope=envelope),
                                  windows=4)
        # Window centres at .25/.75/1.25/1.75 s: pan -0.75,-0.25,0.25,0.75.
        self.assertAlmostEqual(levels[0]['left_peak'], 0.5, delta=0.01)
        self.assertAlmostEqual(levels[0]['right_peak'], 0.0625, delta=0.01)
        self.assertAlmostEqual(levels[3]['left_peak'], 0.125, delta=0.01)
        self.assertAlmostEqual(levels[3]['right_peak'], 0.25, delta=0.01)


if __name__ == '__main__':
    unittest.main()
