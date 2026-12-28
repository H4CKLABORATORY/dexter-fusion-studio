"""A3 audio meter tests (NEXT_TASK: medidores de audio).

The source WAV is written sample by sample (loud sine, quiet sine,
digital silence, full-scale) so every dB figure is measured against
a known amplitude, not assumed: 0.5 amplitude must read ≈ -6.02 dBFS
peak and a full-scale window must report clipping.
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

from fusion.audio_meters import (
    SILENCE_DB, audio_levels, classify_db, db_to_fraction, decayed_peak,
    levels_for_layer, samples_levels, summarize_levels, to_dbfs,
)


def _write_wav(path, seconds=2.0, rate=8000, amp=0.5):
    frames = int(seconds * rate)
    with wave.open(str(path), 'wb') as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        data = bytearray()
        for i in range(frames):
            value = int(amp * 32767 * math.sin(2 * math.pi * 440 * i / rate))
            data += struct.pack('<h', value)
        out.writeframes(bytes(data))


class PureLevelTests(unittest.TestCase):
    def test_dbfs_known_values(self):
        self.assertEqual(to_dbfs(1.0), 0.0)
        self.assertAlmostEqual(to_dbfs(0.5), -6.02, places=2)
        self.assertAlmostEqual(to_dbfs(0.1), -20.0, places=2)
        self.assertEqual(to_dbfs(0.0), SILENCE_DB)

    def test_silence_measures_as_silence(self):
        levels = samples_levels([0] * 1000, 10)
        self.assertEqual(len(levels), 10)
        self.assertTrue(all(e['peak_db'] == SILENCE_DB for e in levels))
        summary = summarize_levels(levels)
        self.assertEqual(summary['peak_db'], SILENCE_DB)
        self.assertFalse(summary['clipped'])
        self.assertEqual(classify_db(summary['peak_db']), 'silence')

    def test_half_scale_sine_peak_and_rms(self):
        samples = [int(0.5 * 32767 * math.sin(i / 3)) for i in range(8000)]
        levels = samples_levels(samples, 8)
        summary = summarize_levels(levels)
        self.assertAlmostEqual(summary['peak_db'], -6.02, delta=0.3)
        # Sine RMS is peak -3.01 dB.
        self.assertAlmostEqual(summary['rms_db'], -9.03, delta=0.4)
        self.assertFalse(summary['clipped'])

    def test_full_scale_reports_clipping_and_red_zone(self):
        levels = samples_levels([32767, -32767] * 500, 5)
        self.assertTrue(all(e['clipped'] for e in levels))
        summary = summarize_levels(levels)
        self.assertEqual(summary['peak_db'], 0.0)
        self.assertEqual(classify_db(summary['peak_db']), 'red')

    def test_zones_and_bar_fraction(self):
        self.assertEqual(classify_db(-30.0), 'green')
        self.assertEqual(classify_db(-6.0), 'yellow')
        self.assertEqual(db_to_fraction(0.0), 1.0)
        self.assertEqual(db_to_fraction(-60.0), 0.0)
        self.assertEqual(db_to_fraction(SILENCE_DB), 0.0)
        self.assertAlmostEqual(db_to_fraction(-30.0), 0.5)

    def test_peak_hold_decays_at_fixed_rate(self):
        self.assertEqual(decayed_peak(-6.0, -20.0, 0.0), -6.0)
        self.assertEqual(decayed_peak(-6.0, -20.0, 0.5), -16.0)
        self.assertEqual(decayed_peak(-6.0, -3.0, 1.0), -3.0)
        with self.assertRaises(ValueError):
            decayed_peak(-6.0, -20.0, -1.0)

    def test_invalid_windows_rejected(self):
        for bad in (0, 1025, 2.5, True, 'x'):
            with self.assertRaises(ValueError, msg=str(bad)):
                samples_levels([1, 2, 3], bad)
        self.assertEqual(samples_levels([], 10), [])
        self.assertEqual(summarize_levels([])['windows'], 0)


@unittest.skipUnless(shutil.which('ffmpeg'), 'Requires FFmpeg')
class AudioLevelsTests(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.half = Path(self._dir.name) / 'half.wav'
        _write_wav(self.half, amp=0.5)
        self.quiet = Path(self._dir.name) / 'quiet.wav'
        _write_wav(self.quiet, amp=0.05)

    def tearDown(self):
        self._dir.cleanup()

    def test_decoded_fragment_measures_known_amplitude(self):
        levels = audio_levels(self.half, duration=2.0, windows=16)
        summary = summarize_levels(levels)
        self.assertAlmostEqual(summary['peak_db'], -6.02, delta=0.5)
        self.assertFalse(summary['clipped'])

    def test_quiet_file_measures_about_20_db_lower(self):
        loud = summarize_levels(audio_levels(self.half, duration=2.0, windows=16))
        quiet = summarize_levels(audio_levels(self.quiet, duration=2.0, windows=16))
        self.assertAlmostEqual(loud['peak_db'] - quiet['peak_db'], 20.0, delta=1.0)

    def test_layer_gain_scales_the_meter(self):
        layer = {'path': str(self.half), 'source_start': 0, 'duration': 2.0,
                 'gain': 1.0}
        summary = summarize_levels(levels_for_layer(layer, windows=16))
        self.assertAlmostEqual(summary['peak_db'], -6.02, delta=0.5)
        layer_zero = dict(layer, gain=0.0)
        silent = summarize_levels(levels_for_layer(layer_zero, windows=16))
        self.assertEqual(silent['peak_db'], SILENCE_DB)

    def test_layer_gain_over_headroom_reports_clipping(self):
        layer = {'path': str(self.half), 'source_start': 0, 'duration': 2.0,
                 'gain': 2.0}
        summary = summarize_levels(levels_for_layer(layer, windows=16))
        self.assertGreater(summary['peak'], 0.99)
        self.assertTrue(summary['clipped'])

    def test_layer_envelope_scales_by_time(self):
        layer = {'path': str(self.half), 'source_start': 0, 'duration': 2.0,
                 'gain': 0.5,
                 'gain_envelope': [{'t': 0.0, 'gain': 0.0},
                                   {'t': 2.0, 'gain': 1.0}]}
        levels = levels_for_layer(layer, windows=16)
        self.assertLess(levels[0]['peak'], levels[-1]['peak'])
        self.assertLess(levels[0]['peak'], 0.1)

    def test_invalid_requests_rejected(self):
        with self.assertRaises(FileNotFoundError):
            audio_levels(Path(self._dir.name) / 'missing.wav')
        with self.assertRaises(ValueError):
            audio_levels(self.half, source_start=-1)
        with self.assertRaises(ValueError):
            levels_for_layer({'source_start': 0})
        with self.assertRaises(ValueError):
            levels_for_layer('not-a-dict')


try:
    from PySide6.QtWidgets import QApplication
    from fusion.studio_qt import TimelineCanvas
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
    }]}


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
class TimelineMeterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_canvas_stores_and_shifts_layer_meters(self):
        canvas = TimelineCanvas()
        canvas.set_document(_Doc())
        entry = {'peak': 0.5, 'rms': 0.35, 'peak_db': -6.02,
                 'rms_db': -9.13, 'clipped': False}
        canvas.set_layer_meter(0, [entry])
        canvas.set_layer_meter(1, [entry])
        self.assertEqual(canvas.layer_meters[0], [entry])
        with_meter = len(canvas._scene.items())
        canvas.layer_meters = {}
        canvas.redraw()
        self.assertGreater(with_meter, len(canvas._scene.items()))
        canvas.set_layer_meter(0, [entry])
        canvas.set_layer_meter(1, [entry])
        canvas.drop_layer_meter(0)
        self.assertEqual(list(canvas.layer_meters), [0])
        canvas.close()


if __name__ == '__main__':
    unittest.main()
