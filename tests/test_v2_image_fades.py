"""V2 image fade_in/fade_out tests (symmetric to the A3 audio fades).

Pure validation/factor/expression tests plus a measured render check:
a red overlay over a blue base rises with its fade-in (curve-shaped,
not just linear) and falls with its fade-out, while a layer without
fades renders exactly as before.
"""
from __future__ import annotations

import shutil
import struct
import subprocess
import tempfile
import unittest
import zlib
from pathlib import Path

from fusion.composition_layers import (
    compose_layers, image_fade_expression, layer_opacity_at,
    validate_layers,
)
from fusion.engine import export_plan
from fusion.phase2 import apply_timeline
from fusion.project import create_project
from fusion.studio_model import StudioDocument


def _run(args):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE).stdout


def _png(path, color=(250, 25, 35), width=96, height=64):
    def chunk(name, data):
        return (struct.pack('>I', len(data)) + name + data +
                struct.pack('>I', zlib.crc32(name + data) & 0xffffffff))
    pixels = (bytes([0]) + bytes([*color, 255]) * width) * height
    path.write_bytes(
        b'\x89PNG\r\n\x1a\n' +
        chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 6, 0, 0, 0)) +
        chunk(b'IDAT', zlib.compress(pixels, 9)) + chunk(b'IEND', b''))


def _pixel(video, time):
    raw = _run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin',
                '-ss', str(time), '-i', str(video), '-vf',
                'crop=2:2:(iw-2)/2:(ih-2)/2,format=rgb24',
                '-frames:v', '1', '-f', 'rawvideo', 'pipe:1'])
    return raw[:3]


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'Requires FFmpeg')
class V2ImageFadesTests(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.image = Path(self._dir.name) / 'banner.png'
        _png(self.image)

    def tearDown(self):
        self._dir.cleanup()

    def _layers(self, **extra):
        raw = {'path': str(self.image), 'start': 1, 'end': 4,
               'width': .35, 'x': .5, 'y': .5, 'opacity': 1}
        raw.update(extra)
        return validate_layers({'images': [raw]}, 5)

    def test_defaults_are_zero_linear_and_always_present(self):
        entry = self._layers()['images'][0]
        self.assertEqual(entry['fade_in'], 0.0)
        self.assertEqual(entry['fade_out'], 0.0)
        self.assertEqual(entry['fade_in_curve'], 'linear')
        self.assertEqual(entry['fade_out_curve'], 'linear')

    def test_explicit_fades_and_curves_are_canonicalized(self):
        entry = self._layers(fade_in=1, fade_out=.5,
                             fade_in_curve='smooth',
                             fade_out_curve='exponential')['images'][0]
        self.assertEqual(entry['fade_in'], 1.0)
        self.assertEqual(entry['fade_out'], 0.5)
        self.assertEqual(entry['fade_in_curve'], 'smooth')
        self.assertEqual(entry['fade_out_curve'], 'exponential')
        # Sum exactly equal to the layer duration (end-start) is allowed.
        entry = self._layers(fade_in=2, fade_out=1)['images'][0]
        self.assertEqual(entry['fade_in'] + entry['fade_out'], 3.0)

    def test_invalid_fades_rejected(self):
        bad = [
            {'fade_in': -0.1}, {'fade_out': -1},
            {'fade_in': 3.1}, {'fade_out': 4},
            {'fade_in': 2, 'fade_out': 1.5},   # sum beyond layer duration
            {'fade_in': True}, {'fade_out': 'x'},
            {'fade_in_curve': 'bounce'}, {'fade_out_curve': ''},
            {'fade_in_curve': 3},
        ]
        for extra in bad:
            with self.subTest(extra=extra):
                with self.assertRaises(ValueError):
                    self._layers(**extra)

    def test_opacity_at_ramps_and_window(self):
        layer = self._layers(fade_in=2, fade_out=1,
                             opacity=.8)['images'][0]
        self.assertEqual(layer_opacity_at(layer, 0.5), 0.0)   # before start
        self.assertEqual(layer_opacity_at(layer, 1), 0.0)     # fade-in head
        self.assertEqual(layer_opacity_at(layer, 2), 0.4)     # half ramp * .8
        self.assertEqual(layer_opacity_at(layer, 3), 0.8)     # plateau
        self.assertEqual(layer_opacity_at(layer, 3.5), 0.4)   # half fade-out
        self.assertEqual(layer_opacity_at(layer, 4), 0.0)     # fade-out tail
        self.assertEqual(layer_opacity_at(layer, 4.5), 0.0)   # after end

    def test_opacity_at_curves_shape_the_ramp(self):
        layer = self._layers(fade_in=2,
                             fade_in_curve='exponential')['images'][0]
        # Progress 0.5 shaped by p^2 -> 0.25 of the fixed opacity (1).
        self.assertEqual(layer_opacity_at(layer, 2), 0.25)
        layer = self._layers(fade_in=2,
                             fade_in_curve='logarithmic')['images'][0]
        self.assertAlmostEqual(layer_opacity_at(layer, 2),
                               round(0.5 ** 0.5, 4))
        # Keyframe ends keep their exact value under any curve.
        self.assertEqual(layer_opacity_at(layer, 3), 1.0)

    def test_opacity_at_without_fades_is_fixed_opacity(self):
        layer = self._layers(opacity=.6)['images'][0]
        self.assertEqual(layer_opacity_at(layer, 1), 0.6)
        self.assertEqual(layer_opacity_at(layer, 2.5), 0.6)
        self.assertEqual(layer_opacity_at(layer, 4), 0.6)
        self.assertEqual(layer_opacity_at(layer, 0.9), 0.0)

    def test_image_fade_expression(self):
        self.assertEqual(image_fade_expression(self._layers()['images'][0]),
                         '1')
        item = self._layers(fade_in=1)['images'][0]
        self.assertEqual(image_fade_expression(item),
                         'min(1,max(0,(T-1.0000)/1.0000))')
        item = self._layers(fade_out=1)['images'][0]
        self.assertEqual(image_fade_expression(item),
                         'min(1,max(0,(4.0000-T)/1.0000))')
        item = self._layers(fade_in=1, fade_in_curve='exponential',
                            fade_out=1)['images'][0]
        both = image_fade_expression(item)
        self.assertIn('pow(min(1,max(0,(T-1.0000)/1.0000)),2)', both)
        self.assertTrue(both.startswith('min('))

    def test_filter_unchanged_without_fades(self):
        cmd, filters = [], []
        compose_layers(cmd, filters, '[0:v]', '[0:a]', first_input=1,
                       layers=self._layers(), width=320, height=180)
        self.assertEqual(len(filters), 1 + 1)  # image chain + overlay
        self.assertIn('colorchannelmixer=aa=1.0000[layerimg0]', filters[0])
        self.assertNotIn('geq', filters[0])

    def test_filter_uses_geq_alpha_expression_with_fades(self):
        cmd, filters = [], []
        compose_layers(cmd, filters, '[0:v]', '[0:a]', first_input=1,
                       layers=self._layers(fade_in=1), width=320, height=180)
        self.assertIn("geq=r='r(X,Y)'", filters[0])
        self.assertIn("a='alpha(X,Y)*(min(1,max(0,(T-1.0000)/1.0000)))'",
                      filters[0])
        self.assertIn('[layerimg0]', filters[0])

    def test_model_add_image_carries_fades(self):
        root = Path(self._dir.name)
        source = root / 'original.mp4'
        _run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin',
              '-y', '-f', 'lavfi', '-i', 'color=c=blue:s=320x180:r=15:d=3',
              '-f', 'lavfi', '-i',
              'sine=frequency=220:sample_rate=48000:duration=3',
              '-c:v', 'mpeg4', '-q:v', '5', '-c:a', 'aac', '-shortest',
              str(source)])
        folder, _ = create_project(root / 'work', 'V2 fades', str(source),
                                   profile='freefire_short',
                                   platform='youtube')
        doc = StudioDocument(folder)
        doc.add_image(str(self.image), start=0, end=3, fade_in=1,
                      fade_in_curve='exponential')
        entry = doc.layers['images'][0]
        self.assertEqual(entry['fade_in'], 1)
        self.assertEqual(entry['fade_in_curve'], 'exponential')
        doc.update_layer('images', 0, fade_out=.5)
        self.assertEqual(doc.layers['images'][0]['fade_out'], .5)

    def test_real_render_fades_in_with_curve_and_out(self):
        root = Path(self._dir.name)
        source = root / 'original.mp4'
        _run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin',
              '-y', '-f', 'lavfi', '-i', 'color=c=blue:s=320x180:r=15:d=3',
              '-f', 'lavfi', '-i',
              'sine=frequency=220:sample_rate=48000:duration=3',
              '-c:v', 'mpeg4', '-q:v', '5', '-c:a', 'aac', '-shortest',
              str(source)])
        folder, _ = create_project(root / 'work', 'V2 fade render',
                                   str(source), profile='freefire_short',
                                   platform='youtube')
        doc = StudioDocument(folder)
        doc.add_image(str(self.image), start=0, end=3, width=.35, x=.5,
                      y=.5, opacity=1, fade_in=2,
                      fade_in_curve='exponential', fade_out=1)
        doc.save()
        apply_timeline(folder, overwrite=True)
        output = export_plan(folder)
        self.assertTrue(output.exists())
        # Head of the fade-in: still (almost) the blue base.
        head = _pixel(output, 0.2)
        self.assertGreater(head[2], 200)
        self.assertLess(head[0], 80)
        # Middle of the exponential fade-in (t=1, progress .5 -> factor
        # .25): red channel near a quarter of full, clearly below the
        # linear halfway blend (~125).
        mid = _pixel(output, 1.0)
        self.assertGreater(mid[0], 25)
        self.assertLess(mid[0], 100)
        self.assertGreater(mid[2], 140)
        # Plateau right where the fade-in completes (t=2.0): full red.
        full = _pixel(output, 2.0)
        self.assertGreater(full[0], 200)
        self.assertLess(full[2], 80)
        # Tail of the fade-out (t=2.9, factor ~.1): back towards blue.
        tail = _pixel(output, 2.9)
        self.assertLess(tail[0], 100)
        self.assertGreater(tail[2], 140)


if __name__ == '__main__':
    unittest.main()
