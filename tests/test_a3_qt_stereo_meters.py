"""Qt timeline paints the A3 stereo meter bars (fusion-a3-qt-stereo-meters).

Before this piece the meter bar under the waveform painted the single
mono peak of summarize_levels even though levels_for_layer already
measured per-channel peaks after the pan (measured probe: left at
-6 dB and right silent painted ONE yellow bar at 90 %). Now
summarize_levels_stereo summarizes the measured per-channel keys and
the canvas paints two thin bars, left over right, each with its own
fraction, zone colour and clipping; mono-only entries keep the old
single bar and summarize_levels_stereo returns None for them.
"""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import math
import struct
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace

from fusion.audio_meters import summarize_levels_stereo

try:
    from PySide6.QtWidgets import QApplication
    from PySide6.QtWidgets import QGraphicsRectItem
    from fusion.studio_qt import LayerMeterWorker, TimelineCanvas
except ImportError:
    QApplication = None

ZONE_COLORS = {'#FF5A5A', '#FFCE72', '#2ECC71', '#64758E'}
BG = '#263449'


def entry(left_peak, right_peak, **kw):
    base = {'peak': max(left_peak, right_peak), 'rms': 0.3,
            'peak_db': -6.02, 'rms_db': -10.46, 'clipped': False,
            'left_peak': left_peak, 'left_rms': left_peak * 0.6,
            'left_peak_db': -6.02 if left_peak else -120.0,
            'left_rms_db': -10.46 if left_peak else -120.0,
            'right_peak': right_peak, 'right_rms': right_peak * 0.6,
            'right_peak_db': -6.02 if right_peak else -120.0,
            'right_rms_db': -10.46 if right_peak else -120.0}
    base.update(kw)
    return base


def meter_rects(canvas):
    """Meter-zone rects: (backgrounds, fills) as (y, width, color)."""
    bgs, fills = [], []
    for item in canvas.scene().items():
        if isinstance(item, QGraphicsRectItem):
            r = item.rect()
            if r.height() > 3.5:
                continue
            color = item.brush().color().name().upper()
            if color == BG:
                bgs.append((r.y(), r.width(), color))
            elif color in ZONE_COLORS:
                fills.append((r.y(), r.width(), color))
    return sorted(bgs), sorted(fills)


class SummarizeStereoTests(unittest.TestCase):
    def test_per_channel_peak_rms_and_clip(self):
        levels = [entry(0.5, 0.25), entry(0.25, 1.0)]
        summary = summarize_levels_stereo(levels)
        self.assertEqual(summary['left_peak'], 0.5)
        self.assertEqual(summary['right_peak'], 1.0)
        self.assertEqual(summary['left_peak_db'], -6.02)
        self.assertEqual(summary['right_peak_db'], 0.0)
        self.assertFalse(summary['left_clipped'])
        self.assertTrue(summary['right_clipped'])
        self.assertEqual(summary['windows'], 2)

    def test_mono_only_entries_return_none(self):
        mono = [{'peak': 0.5, 'rms': 0.3, 'peak_db': -6.02,
                 'rms_db': -10.46, 'clipped': False}]
        self.assertIsNone(summarize_levels_stereo(mono))
        self.assertIsNone(summarize_levels_stereo([]))
        self.assertIsNone(summarize_levels_stereo(None))


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
class QtStereoMeterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def make_canvas(self, entries):
        layer = {'path': '/tmp/x.wav', 'start': 0.0, 'duration': 4.0,
                 'gain': 1.0}
        doc = SimpleNamespace(
            clips=[], layers={'images': [], 'audio': [layer]},
            output_duration=10.0, media_info={'duration': 10.0})
        canvas = TimelineCanvas()
        canvas.set_document(doc)
        canvas.set_layer_meter(0, entries)
        return canvas

    def test_hard_pan_right_leaves_left_bar_empty(self):
        canvas = self.make_canvas([entry(0.0, 0.5)] * 12)
        bgs, fills = meter_rects(canvas)
        self.assertEqual(len(bgs), 2)          # two lane backgrounds
        self.assertEqual(len(fills), 1)        # only the right bar fills
        self.assertGreater(fills[0][0], bgs[0][0])  # fill is the lower lane
        self.assertGreater(fills[0][1], 100.0)      # -6 dB ≈ 90 % of 192

    def test_both_channels_paint_their_own_bar(self):
        canvas = self.make_canvas([entry(0.5, 0.5)] * 12)
        bgs, fills = meter_rects(canvas)
        self.assertEqual(len(bgs), 2)
        self.assertEqual(len(fills), 2)
        self.assertLess(fills[0][0], fills[1][0])  # left lane above right

    def test_clipping_channel_turns_red_only(self):
        loud = entry(1.0, 0.1)
        loud['left_peak_db'] = 0.0
        loud['right_peak_db'] = -20.0
        canvas = self.make_canvas([loud] * 12)
        _, fills = meter_rects(canvas)
        self.assertEqual(len(fills), 2)
        by_lane = {round(y): color for y, _, color in fills}
        colors = sorted(by_lane.values())
        self.assertEqual(colors, ['#2ECC71', '#FF5A5A'])  # green + clip red

    def test_mono_only_entries_keep_single_bar(self):
        mono = [{'peak': 0.5, 'rms': 0.3, 'peak_db': -6.02,
                 'rms_db': -10.46, 'clipped': False}] * 12
        canvas = self.make_canvas(mono)
        bgs, fills = meter_rects(canvas)
        self.assertEqual(len(bgs), 1)
        self.assertEqual(len(fills), 1)

    def test_worker_delivers_per_channel_keys_from_real_wav(self):
        path = Path('/tmp/qt_stereo_meter_probe.wav')
        frames = bytearray()
        rate = 8000
        for i in range(int(2 * rate)):
            t = i / rate
            left = int(0.5 * 32767 * math.sin(2 * math.pi * 220 * t))
            right = int(0.25 * 32767 * math.sin(2 * math.pi * 330 * t))
            frames += struct.pack('<hh', left, right)
        with wave.open(str(path), 'wb') as out:
            out.setnchannels(2)
            out.setsampwidth(2)
            out.setframerate(rate)
            out.writeframes(bytes(frames))
        layer = {'path': str(path), 'source_start': 0, 'duration': 2.0,
                 'gain': 1.0, 'pan': 1.0}
        worker = LayerMeterWorker(2, layer)
        captured = []
        worker.finished_meter.connect(
            lambda idx, data: captured.append((idx, data)))
        worker.run()
        self.assertEqual(len(captured), 1)
        idx, data = captured[0]
        self.assertEqual(idx, 2)
        self.assertTrue(data)
        summary = summarize_levels_stereo(data)
        self.assertIsNotNone(summary)
        # Hard pan right: left channel measures silence, as the render.
        self.assertEqual(summary['left_peak'], 0.0)
        self.assertGreater(summary['right_peak'], 0.1)


if __name__ == '__main__':
    unittest.main()
