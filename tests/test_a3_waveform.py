"""A3 per-track waveform tests (NEXT_TASK: ondas reales por pista A3).

The source WAV is written sample by sample (loud first half, quiet
second half) so slicing by source_start/duration is measured, not
assumed: the quiet half must peak ~10x lower than the loud half.
"""
from __future__ import annotations

import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import math
import shutil
import struct
import tempfile
import unittest
import wave
from pathlib import Path

from fusion.waveform import audio_peaks, bucket_peaks, peaks_for_layer


def _write_two_tone_wav(path, seconds=3.0, rate=8000):
    """First half sine at amplitude 0.9, second half at 0.09."""
    frames = int(seconds * rate)
    half = frames // 2
    with wave.open(str(path), 'wb') as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        data = bytearray()
        for i in range(frames):
            amp = 0.9 if i < half else 0.09
            value = int(amp * 32767 * math.sin(2 * math.pi * 440 * i / rate))
            data += struct.pack('<h', value)
        out.writeframes(bytes(data))


class BucketPeaksTests(unittest.TestCase):
    def test_silence_is_zero_and_full_scale_is_one(self):
        self.assertEqual(bucket_peaks([0] * 100, 10), [0.0] * 10)
        peaks = bucket_peaks([32767, -32768] * 50, 10)
        self.assertTrue(all(p == 1.0 for p in peaks))

    def test_bucket_count_and_range(self):
        samples = [int(10000 * math.sin(i / 5)) for i in range(1000)]
        peaks = bucket_peaks(samples, 25)
        self.assertLessEqual(len(peaks), 25)
        self.assertGreater(len(peaks), 20)
        self.assertTrue(all(0.0 <= p <= 1.0 for p in peaks))
        self.assertGreater(max(peaks), 0.25)

    def test_empty_samples_give_empty_waveform(self):
        self.assertEqual(bucket_peaks([], 10), [])

    def test_invalid_buckets_rejected(self):
        for bad in (0, 7, 4097, 2.5, True, 'x'):
            with self.assertRaises(ValueError, msg=str(bad)):
                bucket_peaks([1, 2, 3], bad)


@unittest.skipUnless(shutil.which('ffmpeg'), 'Requires FFmpeg')
class AudioPeaksTests(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.music = Path(self._dir.name) / 'two-tone.wav'
        _write_two_tone_wav(self.music)

    def tearDown(self):
        self._dir.cleanup()

    def test_loud_half_peaks_high(self):
        peaks = audio_peaks(self.music, source_start=0, duration=1.5, buckets=60)
        self.assertGreater(len(peaks), 40)
        self.assertTrue(all(0.0 <= p <= 1.0 for p in peaks))
        self.assertGreater(max(peaks), 0.8)

    def test_quiet_half_peaks_low_proves_slicing(self):
        loud = audio_peaks(self.music, source_start=0, duration=1.5, buckets=60)
        quiet = audio_peaks(self.music, source_start=1.5, duration=1.5, buckets=60)
        self.assertLess(max(quiet), 0.2)
        self.assertGreater(max(loud), max(quiet) * 4)

    def test_peaks_for_layer_uses_layer_slice(self):
        layer = {'path': str(self.music), 'source_start': 1.5, 'duration': 1.5}
        peaks = peaks_for_layer(layer, buckets=60)
        self.assertLess(max(peaks), 0.2)
        layer_loud = {'path': str(self.music), 'source_start': 0, 'duration': 1.5}
        self.assertGreater(max(peaks_for_layer(layer_loud, buckets=60)), 0.8)

    def test_invalid_requests_rejected(self):
        with self.assertRaises(FileNotFoundError):
            audio_peaks(Path(self._dir.name) / 'missing.wav')
        with self.assertRaises(ValueError):
            audio_peaks(self.music, source_start=-1)
        with self.assertRaises(ValueError):
            audio_peaks(self.music, duration=0)
        with self.assertRaises(ValueError):
            peaks_for_layer({'source_start': 0})
        with self.assertRaises(ValueError):
            peaks_for_layer('not-a-dict')


try:
    from PySide6.QtWidgets import QApplication
    from fusion.studio_qt import TimelineCanvas, _envelope
except ImportError:
    QApplication = None


class _Clip:
    start = 0.0
    end = 3.0
    duration = 3.0
    label = 'Clip'
    effect = 'clean'


class _Doc:
    output_duration = 3.0
    media_info = {'duration': 3.0}
    clips = [_Clip()]
    layers = {'images': [], 'audio': [{
        'path': '/music.wav', 'start': 0.0, 'source_start': 0.0,
        'duration': 3.0, 'gain': 0.5,
        'gain_envelope': [{'t': 0.0, 'gain': 0.0}, {'t': 3.0, 'gain': 1.0}],
    }]}


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
class TimelineA3WaveformTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_canvas_draws_waveform_lines_only_with_data(self):
        canvas = TimelineCanvas()
        canvas.set_document(_Doc())
        without = len(canvas._scene.items())
        canvas.set_layer_waveform(0, [0.6] * 60)
        self.assertEqual(canvas.layer_waveforms[0], [0.6] * 60)
        self.assertGreater(len(canvas._scene.items()), without)
        canvas.drop_layer_waveform(0)
        self.assertEqual(canvas.layer_waveforms, {})
        canvas.close()

    def test_envelope_backwards_compatible(self):
        with tempfile.TemporaryDirectory() as tmp:
            music = Path(tmp) / 'two-tone.wav'
            _write_two_tone_wav(music)
            peaks = _envelope(str(music))
            self.assertTrue(peaks)
            self.assertGreater(max(peaks), 0.8)
            self.assertEqual(_envelope(str(Path(tmp) / 'missing.wav')), [])


if __name__ == '__main__':
    unittest.main()
