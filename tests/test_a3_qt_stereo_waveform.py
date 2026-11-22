"""Qt timeline paints the A3 stereo waveform (fusion-a3-qt-stereo-waveform).

Before this piece the layer waveform worker only asked for the mono
peaks_for_layer and the canvas painting multiplied each entry by the
gain, so the per-channel buckets of peaks_for_layer_stereo crashed it
(measured probe: TypeError dict * float) and a hard pan was invisible
in the timeline. Now the worker delivers the stereo buckets and the
canvas paints left on its upper lane (green #3DF5CC) and right on the
lower lane (blue #7FB2FF), each scaled by the effective gain.
"""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import math
import struct
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace

try:
    from PySide6.QtWidgets import QApplication
    from PySide6.QtWidgets import QGraphicsLineItem
    from fusion.studio_qt import LayerWaveformWorker, TimelineCanvas
except ImportError:
    QApplication = None


def write_stereo_wav(path, seconds=2, rate=8000):
    frames = bytearray()
    for i in range(int(seconds * rate)):
        t = i / rate
        left = int(0.5 * 32767 * math.sin(2 * math.pi * 220 * t))
        right = int(0.25 * 32767 * math.sin(2 * math.pi * 330 * t))
        frames += struct.pack('<hh', left, right)
    with wave.open(str(path), 'wb') as out:
        out.setnchannels(2)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(bytes(frames))


def lane_lines(canvas):
    """Wave line items grouped by pen colour: (left_lines, right_lines)."""
    left, right = [], []
    for item in canvas.scene().items():
        if isinstance(item, QGraphicsLineItem):
            color = item.pen().color().name().upper()
            if color == '#3DF5CC':
                left.append(item)
            elif color == '#7FB2FF':
                right.append(item)
    return left, right


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
class QtStereoWaveformTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def make_canvas(self, layer):
        doc = SimpleNamespace(
            clips=[], layers={'images': [], 'audio': [layer]},
            output_duration=10.0, media_info={'duration': 10.0})
        canvas = TimelineCanvas()
        canvas.set_document(doc)
        return canvas

    def layer(self, **extra):
        base = {'path': '/tmp/x.wav', 'start': 0.0, 'duration': 4.0, 'gain': 1.0}
        base.update(extra)
        return base

    def test_stereo_buckets_paint_both_lanes(self):
        canvas = self.make_canvas(self.layer())
        canvas.set_layer_waveform(0, [{'left': 0.8, 'right': 0.4}] * 60)
        left, right = lane_lines(canvas)
        self.assertTrue(left)
        self.assertTrue(right)
        # Left lane sits above the right lane.
        self.assertLess(max(i.line().y1() for i in left),
                        min(i.line().y1() for i in right))

    def test_hard_pan_right_flattens_left_lane(self):
        canvas = self.make_canvas(self.layer())
        canvas.set_layer_waveform(0, [{'left': 0.0, 'right': 0.6}] * 60)
        left, right = lane_lines(canvas)
        self.assertTrue(left)
        self.assertTrue(right)
        for item in left:  # silenced channel: minimum-height flat ticks
            self.assertAlmostEqual(item.line().y2() - item.line().y1(), 2.0, places=3)
        self.assertTrue(any(i.line().y2() - i.line().y1() > 2.0 for i in right))

    def test_gain_scales_both_lanes(self):
        loud = self.make_canvas(self.layer())
        loud.set_layer_waveform(0, [{'left': 0.8, 'right': 0.8}] * 60)
        quiet_layer = self.layer(gain=0.25)
        quiet = self.make_canvas(quiet_layer)
        quiet.set_layer_waveform(0, [{'left': 0.8, 'right': 0.8}] * 60)
        loud_h = max(i.line().y2() - i.line().y1() for i in lane_lines(loud)[0])
        quiet_h = max(i.line().y2() - i.line().y1() for i in lane_lines(quiet)[0])
        self.assertAlmostEqual(quiet_h, loud_h * 0.25, places=2)

    def test_plain_number_entries_still_paint_mono_upper_lane(self):
        canvas = self.make_canvas(self.layer())
        canvas.set_layer_waveform(0, [0.5] * 60)
        left, right = lane_lines(canvas)
        self.assertTrue(left)
        self.assertFalse(right)

    def test_worker_delivers_stereo_buckets_from_real_wav(self):
        path = Path('/tmp/qt_stereo_probe.wav')
        write_stereo_wav(path)
        layer = {'path': str(path), 'source_start': 0, 'duration': 2.0,
                 'gain': 1.0, 'pan': 1.0}
        worker = LayerWaveformWorker(3, layer)
        captured = []
        worker.finished_layer.connect(lambda idx, data: captured.append((idx, data)))
        worker.run()
        self.assertEqual(len(captured), 1)
        idx, data = captured[0]
        self.assertEqual(idx, 3)
        self.assertTrue(data)
        self.assertTrue(all(isinstance(e, dict) and 'left' in e and 'right' in e
                            for e in data))
        # Hard pan right: the render silences the left channel, so do we.
        self.assertTrue(all(e['left'] == 0.0 for e in data))
        self.assertTrue(any(e['right'] > 0.1 for e in data))


if __name__ == '__main__':
    unittest.main()
