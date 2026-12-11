"""Real per-track audio waveforms (peak buckets) decoded through FFmpeg.

The V1 source already had one whole-file envelope in studio_qt; the A3
music tracks were drawn as flat blocks with no waveform of their own
(PROJECT_STATUS: «No hay formas de onda por pista A3 individual»).
This module gives every A3 layer its own real waveform, sliced by that
layer's own source_start/duration, with bounded decode cost.
peaks_for_layer_stereo adds the same waveform measured per channel
and scaled by the layer's pan (fixed or envelope), so a hard pan
reads zero on the silenced channel exactly as the render emits it.
"""
from __future__ import annotations

import array
import math
import subprocess
from pathlib import Path

from .composition_layers import layer_pan_at, pan_gains
from .media import required

MIN_BUCKETS = 8
MAX_BUCKETS = 4096


def _check_buckets(buckets):
    if isinstance(buckets, bool) or not isinstance(buckets, int):
        raise ValueError('buckets: se requiere un entero.')
    if not MIN_BUCKETS <= buckets <= MAX_BUCKETS:
        raise ValueError(f'buckets: fuera de rango {MIN_BUCKETS}–{MAX_BUCKETS}.')
    return buckets


def _check_seconds(value, label, allow_none=False):
    if value is None and allow_none:
        return None
    if isinstance(value, bool):
        raise ValueError(label + ': valor booleano inválido.')
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(label + ': se requiere un número.') from exc
    if not math.isfinite(number) or number <= 0:
        raise ValueError(label + ': debe ser un número positivo.')
    return number


def bucket_peaks(samples, buckets):
    """Peak amplitude 0..1 per bucket from s16 samples (ints -32768..32767)."""
    _check_buckets(buckets)
    values = list(samples)
    if not values:
        return []
    count = min(buckets, len(values))
    step = max(1, math.ceil(len(values) / count))
    return [
        min(1.0, max(abs(int(sample)) for sample in values[i:i + step]) / 32768.0)
        for i in range(0, len(values), step)
    ]


def _validate_slice(source_start, duration):
    """(start, length) of a fragment, with audio_peaks' own messages."""
    if isinstance(source_start, bool):
        raise ValueError('Inicio dentro del audio: valor booleano inválido.')
    try:
        start = float(source_start)
    except (TypeError, ValueError) as exc:
        raise ValueError('Inicio dentro del audio: se requiere un número.') from exc
    if not math.isfinite(start) or start < 0:
        raise ValueError('Inicio dentro del audio: debe ser >= 0.')
    length = _check_seconds(duration, 'Duración del fragmento', allow_none=True)
    return start, length


def _decode_values(source, start, length, sample_rate, timeout, channels):
    """Raw s16 samples of a fragment decoded through FFmpeg."""
    path = Path(str(source)).expanduser()
    if not path.is_file():
        raise FileNotFoundError(f'Audio no encontrado: {path}')
    cmd = [required('ffmpeg'), '-hide_banner', '-loglevel', 'error', '-nostdin',
           '-ss', f'{start:.3f}']
    if length is not None:
        cmd += ['-t', f'{length:.3f}']
    cmd += ['-i', str(path), '-vn', '-ac', str(int(channels)),
            '-ar', str(int(sample_rate)), '-f', 's16le', 'pipe:1']
    result = subprocess.run(cmd, capture_output=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError(
            'FFmpeg no pudo decodificar el audio: '
            + result.stderr.decode('utf-8', 'replace')[-500:])
    values = array.array('h')
    values.frombytes(result.stdout[:len(result.stdout) // 2 * 2])
    if not values:
        raise ValueError('El fragmento de audio no contiene muestras.')
    return values


def audio_peaks(source, *, source_start=0.0, duration=None, buckets=200,
                sample_rate=2000, timeout=35):
    """Decode a real audio fragment and return its peak buckets (0..1).

    source_start/duration select the fragment inside the file (the same
    slice the A3 render uses); decoding is mono at a low sample rate so
    memory and CPU stay bounded. Raises on missing file, bad parameters
    or a fragment with no audio samples — never invents a waveform.
    """
    _check_buckets(buckets)
    start, length = _validate_slice(source_start, duration)
    values = _decode_values(source, start, length, sample_rate, timeout, 1)
    return bucket_peaks(values, buckets)


def bucket_peaks_stereo(left, right, buckets):
    """Per-bucket peaks per channel: [{'left': 0..1, 'right': 0..1}]."""
    _check_buckets(buckets)
    left_peaks = bucket_peaks(left, buckets)
    right_peaks = bucket_peaks(right, buckets)
    return [{'left': l_peak, 'right': r_peak}
            for l_peak, r_peak in zip(left_peaks, right_peaks)]


def audio_peaks_stereo(source, *, source_start=0.0, duration=None, buckets=200,
                       sample_rate=2000, timeout=35):
    """Per-channel peak buckets of a real fragment, decoded in stereo.

    Same slice, bounds and errors as audio_peaks; a mono source decodes
    to the same signal on both channels (FFmpeg upmix), never invented.
    """
    _check_buckets(buckets)
    start, length = _validate_slice(source_start, duration)
    values = _decode_values(source, start, length, sample_rate, timeout, 2)
    return bucket_peaks_stereo(values[0::2], values[1::2], buckets)


def peaks_for_layer(layer, *, buckets=200):
    """Waveform of one validated A3 layer dict (path/source_start/duration)."""
    if not isinstance(layer, dict):
        raise ValueError('Capa de audio inválida.')
    path = layer.get('path')
    if not isinstance(path, str) or not path:
        raise ValueError('Capa de audio sin ruta.')
    return audio_peaks(
        path,
        source_start=layer.get('source_start', 0),
        duration=layer.get('duration'),
        buckets=buckets,
    )


def peaks_for_layer_stereo(layer, *, buckets=200):
    """Pan-aware stereo waveform of one validated A3 layer dict.

    Each bucket carries the left/right peaks of the layer's own slice
    scaled by the pan gains at its centre (fixed pan or pan envelope,
    via layer_pan_at/pan_gains — the same balance law the render
    applies), so a hard pan reads zero on the silenced channel. The
    effective gain is NOT applied here: the timeline scales the
    waveform by layer_gain_at when drawing, exactly as it does with
    the mono peaks_for_layer, which is unchanged.
    """
    if not isinstance(layer, dict):
        raise ValueError('Capa de audio inválida.')
    path = layer.get('path')
    if not isinstance(path, str) or not path:
        raise ValueError('Capa de audio sin ruta.')
    raw = audio_peaks_stereo(
        path,
        source_start=layer.get('source_start', 0),
        duration=layer.get('duration'),
        buckets=buckets,
    )
    if not raw:
        return []
    duration = layer.get('duration')
    length = float(duration) if duration else len(raw)
    result = []
    for index, entry in enumerate(raw):
        rel = (index + 0.5) / len(raw) * length
        left_gain, right_gain = pan_gains(layer_pan_at(layer, rel))
        result.append({
            'left': round(entry['left'] * left_gain, 4),
            'right': round(entry['right'] * right_gain, 4),
        })
    return result
