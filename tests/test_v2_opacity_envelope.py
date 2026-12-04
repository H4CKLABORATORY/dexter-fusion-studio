"""V2 image opacity-envelope tests (symmetric to the A3 gain envelope).

Pure validation/interpolation/expression tests plus a measured render
check: a red overlay over a blue base follows its opacity keyframes
(invisible -> full -> invisible) while a layer without an envelope
renders exactly as before (fixed opacity, no geq segment).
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
    compose_layers, layer_opacity_at, opacity_at,
    opacity_envelope_expression, validate_layers,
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


ENVELOPE = [{'t': 0, 'opacity': 0}, {'t': 2, 'opacity': 1},
            {'t': 3, 'opacity': 0}]


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'Requires FFmpeg')
class V2OpacityEnvelopeTests(unittest.TestCase):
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

    def _source(self, root):
        source = root / 'original.mp4'
        _run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin',
              '-y', '-f', 'lavfi', '-i', 'color=c=blue:s=320x180:r=15:d=3',
              '-f', 'lavfi', '-i',
              'sine=frequency=220:sample_rate=48000:duration=3',
              '-c:v', 'mpeg4', '-q:v', '5', '-c:a', 'aac', '-shortest',
              str(source)])
        return source

    def test_envelope_absent_by_default(self):
        entry = self._layers()['images'][0]
        self.assertNotIn('opacity_envelope', entry)

    def test_explicit_envelope_is_canonicalized(self):
        entry = self._layers(opacity_envelope=ENVELOPE)['images'][0]
        self.assertEqual(entry['opacity_envelope'],
                         [{'t': 0.0, 'opacity': 0.0},
                          {'t': 2.0, 'opacity': 1.0},
                          {'t': 3.0, 'opacity': 0.0}])

    def test_invalid_envelopes_rejected(self):
        bad = [
            [{'t': 0, 'opacity': 0}],                       # <2 keyframes
            [{'t': 0, 'opacity': 0}] * 33,                  # >32 keyframes
            [{'t': .5, 'opacity': 0}, {'t': 1, 'opacity': 1}],  # first != 0
            [{'t': 0, 'opacity': 0}, {'t': 0, 'opacity': 1}],   # not increasing
            [{'t': 0, 'opacity': 0}, {'t': 2, 'opacity': 1},
             {'t': 1, 'opacity': .5}],                      # decreasing
            [{'t': 0, 'opacity': 0}, {'t': 3.1, 'opacity': 1}],  # beyond layer
            [{'t': 0, 'opacity': 0}, {'t': 1, 'opacity': 1.1}],  # opacity > 1
            [{'t': 0, 'opacity': 0}, {'t': 1, 'opacity': -.1}],  # opacity < 0
            [{'t': 0, 'opacity': True}, {'t': 1, 'opacity': 1}],  # bool
            [{'t': 0}, {'t': 1, 'opacity': 1}],             # missing opacity
            ['x', {'t': 1, 'opacity': 1}],                  # non-dict keyframe
            'not-a-list',
        ]
        for envelope in bad:
            with self.subTest(envelope=envelope):
                with self.assertRaises(ValueError):
                    self._layers(opacity_envelope=envelope)

    def test_opacity_at_interpolates_linearly(self):
        self.assertEqual(opacity_at(None, 1.5, base_opacity=.6), .6)
        self.assertEqual(opacity_at(ENVELOPE, 0), 0.0)
        self.assertEqual(opacity_at(ENVELOPE, 1), 0.5)
        self.assertEqual(opacity_at(ENVELOPE, 2), 1.0)
        self.assertEqual(opacity_at(ENVELOPE, 2.5), 0.5)
        self.assertEqual(opacity_at(ENVELOPE, 3), 0.0)
        self.assertEqual(opacity_at(ENVELOPE, 9), 0.0)  # last keyframe holds

    def test_layer_opacity_at_envelope_replaces_fixed_and_fades_multiply(self):
        layer = self._layers(opacity=.9,
                             opacity_envelope=ENVELOPE)['images'][0]
        self.assertEqual(layer_opacity_at(layer, 0.5), 0.0)   # before start
        self.assertEqual(layer_opacity_at(layer, 1), 0.0)     # envelope head
        self.assertEqual(layer_opacity_at(layer, 2), 0.5)     # not .9 * .5
        self.assertEqual(layer_opacity_at(layer, 3), 1.0)     # envelope peak
        self.assertEqual(layer_opacity_at(layer, 4), 0.0)     # envelope tail
        self.assertEqual(layer_opacity_at(layer, 4.5), 0.0)   # after end
        faded = self._layers(opacity_envelope=ENVELOPE,
                             fade_in=2)['images'][0]
        # At local t=1: envelope .5 x fade factor .5 = .25.
        self.assertEqual(layer_opacity_at(faded, 2), 0.25)

    def test_opacity_envelope_expression(self):
        expr = opacity_envelope_expression(ENVELOPE, start=1)
        self.assertEqual(
            expr,
            'if(lt((T-1.0000),2.0000),'
            '(0.0000+(1.0000-0.0000)*((T-1.0000)-0.0000)/2.0000),'
            'if(lt((T-1.0000),3.0000),'
            '(1.0000+(0.0000-1.0000)*((T-1.0000)-2.0000)/1.0000),'
            '0.0000))')
        expr0 = opacity_envelope_expression(
            [{'t': 0, 'opacity': .2}, {'t': 1, 'opacity': .8}])
        self.assertEqual(
            expr0,
            'if(lt(T,1.0000),(0.2000+(0.8000-0.2000)*(T-0.0000)/1.0000),'
            '0.8000)')

    def test_filter_unchanged_without_envelope(self):
        cmd, filters = [], []
        compose_layers(cmd, filters, '[0:v]', '[0:a]', first_input=1,
                       layers=self._layers(opacity=.6), width=320, height=180)
        self.assertIn('colorchannelmixer=aa=0.6000[layerimg0]', filters[0])
        self.assertNotIn('geq', filters[0])

    def test_filter_uses_geq_with_envelope_and_absolute_opacity(self):
        cmd, filters = [], []
        compose_layers(cmd, filters, '[0:v]', '[0:a]', first_input=1,
                       layers=self._layers(opacity=.6,
                                           opacity_envelope=ENVELOPE),
                       width=320, height=180)
        # The envelope is absolute: the fixed .6 must not pre-scale alpha.
        self.assertIn('colorchannelmixer=aa=1.0000', filters[0])
        self.assertIn("geq=r='r(X,Y)'", filters[0])
        self.assertIn("a='alpha(X,Y)*(if(lt((T-1.0000),2.0000),", filters[0])
        self.assertIn('[layerimg0]', filters[0])

    def test_filter_combines_envelope_and_fade(self):
        cmd, filters = [], []
        compose_layers(cmd, filters, '[0:v]', '[0:a]', first_input=1,
                       layers=self._layers(opacity_envelope=ENVELOPE,
                                           fade_in=1),
                       width=320, height=180)
        self.assertIn(')*(min(1,max(0,(T-1.0000)/1.0000)))', filters[0])

    def test_model_add_image_carries_envelope(self):
        root = Path(self._dir.name)
        source = self._source(root)
        folder, _ = create_project(root / 'work', 'V2 envelope', str(source),
                                   profile='freefire_short',
                                   platform='youtube')
        doc = StudioDocument(folder)
        doc.add_image(str(self.image), start=0, end=3,
                      opacity_envelope=ENVELOPE)
        entry = doc.layers['images'][0]
        self.assertEqual(entry['opacity_envelope'][1],
                         {'t': 2.0, 'opacity': 1.0})
        doc.update_layer('images', 0,
                         opacity_envelope=[{'t': 0, 'opacity': 1},
                                           {'t': 3, 'opacity': 1}])
        self.assertEqual(doc.layers['images'][0]['opacity_envelope'][0],
                         {'t': 0.0, 'opacity': 1.0})

    def test_real_render_follows_envelope(self):
        root = Path(self._dir.name)
        source = self._source(root)
        folder, _ = create_project(root / 'work', 'V2 envelope render',
                                   str(source), profile='freefire_short',
                                   platform='youtube')
        doc = StudioDocument(folder)
        doc.add_image(str(self.image), start=0, end=3, width=.35, x=.5,
                      y=.5, opacity=1, opacity_envelope=ENVELOPE)
        doc.save()
        apply_timeline(folder, overwrite=True)
        output = export_plan(folder)
        self.assertTrue(output.exists())
        # Head of the envelope (opacity ~.1): still (almost) blue.
        head = _pixel(output, 0.2)
        self.assertGreater(head[2], 180)
        self.assertLess(head[0], 100)
        # Middle of the rise (t=1, opacity .5): a real blend.
        mid = _pixel(output, 1.0)
        self.assertGreater(mid[0], 80)
        self.assertLess(mid[0], 180)
        self.assertGreater(mid[2], 80)
        self.assertLess(mid[2], 180)
        # Envelope peak (t=2): full red.
        full = _pixel(output, 2.0)
        self.assertGreater(full[0], 200)
        self.assertLess(full[2], 80)
        # Tail of the fall (t=2.9, opacity ~.1): back towards blue.
        tail = _pixel(output, 2.9)
        self.assertLess(tail[0], 100)
        self.assertGreater(tail[2], 140)


if __name__ == '__main__':
    unittest.main()
