"""Real per-track audio level meters (peak / RMS in dBFS) via FFmpeg.

NEXT_TASK asked for «medidores de audio» and PROJECT_STATUS declared
«Sin mezcla de audio de nivel DAW todavía»: the A3 music tracks showed
a waveform but no measured level, so a track could clip in the mix
with no visual warning. This module measures the same fragment the
A3 render uses (source_start/duration), post-gain (fixed gain or
gain envelope), and reports peak/RMS per window plus a summary —
never an invented level: silence measures as silence and a missing
or empty fragment raises.
"""
from __future__ import annotations

import array
import math
import subprocess
from pathlib import Path

from .composition_layers import gain_at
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


def _decode_samples(source, source_start, duration, sample_rate, timeout):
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
    cmd += ['-i', str(path), '-vn', '-ac', '1', '-ar', str(int(sample_rate)),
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
    gain or gain envelope, via gain_at), so the meter shows what the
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
    length = float(duration) if duration else len(raw)
    result = []
    for index, entry in enumerate(raw):
        rel = (index + 0.5) / len(raw) * length
        effective = gain_at(layer.get('gain_envelope'), rel,
                            base_gain=layer.get('gain', .35))
        peak = entry['peak'] * effective
        rms = entry['rms'] * effective
        result.append({
            'peak': round(peak, 4), 'rms': round(rms, 4),
            'peak_db': to_dbfs(peak), 'rms_db': to_dbfs(rms),
            'clipped': bool(entry['clipped'] and effective >= 1.0) or peak >= 0.999,
        })
    return result
