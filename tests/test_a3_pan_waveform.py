"""A3 pan-aware stereo waveform tests (piece fusion-a3-pan-aware-waveform).

The stereo WAV is written sample by sample (left sine amp 0.5, right
amp 0.25) so per-channel peaks are measured, not assumed: a hard pan
must read zero on the silenced channel, exactly as the render emits
it, while the mono waveform stays exactly as it was.
"""
from __future__ import annotations

import math
import shutil
import struct
import tempfile
import unittest
import wave
from pathlib import Path

from fusion.waveform import (audio_peaks_stereo, bucket_peaks_stereo,
                             peaks_for_layer, peaks_for_layer_stereo)


def _write_stereo_wav(path, seconds=2.0, rate=8000):
    """Left sine at amplitude 0.5, right at 0.25, interleaved s16."""
    frames = int(seconds * rate)
    with wave.open(str(path), 'wb') as out:
        out.setnchannels(2)
        out.setsampwidth(2)
        out.setframerate(rate)
        data = bytearray()
        for i in range(frames):
            left = int(0.5 * 32767 * math.sin(2 * math.pi * 440 * i / rate))
            right = int(0.25 * 32767 * math.sin(2 * math.pi * 440 * i / rate))
            data += struct.pack('<hh', left, right)
        out.writeframes(bytes(data))


class BucketPeaksStereoTests(unittest.TestCase):
    def test_pairs_channels_with_known_peaks(self):
        entries = bucket_peaks_stereo([16384] * 100, [8192] * 100, 10)
        self.assertEqual(len(entries), 10)
        self.assertTrue(all(e == {'left': 0.5, 'right': 0.25} for e in entries))

    def test_empty_samples_give_empty_waveform(self):
        self.assertEqual(bucket_peaks_stereo([], [], 10), [])

    def test_invalid_buckets_rejected(self):
        for bad in (0, 7, 4097, 2.5, True, 'x'):
            with self.assertRaises(ValueError, msg=str(bad)):
                bucket_peaks_stereo([1, 2], [1, 2], bad)


@unittest.skipUnless(shutil.which('ffmpeg'), 'Requires FFmpeg')
class PanAwareWaveformTests(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.music = Path(self._dir.name) / 'stereo.wav'
        _write_stereo_wav(self.music)

    def tearDown(self):
        self._dir.cleanup()

    def _layer(self, **extra):
        layer = {'path': str(self.music), 'source_start': 0,
                 'duration': 2.0, 'gain': 0.35}
        layer.update(extra)
        return layer

    def test_audio_peaks_stereo_measures_each_channel(self):
        entries = audio_peaks_stereo(self.music, duration=2.0, buckets=20)
        self.assertEqual(len(entries), 20)
        self.assertAlmostEqual(max(e['left'] for e in entries), 0.5, delta=0.04)
        self.assertAlmostEqual(max(e['right'] for e in entries), 0.25, delta=0.04)

    def test_center_pan_keeps_both_channels(self):
        entries = peaks_for_layer_stereo(self._layer(pan=0), buckets=20)
        self.assertAlmostEqual(max(e['left'] for e in entries), 0.5, delta=0.04)
        self.assertAlmostEqual(max(e['right'] for e in entries), 0.25, delta=0.04)

    def test_hard_right_pan_silences_left_channel(self):
        entries = peaks_for_layer_stereo(self._layer(pan=1), buckets=20)
        self.assertTrue(all(e['left'] == 0.0 for e in entries))
        self.assertAlmostEqual(max(e['right'] for e in entries), 0.25, delta=0.04)
        mono = peaks_for_layer(self._layer(pan=1), buckets=20)
        self.assertGreater(max(mono), 0.3)

    def test_hard_left_pan_silences_right_channel(self):
        entries = peaks_for_layer_stereo(self._layer(pan=-1), buckets=20)
        self.assertTrue(all(e['right'] == 0.0 for e in entries))
        self.assertAlmostEqual(max(e['left'] for e in entries), 0.5, delta=0.04)

    def test_pan_envelope_evaluated_at_bucket_centres(self):
        layer = self._layer(pan_envelope=[{'t': 0.0, 'pan': -1.0},
                                          {'t': 2.0, 'pan': 1.0}])
        entries = peaks_for_layer_stereo(layer, buckets=8)
        self.assertEqual(len(entries), 8)
        # Pan goes -1 -> +1 over 2 s (pan = -1 + t at bucket centres).
        # Centre 0.125 -> pan -0.875 -> gains (1, 0.125).
        self.assertAlmostEqual(entries[0]['left'], 0.5, delta=0.03)
        self.assertAlmostEqual(entries[0]['right'], 0.03125, delta=0.03)
        # Centre 0.875 -> pan -0.125 -> gains (1, 0.875).
        self.assertAlmostEqual(entries[3]['left'], 0.5, delta=0.03)
        self.assertAlmostEqual(entries[3]['right'], 0.21875, delta=0.03)
        # Centre 1.125 -> pan +0.125 -> gains (0.875, 1).
        self.assertAlmostEqual(entries[4]['left'], 0.4375, delta=0.03)
        self.assertAlmostEqual(entries[4]['right'], 0.25, delta=0.03)
        # Centre 1.875 -> pan +0.875 -> gains (0.125, 1).
        self.assertAlmostEqual(entries[7]['left'], 0.0625, delta=0.03)
        self.assertAlmostEqual(entries[7]['right'], 0.25, delta=0.03)

    def test_invalid_requests_rejected(self):
        with self.assertRaises(ValueError):
            peaks_for_layer_stereo('not-a-dict')
        with self.assertRaises(ValueError):
            peaks_for_layer_stereo({'source_start': 0})
        with self.assertRaises(FileNotFoundError):
            audio_peaks_stereo(Path(self._dir.name) / 'missing.wav')
        with self.assertRaises(ValueError):
            audio_peaks_stereo(self.music, source_start=-1)


if __name__ == '__main__':
    unittest.main()
