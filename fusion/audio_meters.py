"""Real per-track audio level meters (peak / RMS in dBFS) via FFmpeg.

NEXT_TASK asked for «medidores de audio» and PROJECT_STATUS declared
«Sin mezcla de audio de nivel DAW todavía»: the A3 music tracks showed
a waveform but no measured level, so a track could clip in the mix
with no visual warning. This module measures the same fragment the
A3 render uses (source_start/duration), post-gain (fixed gain or
gain envelope), and reports peak/RMS per window plus a summary —
never an invented level: silence measures as silence and a missing
or empty fragment raises. levels_for_layer also reports per-channel
levels after the layer's pan (fixed or envelope, balance law via
pan_gains/layer_pan_at), so a hard pan reads silence on the silenced
channel exactly as the render emits it.
"""
from __future__ import annotations

import array
import math
import subprocess
from pathlib import Path

from .composition_layers import (gain_at, layer_gain_at, layer_pan_at,
                                 pan_gains)
from .media import required

MIN_WINDOWS = 1
MAX_WINDOWS = 1024
SILENCE_DB = -120.0
FULL_SCALE = 32768.0


def _check_windows(windows):
    if isinstance(windows, bool) or not isinstance(windows, int):
        raise ValueError('windows: se requiere un entero.')
    if not MIN_WINDOWS <= windows <= MAX_WINDOWS:
        raise ValueError(f'windows: fuera de rango {MIN_WINDOWS}–{MAX_WINDOWS}.')
    return windows


def to_dbfs(linear):
    """Amplitude 0..inf to dBFS; 0 (or invalid) is SILENCE_DB, never -inf."""
    try:
        value = float(linear)
    except (TypeError, ValueError) as exc:
        raise ValueError('Nivel: se requiere un número.') from exc
    if not math.isfinite(value) or value <= 0:
        return SILENCE_DB
    return round(20.0 * math.log10(value), 2)


def db_to_fraction(db, floor_db=-60.0):
    """Map a dBFS value onto a 0..1 meter-bar fraction (floor..0 dBFS)."""
    try:
        value = float(db)
    except (TypeError, ValueError) as exc:
        raise ValueError('Nivel dB: se requiere un número.') from exc
    if not math.isfinite(value):
        return 0.0
    return min(1.0, max(0.0, (value - floor_db) / (0.0 - floor_db)))


def classify_db(db):
    """Meter zone for a peak dBFS value: silence / green / yellow / red."""
    value = float(db)
    if value <= -60.0:
        return 'silence'
    if value <= -12.0:
        return 'green'
    if value <= -3.0:
        return 'yellow'
    return 'red'


def samples_levels(samples, windows):
    """Per-window peak/RMS levels from s16 samples (ints -32768..32767).

    Each entry: {'peak', 'rms', 'peak_db', 'rms_db', 'clipped'} with
    peak/rms linear 0..1 and clipped True when a sample hits full scale.
    """
    _check_windows(windows)
    values = list(samples)
    if not values:
        return []
    count = min(windows, len(values))
    step = max(1, math.ceil(len(values) / count))
    result = []
    for i in range(0, len(values), step):
        chunk = values[i:i + step]
        peak = max(abs(int(s)) for s in chunk) / FULL_SCALE
        mean_sq = sum((int(s) / FULL_SCALE) ** 2 for s in chunk) / len(chunk)
        rms = math.sqrt(mean_sq)
        result.append({
            'peak': round(peak, 4), 'rms': round(rms, 4),
            'peak_db': to_dbfs(peak), 'rms_db': to_dbfs(rms),
            'clipped': any(abs(int(s)) >= 32767 for s in chunk),
        })
    return result


def samples_levels_stereo(left, right, windows):
    """Per-window per-channel levels from deinterleaved s16 samples.

    Each entry carries left_/right_ peak and RMS (linear and dBFS),
    measured with the same windowing as samples_levels per channel.
    """
    _check_windows(windows)
    left_levels = samples_levels(left, windows)
    right_levels = samples_levels(right, windows)
    result = []
    for l_entry, r_entry in zip(left_levels, right_levels):
        result.append({
            'left_peak': l_entry['peak'], 'left_rms': l_entry['rms'],
            'left_peak_db': l_entry['peak_db'],
            'left_rms_db': l_entry['rms_db'],
            'right_peak': r_entry['peak'], 'right_rms': r_entry['rms'],
            'right_peak_db': r_entry['peak_db'],
            'right_rms_db': r_entry['rms_db'],
        })
    return result


def summarize_levels(levels):
    """Overall summary of a levels list: worst peak, overall RMS, clipping."""
    entries = list(levels or [])
    if not entries:
        return {'peak': 0.0, 'rms': 0.0, 'peak_db': SILENCE_DB,
                'rms_db': SILENCE_DB, 'clipped': False, 'windows': 0}
    peak = max(float(e['peak']) for e in entries)
    rms = math.sqrt(sum(float(e['rms']) ** 2 for e in entries) / len(entries))
    return {
        'peak': round(peak, 4), 'rms': round(rms, 4),
        'peak_db': to_dbfs(peak), 'rms_db': to_dbfs(rms),
        'clipped': any(bool(e.get('clipped')) for e in entries),
        'windows': len(entries),
    }


def summarize_levels_stereo(levels):
    """Per-channel summary of a levels list (fusion-a3-qt-stereo-meters).

    Same shape as summarize_levels but per channel: worst peak, overall
    RMS and clipping per side, read from the left_/right_ keys that
    levels_for_layer already measures after the layer's pan. Returns
    None when no entry carries per-channel keys (older mono data), so
    callers can fall back to the mono summary instead of inventing a
    channel split that was never measured.
    """
    entries = [e for e in (levels or [])
               if isinstance(e, dict)
               and 'left_peak' in e and 'right_peak' in e]
    if not entries:
        return None
    result = {'windows': len(entries)}
    for side in ('left', 'right'):
        peak = max(float(e[f'{side}_peak']) for e in entries)
        rms = math.sqrt(
            sum(float(e[f'{side}_rms']) ** 2 for e in entries) / len(entries))
        result[f'{side}_peak'] = round(peak, 4)
        result[f'{side}_rms'] = round(rms, 4)
        result[f'{side}_peak_db'] = to_dbfs(peak)
        result[f'{side}_rms_db'] = to_dbfs(rms)
        result[f'{side}_clipped'] = peak >= 0.999
    return result


def decayed_peak(previous_db, current_db, elapsed_seconds, fall_db_per_s=20.0):
    """Peak-hold ballistics: hold the peak, then let it fall at a fixed rate."""
    for value, label in ((previous_db, 'Pico anterior'), (current_db, 'Pico actual')):
        if isinstance(value, bool):
            raise ValueError(label + ': valor booleano inválido.')
    try:
        previous = float(previous_db)
        current = float(current_db)
        elapsed = float(elapsed_seconds)
        fall = float(fall_db_per_s)
    except (TypeError, ValueError) as exc:
        raise ValueError('Balística del medidor: se requieren números.') from exc
    if not math.isfinite(elapsed) or elapsed < 0:
        raise ValueError('Tiempo transcurrido: debe ser >= 0.')
    if not math.isfinite(fall) or fall <= 0:
        raise ValueError('Caída del medidor: debe ser positiva.')
    return round(max(current, previous - fall * elapsed), 2)


def _decode_samples(source, source_start, duration, sample_rate, timeout,
                    channels=1):
    if isinstance(source_start, bool):
        raise ValueError('Inicio dentro del audio: valor booleano inválido.')
    try:
        start = float(source_start)
    except (TypeError, ValueError) as exc:
        raise ValueError('Inicio dentro del audio: se requiere un número.') from exc
    if not math.isfinite(start) or start < 0:
        raise ValueError('Inicio dentro del audio: debe ser >= 0.')
    length = None
    if duration is not None:
        if isinstance(duration, bool):
            raise ValueError('Duración del fragmento: valor booleano inválido.')
        try:
            length = float(duration)
        except (TypeError, ValueError) as exc:
            raise ValueError('Duración del fragmento: se requiere un número.') from exc
        if not math.isfinite(length) or length <= 0:
            raise ValueError('Duración del fragmento: debe ser un número positivo.')
    path = Path(str(source)).expanduser()
    if not path.is_file():
        raise FileNotFoundError(f'Audio no encontrado: {path}')
    cmd = [required('ffmpeg'), '-hide_banner', '-loglevel', 'error', '-nostdin',
           '-ss', f'{start:.3f}']
    if length is not None:
        cmd += ['-t', f'{length:.3f}']
    cmd += ['-i', str(path), '-vn', '-ac', str(int(channels)),
            '-ar', str(int(sample_rate)),
            '-f', 's16le', 'pipe:1']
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


def _decode_stereo_samples(source, source_start, duration, sample_rate,
                           timeout):
    """Stereo decode of the fragment, split into (left, right) arrays."""
    values = _decode_samples(source, source_start, duration, sample_rate,
                             timeout, channels=2)
    return values[0::2], values[1::2]


def audio_levels_stereo(source, *, source_start=0.0, duration=None,
                        windows=48, sample_rate=8000, timeout=35):
    """Measured per-channel peak/RMS levels of a real audio fragment."""
    _check_windows(windows)
    left, right = _decode_stereo_samples(source, source_start, duration,
                                         sample_rate, timeout)
    return samples_levels_stereo(left, right, windows)


def audio_levels(source, *, source_start=0.0, duration=None, windows=48,
                 sample_rate=8000, timeout=35):
    """Measured peak/RMS levels of a real audio fragment, per window."""
    _check_windows(windows)
    values = _decode_samples(source, source_start, duration, sample_rate, timeout)
    return samples_levels(values, windows)


def levels_for_layer(layer, *, windows=48):
    """Post-gain levels of one validated A3 layer dict.

    The fragment is the layer's own slice (path/source_start/duration);
    each window is scaled by the effective gain at its centre (fixed
    gain or gain envelope, times the fade factor, via layer_gain_at),
    and each window also carries per-channel levels scaled by the
    same gain times the pan gains at its centre (fixed pan or pan
    envelope, via layer_pan_at/pan_gains), so the meter shows what the
    render will actually emit — a gain above the headroom reports
    peak > 1 and clipped, it is not silently capped.
    """
    _check_windows(windows)
    if not isinstance(layer, dict):
        raise ValueError('Capa de audio inválida.')
    path = layer.get('path')
    if not isinstance(path, str) or not path:
        raise ValueError('Capa de audio sin ruta.')
    duration = layer.get('duration')
    raw = audio_levels(
        path,
        source_start=layer.get('source_start', 0),
        duration=duration,
        windows=windows,
    )
    if not raw:
        return []
    stereo = audio_levels_stereo(
        path,
        source_start=layer.get('source_start', 0),
        duration=duration,
        windows=windows,
    )
    length = float(duration) if duration else len(raw)
    result = []
    for index, entry in enumerate(raw):
        rel = (index + 0.5) / len(raw) * length
        effective = layer_gain_at(layer, rel)
        peak = entry['peak'] * effective
        rms = entry['rms'] * effective
        measured = {
            'peak': round(peak, 4), 'rms': round(rms, 4),
            'peak_db': to_dbfs(peak), 'rms_db': to_dbfs(rms),
            'clipped': bool(entry['clipped'] and effective >= 1.0) or peak >= 0.999,
        }
        if index < len(stereo):
            left_gain, right_gain = pan_gains(layer_pan_at(layer, rel))
            chan = stereo[index]
            left_peak = chan['left_peak'] * effective * left_gain
            left_rms = chan['left_rms'] * effective * left_gain
            right_peak = chan['right_peak'] * effective * right_gain
            right_rms = chan['right_rms'] * effective * right_gain
            measured.update({
                'left_peak': round(left_peak, 4),
                'left_rms': round(left_rms, 4),
                'left_peak_db': to_dbfs(left_peak),
                'left_rms_db': to_dbfs(left_rms),
                'right_peak': round(right_peak, 4),
                'right_rms': round(right_rms, 4),
                'right_peak_db': to_dbfs(right_peak),
                'right_rms_db': to_dbfs(right_rms),
            })
        result.append(measured)
    return result
