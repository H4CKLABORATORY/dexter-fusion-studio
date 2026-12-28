"""Real V2 still-image and A3 music tracks for FFmpeg renders.

All values are validated and represented as typed numbers; file paths are passed as
subprocess arguments and never interpolated into FFmpeg filter expressions.
This module intentionally does not claim multi-source video or realtime composition.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

from .media import required, run


AUDIO_SUFFIXES = {'.wav', '.mp3', '.m4a', '.flac', '.ogg', '.aac'}
IMAGE_SUFFIXES = {'.png', '.jpg', '.jpeg', '.webp'}


def _real(value, label, minimum, maximum):
    if isinstance(value, bool):
        raise ValueError(label + ': valor booleano inválido.')
    try:
        number = float(value)
    except (ValueError, TypeError) as exc:
        raise ValueError(label + ': se requiere un número.') from exc
    if not math.isfinite(number) or not minimum <= number <= maximum:
        raise ValueError(f'{label}: fuera de rango {minimum}–{maximum}.')
    return round(number, 4)


def _file(path, suffixes, kind):
    if not isinstance(path, str) or not path or '\x00' in path:
        raise ValueError(f'{kind}: ruta inválida.')
    source = Path(path).expanduser().resolve()
    if source.suffix.lower() not in suffixes or not source.is_file():
        raise FileNotFoundError(f'{kind}: archivo compatible no encontrado: {source}')
    return str(source)



def _validate_gain_envelope(raw, length):
    """Canonicalize an A3 gain envelope: >=2 keyframes, first at t=0.

    Each keyframe is {'t': seconds from the layer start, 'gain': 0-2}.
    Times must be strictly increasing and inside the layer duration.
    Envelope gains are absolute: they replace the fixed gain over time
    (a fade is an envelope from 0 to the target gain).
    """
    if raw is None:
        return None
    if not isinstance(raw, list) or len(raw) < 2:
        raise ValueError('La envolvente de ganancia requiere al menos 2 keyframes.')
    if len(raw) > 32:
        raise ValueError('La envolvente de ganancia admite hasta 32 keyframes.')
    result = []
    previous = None
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError('Keyframe de ganancia invalido.')
        t = _real(item.get('t'), 'Tiempo de keyframe', 0, length)
        gain = _real(item.get('gain'), 'Ganancia de keyframe', 0, 2)
        if previous is not None and t <= previous:
            raise ValueError('Los keyframes de ganancia deben crecer en tiempo.')
        previous = t
        result.append({'t': t, 'gain': gain})
    if result[0]['t'] != 0:
        raise ValueError('El primer keyframe de ganancia debe estar en t=0.')
    return result


def _validate_gain_envelope_curve(raw):
    """Canonicalize the A3 gain-envelope curve; 'linear' is the default.

    The curve family is the fade-curve family (FADE_CURVES): an unknown
    name is rejected before any render instead of being silently
    treated as linear — the pre-curve code dropped a requested
    gain_envelope_curve from the layer without leaving a trace.
    """
    curve = 'linear' if raw is None else raw
    if curve not in FADE_CURVES:
        raise ValueError(f'Curva de envolvente de ganancia: curva no soportada: {curve!r}.')
    return curve


def gain_at(envelope, t, base_gain=.35, curve='linear'):
    """Gain at time t (seconds from layer start); base_gain without envelope.

    With an envelope, each segment's 0..1 progress is shaped by
    `curve` (the fade-curve family); 'linear' (the default) is exactly
    the pre-curve interpolation, and every curve preserves the
    keyframe values at the segment endpoints.
    """
    curve = _validate_gain_envelope_curve(curve)
    if not envelope:
        return base_gain
    if t <= envelope[0]['t']:
        return envelope[0]['gain']
    for first, second in zip(envelope, envelope[1:]):
        if t <= second['t']:
            span = second['t'] - first['t']
            frac = 0 if span <= 0 else (t - first['t']) / span
            shaped = _curve_shape(curve, frac)
            return round(first['gain'] + (second['gain'] - first['gain']) * shaped, 4)
    return envelope[-1]['gain']


def gain_envelope_expression(envelope, curve='linear'):
    """FFmpeg volume expression for an envelope (piecewise in t).

    Each segment's 0..1 progress is shaped by `curve`; 'linear' (the
    default) keeps the exact pre-curve expression strings.
    """
    curve = _validate_gain_envelope_curve(curve)
    expr = f"{envelope[-1]['gain']:.4f}"
    for first, second in reversed(list(zip(envelope, envelope[1:]))):
        span = second['t'] - first['t']
        if curve == 'linear':
            segment = (f"({first['gain']:.4f}+({second['gain']:.4f}-{first['gain']:.4f})"
                       f"*(t-{first['t']:.4f})/{span:.4f})")
        else:
            progress = f"(t-{first['t']:.4f})/{span:.4f}"
            shaped = _curve_expression(curve, progress)
            segment = (f"({first['gain']:.4f}+({second['gain']:.4f}-{first['gain']:.4f})"
                       f"*{shaped})")
        expr = f"if(lt(t,{second['t']:.4f}),{segment},{expr})"
    return expr

def _validate_fades(raw_in, raw_out, length):
    """Canonicalize A3 fade_in/fade_out seconds for one layer.

    Both default to 0 (no fade). Each must lie in 0..length and their
    sum must not exceed the layer duration: a fade longer than the
    layer, or fades that overlap past each other, are rejected before
    any render instead of being silently clamped.
    """
    fade_in = _real(0 if raw_in is None else raw_in, 'Fade de entrada', 0, length)
    fade_out = _real(0 if raw_out is None else raw_out, 'Fade de salida', 0, length)
    if fade_in + fade_out > length + 1e-9:
        raise ValueError('La suma de fades no puede superar la duración de la pista.')
    return fade_in, fade_out


FADE_CURVES = ('linear', 'exponential', 'logarithmic', 'smooth')


def _validate_fade_curves(raw_in, raw_out):
    """Canonicalize A3 fade curve names; 'linear' is the default.

    An unknown curve name is rejected before any render instead of
    being silently treated as linear: the pre-curve code dropped a
    requested curve from the layer without leaving a trace.
    """
    result = []
    for raw, label in ((raw_in, 'Curva de fade de entrada'),
                       (raw_out, 'Curva de fade de salida')):
        curve = 'linear' if raw is None else raw
        if curve not in FADE_CURVES:
            raise ValueError(f'{label}: curva no soportada: {curve!r}.')
        result.append(curve)
    return result[0], result[1]


def _validate_pan(raw):
    """Canonicalize A3 stereo pan: -1 (left) .. 0 (center) .. 1 (right).

    Center is the default and old projects receive it on load; an
    out-of-range pan is rejected before any render instead of being
    silently clamped.
    """
    return _real(0 if raw is None else raw, 'Panorámica', -1, 1)


def pan_gains(pan):
    """(left, right) channel gains for a balance-law pan -1..1.

    Balance law (not constant-power): center keeps both channels at
    exactly 1.0, so pan=0 is identical to the pre-pan render; a hard
    pan silences the opposite channel completely.
    """
    value = _real(pan, 'Panorámica', -1, 1)
    return (round(1 - max(0.0, value), 4), round(1 - max(0.0, -value), 4))


def pan_filter(item):
    """FFmpeg pan filter for a validated A3 layer; '' at center.

    A layer with a pan envelope returns '' here: the envelope is a
    per-frame chain built by pan_envelope_filters in compose_layers
    and replaces the static pan entirely.
    """
    if item.get('pan_envelope'):
        return ''
    pan = item.get('pan') or 0
    if pan == 0:
        return ''
    left, right = pan_gains(pan)
    return f'pan=stereo|c0={left:.4f}*c0|c1={right:.4f}*c1'


def _validate_pan_envelope(raw, length):
    """Canonicalize an A3 pan envelope: >=2 keyframes, first at t=0.

    Each keyframe is {'t': seconds from the layer start, 'pan': -1..1}.
    Times must be strictly increasing and inside the layer duration.
    Envelope pans are absolute over time: they replace the fixed pan
    (a left-to-right sweep is an envelope from -1 to 1).
    """
    if raw is None:
        return None
    if not isinstance(raw, list) or len(raw) < 2:
        raise ValueError('La envolvente de panorámica requiere al menos 2 keyframes.')
    if len(raw) > 32:
        raise ValueError('La envolvente de panorámica admite hasta 32 keyframes.')
    result = []
    previous = None
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError('Keyframe de panorámica inválido.')
        t = _real(item.get('t'), 'Tiempo de keyframe', 0, length)
        pan = _real(item.get('pan'), 'Panorámica de keyframe', -1, 1)
        if previous is not None and t <= previous:
            raise ValueError('Los keyframes de panorámica deben crecer en tiempo.')
        previous = t
        result.append({'t': t, 'pan': pan})
    if result[0]['t'] != 0:
        raise ValueError('El primer keyframe de panorámica debe estar en t=0.')
    return result


def _validate_pan_envelope_curve(raw):
    """Canonicalize the A3 pan-envelope curve; 'linear' is the default.

    The curve family is the fade-curve family (FADE_CURVES): an unknown
    name is rejected before any render instead of being silently
    treated as linear — the pre-curve code dropped a requested
    pan_envelope_curve from the layer without leaving a trace.
    """
    curve = 'linear' if raw is None else raw
    if curve not in FADE_CURVES:
        raise ValueError(f'Curva de envolvente de panorámica: curva no soportada: {curve!r}.')
    return curve


def pan_at(envelope, t, base_pan=0, curve='linear'):
    """Pan at time t (seconds from layer start); base_pan without envelope.

    With an envelope, each segment's 0..1 progress is shaped by
    `curve` (the fade-curve family); 'linear' (the default) is exactly
    the pre-curve interpolation, and every curve preserves the
    keyframe values at the segment endpoints.
    """
    curve = _validate_pan_envelope_curve(curve)
    if not envelope:
        return base_pan
    if t <= envelope[0]['t']:
        return envelope[0]['pan']
    for first, second in zip(envelope, envelope[1:]):
        if t <= second['t']:
            span = second['t'] - first['t']
            frac = 0 if span <= 0 else (t - first['t']) / span
            shaped = _curve_shape(curve, frac)
            return round(first['pan'] + (second['pan'] - first['pan']) * shaped, 4)
    return envelope[-1]['pan']


def layer_pan_at(layer, t):
    """Effective pan of a validated A3 layer at time t.

    The envelope wins over the static pan, exactly as in the render.
    """
    return pan_at(layer.get('pan_envelope'), t,
                  base_pan=layer.get('pan', 0),
                  curve=layer.get('pan_envelope_curve') or 'linear')


def pan_envelope_expression(envelope, curve='linear'):
    """FFmpeg expression for an envelope's pan (piecewise in t).

    Each segment's 0..1 progress is shaped by `curve`; 'linear' (the
    default) keeps the exact pre-curve expression strings.
    """
    curve = _validate_pan_envelope_curve(curve)
    expr = f"{envelope[-1]['pan']:.4f}"
    for first, second in reversed(list(zip(envelope, envelope[1:]))):
        span = second['t'] - first['t']
        if curve == 'linear':
            segment = (f"({first['pan']:.4f}+({second['pan']:.4f}-{first['pan']:.4f})"
                       f"*(t-{first['t']:.4f})/{span:.4f})")
        else:
            progress = f"(t-{first['t']:.4f})/{span:.4f}"
            shaped = _curve_expression(curve, progress)
            segment = (f"({first['pan']:.4f}+({second['pan']:.4f}-{first['pan']:.4f})"
                       f"*{shaped})")
        expr = f"if(lt(t,{second['t']:.4f}),{segment},{expr})"
    return expr


def pan_envelope_expressions(envelope, curve='linear'):
    """(left, right) FFmpeg gain expressions for a pan envelope.

    Applies the same balance law as pan_gains to the time-varying pan:
    left = 1-max(0,pan(t)), right = 1-max(0,-pan(t)); at pan(t)=0 both
    expressions are exactly 1.
    """
    pan_expr = pan_envelope_expression(envelope, curve=curve)
    return (f'(1-max(0,{pan_expr}))', f'(1-max(0,-({pan_expr})))')


def pan_envelope_filters(item, index, source_label, delay_ms):
    """Filter fragments that render one A3 layer's pan envelope.

    The static `pan` filter cannot vary over time, so the stereo pair
    is split, each channel gets its own balance-law gain as a
    per-frame volume expression, and the pair is joined back before
    the layer delay. Fragments end at [atrack<index>].
    """
    left_expr, right_expr = pan_envelope_expressions(
        item['pan_envelope'],
        curve=item.get('pan_envelope_curve') or 'linear')
    return [
        f'{source_label}channelsplit=channel_layout=stereo'
        f'[apl{index}][apr{index}]',
        f"[apl{index}]volume='{left_expr}':eval=frame[aplv{index}]",
        f"[apr{index}]volume='{right_expr}':eval=frame[aprv{index}]",
        f'[aplv{index}][aprv{index}]join=inputs=2:channel_layout=stereo,'
        f'adelay={delay_ms}:all=1[atrack{index}]',
    ]


def _curve_shape(curve, progress):
    """Shape a 0..1 ramp progress through a named fade curve."""
    p = max(0.0, min(1.0, progress))
    if curve == 'exponential':
        return p * p
    if curve == 'logarithmic':
        return math.sqrt(p)
    if curve == 'smooth':
        return p * p * (3 - 2 * p)
    return p


def _curve_expression(curve, base):
    """FFmpeg expression that shapes the 0..1 ramp expression `base`."""
    if curve == 'exponential':
        return f'pow({base},2)'
    if curve == 'logarithmic':
        return f'sqrt({base})'
    if curve == 'smooth':
        return f'({base})*({base})*(3-2*({base}))'
    return base


def fade_factor_at(fade_in, fade_out, duration, t,
                   fade_in_curve='linear', fade_out_curve='linear'):
    """Fade multiplier 0..1 at time t (seconds from the layer start).

    Ramps: 0 -> 1 over fade_in at the head, 1 -> 0 over fade_out at
    the tail; with both, the smaller factor wins. Each ramp's 0..1
    progress is shaped by its own curve; 'linear' (the default) is
    exactly the pre-curve behaviour.
    """
    factor = 1.0
    if fade_in and fade_in > 0:
        factor = min(factor, _curve_shape(fade_in_curve, t / fade_in))
    if fade_out and fade_out > 0:
        factor = min(factor, _curve_shape(fade_out_curve,
                                          (duration - t) / fade_out))
    return round(factor, 4)


def layer_gain_at(layer, t):
    """Effective gain of a validated A3 layer at time t.

    Fixed gain or gain envelope (via gain_at) multiplied by the fade
    factor, so waveform, meters and render all agree on the level.
    """
    base = gain_at(layer.get('gain_envelope'), t,
                   base_gain=layer.get('gain', .35),
                   curve=layer.get('gain_envelope_curve') or 'linear')
    duration = layer.get('duration')
    if not duration:
        return base
    return round(base * fade_factor_at(layer.get('fade_in') or 0,
                                       layer.get('fade_out') or 0,
                                       duration, t,
                                       layer.get('fade_in_curve') or 'linear',
                                       layer.get('fade_out_curve') or 'linear'), 4)


def layer_gain_range(layer):
    """(min, max) effective gain of a validated A3 layer over its span.

    The gain envelope replaces the fixed gain in the render, so a
    single 'volume' number misstates an enveloped layer (a layer with
    fixed gain .35 and an envelope 0 -> 1 sounds 0..100 %, not 35 %).
    Envelope segments and fade ramps are monotonic between their
    endpoints (every curve shape is monotonic on 0..1), so the
    extrema of layer_gain_at over the layer occur at t=0, t=duration,
    the envelope keyframe times and the fade boundaries; evaluating
    exactly those points gives the true range the render will emit.
    (The fade boundaries matter: with both fades the gain is 0 at
    both ends and peaks between them.) Without a usable duration,
    the gain at t=0 is both bounds.
    """
    try:
        length = float(layer.get('duration'))
    except (TypeError, ValueError):
        length = 0.0
    if not math.isfinite(length) or length <= 0:
        value = layer_gain_at(layer, 0)
        return (value, value)
    times = {0.0, length}
    for keyframe in layer.get('gain_envelope') or []:
        try:
            t = float(keyframe.get('t'))
        except (AttributeError, TypeError, ValueError):
            continue
        if math.isfinite(t) and 0.0 <= t <= length:
            times.add(t)
    for fade in (layer.get('fade_in') or 0, layer.get('fade_out') or 0):
        try:
            fade = float(fade)
        except (TypeError, ValueError):
            continue
        if math.isfinite(fade) and 0.0 < fade < length:
            times.add(fade)
            times.add(length - fade)
    values = [layer_gain_at(layer, t) for t in sorted(times)]
    return (min(values), max(values))


def layer_pan_range(layer):
    """(min, max) effective pan of a validated A3 layer over its span.

    The pan envelope replaces the fixed pan in the render, so a
    single 'pan' number misstates an enveloped layer (a layer with
    fixed pan 0 and an envelope -1 -> 1 sweeps full left to full
    right, not centre). Envelope segments are monotonic between
    their endpoints (every curve shape is monotonic on 0..1), so
    the extrema of layer_pan_at over the layer occur at t=0,
    t=duration and the envelope keyframe times; evaluating exactly
    those points gives the true range the render will emit.
    Without an envelope the fixed pan is both bounds, and without
    a usable duration, the pan at t=0 is both bounds.
    """
    try:
        length = float(layer.get('duration'))
    except (TypeError, ValueError):
        length = 0.0
    if not math.isfinite(length) or length <= 0:
        value = layer_pan_at(layer, 0)
        return (value, value)
    times = {0.0, length}
    for keyframe in layer.get('pan_envelope') or []:
        try:
            t = float(keyframe.get('t'))
        except (AttributeError, TypeError, ValueError):
            continue
        if math.isfinite(t) and 0.0 <= t <= length:
            times.add(t)
    values = [layer_pan_at(layer, t) for t in sorted(times)]
    return (min(values), max(values))


def fade_expression(fade_in, fade_out, duration,
                    fade_in_curve='linear', fade_out_curve='linear'):
    """FFmpeg expression for the fade multiplier (curve-shaped ramps).

    Linear curves keep the exact pre-curve expression strings.
    """
    parts = []
    if fade_in and fade_in > 0:
        parts.append(_curve_expression(
            fade_in_curve, f'min(1,t/{fade_in:.4f})'))
    if fade_out and fade_out > 0:
        parts.append(_curve_expression(
            fade_out_curve,
            f'min(1,max(0,({duration:.4f}-t)/{fade_out:.4f}))'))
    if not parts:
        return '1'
    if len(parts) == 1:
        return parts[0]
    return f'min({parts[0]},{parts[1]})'


def _validate_opacity_envelope(raw, length):
    """Canonicalize a V2 opacity envelope: >=2 keyframes, first at t=0.

    Each keyframe is {'t': seconds from the layer start,
    'opacity': 0-1}. Times must be strictly increasing and inside the
    layer duration (end-start). Envelope opacities are absolute: they
    replace the fixed opacity over time (a fade is an envelope from 0
    to the target opacity), exactly as the A3 gain envelope replaces
    the fixed gain.
    """
    if raw is None:
        return None
    if not isinstance(raw, list) or len(raw) < 2:
        raise ValueError('La envolvente de opacidad requiere al menos 2 keyframes.')
    if len(raw) > 32:
        raise ValueError('La envolvente de opacidad admite hasta 32 keyframes.')
    result = []
    previous = None
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError('Keyframe de opacidad invalido.')
        t = _real(item.get('t'), 'Tiempo de keyframe', 0, length)
        opacity = _real(item.get('opacity'), 'Opacidad de keyframe', 0, 1)
        if previous is not None and t <= previous:
            raise ValueError('Los keyframes de opacidad deben crecer en tiempo.')
        previous = t
        result.append({'t': t, 'opacity': opacity})
    if result[0]['t'] != 0:
        raise ValueError('El primer keyframe de opacidad debe estar en t=0.')
    return result


def _validate_opacity_envelope_curve(raw):
    """Canonicalize the V2 opacity-envelope curve; 'linear' is the default.

    The curve family is the fade-curve family (FADE_CURVES): an unknown
    name is rejected before any render instead of being silently
    treated as linear — the pre-curve code dropped a requested
    opacity_envelope_curve from the layer without leaving a trace.
    """
    curve = 'linear' if raw is None else raw
    if curve not in FADE_CURVES:
        raise ValueError(f'Curva de envolvente de opacidad: curva no soportada: {curve!r}.')
    return curve


def opacity_at(envelope, t, base_opacity=1, curve='linear'):
    """Opacity at time t (seconds from layer start); base without envelope.

    With an envelope, each segment's 0..1 progress is shaped by
    `curve` (the fade-curve family); 'linear' (the default) is exactly
    the pre-curve interpolation, and every curve preserves the
    keyframe values at the segment endpoints. Before the first
    keyframe and after the last one the nearest keyframe value holds.
    """
    curve = _validate_opacity_envelope_curve(curve)
    if not envelope:
        return base_opacity
    if t <= envelope[0]['t']:
        return envelope[0]['opacity']
    for first, second in zip(envelope, envelope[1:]):
        if t <= second['t']:
            span = second['t'] - first['t']
            frac = 0 if span <= 0 else (t - first['t']) / span
            shaped = _curve_shape(curve, frac)
            return round(first['opacity'] +
                         (second['opacity'] - first['opacity']) * shaped, 4)
    return envelope[-1]['opacity']


def opacity_envelope_expression(envelope, start=0, curve='linear'):
    """FFmpeg expression for an opacity envelope (piecewise in T).

    The geq filter sees T (absolute composition time), so keyframe
    times are evaluated against the layer-local time (T-start). Each
    segment's 0..1 progress is shaped by `curve`; 'linear' (the
    default) keeps the exact pre-curve expression strings.
    """
    curve = _validate_opacity_envelope_curve(curve)
    local = 'T' if not start else f'(T-{start:.4f})'
    expr = f"{envelope[-1]['opacity']:.4f}"
    for first, second in reversed(list(zip(envelope, envelope[1:]))):
        span = second['t'] - first['t']
        if curve == 'linear':
            segment = (f"({first['opacity']:.4f}+({second['opacity']:.4f}-{first['opacity']:.4f})"
                       f"*({local}-{first['t']:.4f})/{span:.4f})")
        else:
            progress = f"(({local}-{first['t']:.4f})/{span:.4f})"
            shaped = _curve_expression(curve, progress)
            segment = (f"({first['opacity']:.4f}+({second['opacity']:.4f}-{first['opacity']:.4f})"
                       f"*{shaped})")
        expr = f"if(lt({local},{second['t']:.4f}),{segment},{expr})"
    return expr


def layer_opacity_at(layer, t):
    """Effective opacity of a validated V2 image layer at time t.

    `t` is absolute composition time: 0 outside [start, end]; inside,
    the fixed opacity multiplied by the fade factor over the layer's
    own window (fade_factor_at with layer-local time), so preview,
    meters and render can all agree on the visible opacity. The fade
    curves are the same FADE_CURVES family as the A3 audio fades.
    """
    start = layer.get('start') or 0
    end = layer.get('end')
    if end is None or t < start or t > end:
        return 0.0
    base = opacity_at(layer.get('opacity_envelope'), t - start,
                      base_opacity=layer.get('opacity', 1),
                      curve=layer.get('opacity_envelope_curve') or 'linear')
    return round(base * fade_factor_at(
        layer.get('fade_in') or 0, layer.get('fade_out') or 0,
        end - start, t - start,
        layer.get('fade_in_curve') or 'linear',
        layer.get('fade_out_curve') or 'linear'), 4)


def layer_opacity_range(layer):
    """(min, max) effective opacity of a validated V2 image layer.

    The opacity envelope replaces the fixed opacity in the render
    and the fades multiply it at the layer's edges, so a single
    'opacity' number misstates a layer whose visible opacity sweeps
    (an envelope 0 -> 1 over a fixed opacity 1 is invisible at the
    head and full at the tail, not '100 %'). Envelope segments and
    fade ramps are monotonic between their endpoints (every curve
    shape is monotonic on 0..1), so the extrema of
    layer_opacity_at over the layer occur at its start, its end,
    the envelope keyframe times (layer-local, shifted by the layer
    start) and the fade boundaries; evaluating exactly those points
    gives the true range the render will emit. Without a usable
    span, the opacity at the layer start is both bounds.
    """
    try:
        start = float(layer.get('start') or 0)
        end = float(layer.get('end'))
    except (TypeError, ValueError):
        start, end = 0.0, 0.0
    if not math.isfinite(start) or not math.isfinite(end) or end <= start:
        value = layer_opacity_at(layer, start)
        return (value, value)
    times = {start, end}
    for keyframe in layer.get('opacity_envelope') or []:
        try:
            t = float(keyframe.get('t'))
        except (AttributeError, TypeError, ValueError):
            continue
        if math.isfinite(t) and 0.0 <= t <= end - start:
            times.add(start + t)
    for fade in (layer.get('fade_in') or 0, layer.get('fade_out') or 0):
        try:
            fade = float(fade)
        except (TypeError, ValueError):
            continue
        if math.isfinite(fade) and 0.0 < fade < end - start:
            times.add(start + fade)
            times.add(end - fade)
    values = [layer_opacity_at(layer, t) for t in sorted(times)]
    return (min(values), max(values))


def _validate_position_envelope(raw, length):
    """Canonicalize a V2 position envelope: >=2 keyframes, first at t=0.

    Each keyframe is {'t': seconds from the layer start, 'x': 0-1,
    'y': 0-1}. Times must be strictly increasing and inside the layer
    duration (end-start). Envelope positions are absolute: they
    replace the fixed x/y over time, exactly as the opacity envelope
    replaces the fixed opacity.
    """
    if raw is None:
        return None
    if not isinstance(raw, list) or len(raw) < 2:
        raise ValueError('La envolvente de posición requiere al menos 2 keyframes.')
    if len(raw) > 32:
        raise ValueError('La envolvente de posición admite hasta 32 keyframes.')
    result = []
    previous = None
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError('Keyframe de posición invalido.')
        t = _real(item.get('t'), 'Tiempo de keyframe', 0, length)
        x = _real(item.get('x'), 'Posición X de keyframe', 0, 1)
        y = _real(item.get('y'), 'Posición Y de keyframe', 0, 1)
        if previous is not None and t <= previous:
            raise ValueError('Los keyframes de posición deben crecer en tiempo.')
        previous = t
        result.append({'t': t, 'x': x, 'y': y})
    if result[0]['t'] != 0:
        raise ValueError('El primer keyframe de posición debe estar en t=0.')
    return result


def _validate_position_envelope_curve(raw):
    """Canonicalize the V2 position-envelope curve; 'linear' is the default.

    The curve family is the fade-curve family (FADE_CURVES): an unknown
    name is rejected before any render instead of being silently
    treated as linear.
    """
    curve = 'linear' if raw is None else raw
    if curve not in FADE_CURVES:
        raise ValueError(f'Curva de envolvente de posición: curva no soportada: {curve!r}.')
    return curve


def position_at(envelope, t, base_x=.5, base_y=.8, curve='linear'):
    """Position (x, y) at time t (seconds from layer start).

    Without an envelope the fixed base position holds. With one, each
    segment's 0..1 progress is shaped by `curve` (the fade-curve
    family) on both axes; 'linear' (the default) is exactly the plain
    interpolation, and every curve preserves the keyframe values at
    the segment endpoints. Before the first keyframe and after the
    last one the nearest keyframe value holds.
    """
    curve = _validate_position_envelope_curve(curve)
    if not envelope:
        return (base_x, base_y)
    if t <= envelope[0]['t']:
        return (envelope[0]['x'], envelope[0]['y'])
    for first, second in zip(envelope, envelope[1:]):
        if t <= second['t']:
            span = second['t'] - first['t']
            frac = 0 if span <= 0 else (t - first['t']) / span
            shaped = _curve_shape(curve, frac)
            return (round(first['x'] +
                          (second['x'] - first['x']) * shaped, 4),
                    round(first['y'] +
                          (second['y'] - first['y']) * shaped, 4))
    return (envelope[-1]['x'], envelope[-1]['y'])


def _position_axis_expression(envelope, axis, start, curve):
    local = 't' if not start else f'(t-{start:.4f})'
    expr = f"{envelope[-1][axis]:.4f}"
    for first, second in reversed(list(zip(envelope, envelope[1:]))):
        span = second['t'] - first['t']
        if curve == 'linear':
            segment = (f"({first[axis]:.4f}+({second[axis]:.4f}-{first[axis]:.4f})"
                       f"*({local}-{first['t']:.4f})/{span:.4f})")
        else:
            progress = f"(({local}-{first['t']:.4f})/{span:.4f})"
            shaped = _curve_expression(curve, progress)
            segment = (f"({first[axis]:.4f}+({second[axis]:.4f}-{first[axis]:.4f})"
                       f"*{shaped})")
        expr = f"if(lt({local},{second['t']:.4f}),{segment},{expr})"
    return expr


def position_envelope_expressions(envelope, start=0, curve='linear'):
    """FFmpeg overlay x/y expressions for a position envelope.

    The overlay filter evaluates x/y per frame with t (absolute
    composition time), so keyframe times are evaluated against the
    layer-local time (t-start). Each segment's 0..1 progress is
    shaped by `curve`; 'linear' (the default) keeps plain piecewise
    interpolation on both axes.
    """
    curve = _validate_position_envelope_curve(curve)
    return (_position_axis_expression(envelope, 'x', start, curve),
            _position_axis_expression(envelope, 'y', start, curve))


def layer_position_at(layer, t):
    """Effective position (x, y) of a validated V2 image layer at time t.

    `t` is absolute composition time. Inside [start, end] the position
    envelope (with its curve) evaluated at layer-local time replaces
    the fixed x/y; outside the window, or without an envelope, the
    fixed position holds, so preview and render agree.
    """
    start = layer.get('start') or 0
    end = layer.get('end')
    base = (layer.get('x', .5), layer.get('y', .8))
    envelope = layer.get('position_envelope')
    if not envelope or end is None or t < start or t > end:
        return base
    return position_at(envelope, t - start, base_x=base[0],
                       base_y=base[1],
                       curve=layer.get('position_envelope_curve')
                       or 'linear')


def layer_position_range(layer):
    """((xmin, xmax), (ymin, ymax)) effective position of a V2 layer.

    The position envelope replaces the fixed x/y in the render, so a
    single 'position' point misstates a layer that sweeps (an envelope
    (0.2, 0.3) -> (0.8, 0.9) passes through the middle, it is not at
    its fixed position). Envelope segments are monotonic on each axis
    between their endpoints (every curve shape in the fade-curve
    family is monotonic on 0..1), so the extrema of layer_position_at
    over the layer occur at its start, its end and the envelope
    keyframe times (layer-local, shifted by the layer start);
    evaluating exactly those points gives the true range the render
    will emit. Without a usable span, the position at the layer start
    is both bounds on each axis (layer_position_at's own contract:
    outside its window the fixed position holds).
    """
    try:
        start = float(layer.get('start') or 0)
        end = float(layer.get('end'))
    except (TypeError, ValueError):
        start, end = 0.0, 0.0
    if not math.isfinite(start) or not math.isfinite(end) or end <= start:
        value = layer_position_at(layer, start)
        return ((value[0], value[0]), (value[1], value[1]))
    times = {start, end}
    for keyframe in layer.get('position_envelope') or []:
        try:
            t = float(keyframe.get('t'))
        except (AttributeError, TypeError, ValueError):
            continue
        if math.isfinite(t) and 0.0 <= t <= end - start:
            times.add(start + t)
    values = [layer_position_at(layer, t) for t in sorted(times)]
    xs = [v[0] for v in values]
    ys = [v[1] for v in values]
    return ((min(xs), max(xs)), (min(ys), max(ys)))


def _validate_rotation(raw):
    """Canonicalize a V2 fixed rotation in degrees (-180..180).

    Positive angles rotate clockwise (the FFmpeg rotate filter
    convention). None means the default: 0, which leaves the layer
    chain byte-identical to the pre-rotation code.
    """
    if raw is None:
        return 0.0
    return _real(raw, 'Rotación', -180, 180)


FLIP_MODES = ('none', 'horizontal', 'vertical', 'both')


def _validate_flip(raw):
    """Canonicalize a V2 flip mode; 'none' is the default.

    An unknown mode is rejected before any render instead of being
    silently treated as no flip: a requested mirror that quietly
    renders unmirrored is exactly the failure this validator exists
    to prevent. None means the default ('none'), which leaves the
    layer chain byte-identical to the pre-flip code.
    """
    mode = 'none' if raw is None else raw
    if mode not in FLIP_MODES:
        raise ValueError(f'Volteo: modo no soportado: {mode!r}.')
    return mode


def flip_filter(mode):
    """FFmpeg filter fragment for a validated flip mode; '' if none."""
    if mode == 'horizontal':
        return 'hflip'
    if mode == 'vertical':
        return 'vflip'
    if mode == 'both':
        return 'hflip,vflip'
    return ''


def _validate_flip_envelope(raw, length):
    """Canonicalize a V2 flip envelope: >=2 keyframes, first at t=0.

    Each keyframe is {'t': seconds from the layer start, 'flip': a
    FLIP_MODES mode}. Times must be strictly increasing and inside
    the layer duration (end-start). A flip is discrete, so there is
    no interpolation: each keyframe's mode HOLDS until the next
    keyframe (step semantics). Envelope flips are absolute: they
    replace the fixed flip over time, exactly as the opacity
    envelope replaces the fixed opacity.
    """
    if raw is None:
        return None
    if not isinstance(raw, list) or len(raw) < 2:
        raise ValueError('La envolvente de volteo requiere al menos 2 keyframes.')
    if len(raw) > 32:
        raise ValueError('La envolvente de volteo admite hasta 32 keyframes.')
    result = []
    previous = None
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError('Keyframe de volteo invalido.')
        t = _real(item.get('t'), 'Tiempo de keyframe', 0, length)
        mode = _validate_flip(item.get('flip'))
        if previous is not None and t <= previous:
            raise ValueError('Los keyframes de volteo deben crecer en tiempo.')
        previous = t
        result.append({'t': t, 'flip': mode})
    if result[0]['t'] != 0:
        raise ValueError('El primer keyframe de volteo debe estar en t=0.')
    return result


def flip_at(envelope, t, base_flip='none'):
    """Flip mode at time t (seconds from layer start); base without envelope.

    Step semantics: the last keyframe at or before t holds; before
    the first keyframe the first mode holds.
    """
    if not envelope:
        return _validate_flip(base_flip)
    mode = envelope[0]['flip']
    for keyframe in envelope:
        if t >= keyframe['t']:
            mode = keyframe['flip']
        else:
            break
    return mode


def flip_envelope_expressions(envelope, start=0):
    """FFmpeg (horizontal, vertical) 0/1 expressions for a flip envelope.

    The geq filter sees T (absolute composition time), so keyframe
    times are evaluated against the layer-local time (T-start), as
    in opacity_envelope_expression. Each axis expression is a nested
    if-chain over the segments: inside a segment the FIRST
    keyframe's axis flag holds (step semantics).
    """
    local = 'T' if not start else f'(T-{start:.4f})'

    def axis(modes):
        expr = '1' if envelope[-1]['flip'] in modes else '0'
        for first, second in reversed(list(zip(envelope, envelope[1:]))):
            flag = '1' if first['flip'] in modes else '0'
            expr = f"if(lt({local},{second['t']:.4f}),{flag},{expr})"
        return expr

    return (axis(('horizontal', 'both')), axis(('vertical', 'both')))


def layer_flip_at(layer, t):
    """Effective flip of a validated V2 image layer at time t.

    `t` is absolute composition time: the layer's flip inside
    [start, end] and 'none' outside the window (the layer is not
    visible there), so preview and render agree, exactly as
    layer_rotation_at does for the fixed rotation. With a
    flip_envelope the envelope's step mode at the layer-local time
    replaces the fixed flip inside the window.
    """
    start = layer.get('start') or 0
    end = layer.get('end')
    if end is None or t < start or t > end:
        return 'none'
    envelope = layer.get('flip_envelope')
    if envelope:
        return flip_at(envelope, t - start)
    return _validate_flip(layer.get('flip'))


_FLIP_SHORT = {'none': '', 'horizontal': 'H', 'vertical': 'V', 'both': 'HV'}
_FLIP_LONG = {'none': 'ninguno', 'horizontal': 'horizontal',
               'vertical': 'vertical', 'both': 'ambos'}

_FADE_CURVE_SHORT = {'linear': 'lin', 'exponential': 'exp',
                     'logarithmic': 'log', 'smooth': 'smooth'}
_FADE_CURVE_LONG = {'linear': 'lineal', 'exponential': 'exponencial',
                    'logarithmic': 'logarítmica', 'smooth': 'suave'}


def layer_fade_curves(layer):
    """Non-linear curves of the ACTIVE fades of a validated layer.

    Returns a list of (side, curve) in fade-in then fade-out order,
    keeping only fades that actually run (duration > 0) with a curve
    other than 'linear'. A fade's curve shapes its ramp (at the
    midpoint of a 2 s fade-in on a 0.8-gain layer the effective gain
    is 0.40 linear, 0.20 exponential, 0.57 logarithmic), so two
    layers with the same fade range can sound very different; the
    range alone does not state the curve. Linear curves and inactive
    fades contribute nothing, so a layer without non-linear active
    fades returns an empty list. The same keys drive the V2 image
    fades, where they shape the effective opacity via
    layer_opacity_at (a 2 s fade-in at 0.5 s: opacity 0.25 linear,
    0.0625 exponential, 0.50 logarithmic, 0.1562 smooth).
    """
    found = []
    for side, fade_key, curve_key in (
            ('in', 'fade_in', 'fade_in_curve'),
            ('out', 'fade_out', 'fade_out_curve')):
        try:
            fade = float(layer.get(fade_key) or 0)
        except (TypeError, ValueError):
            continue
        curve = layer.get(curve_key) or 'linear'
        if fade > 0 and curve in _FADE_CURVE_SHORT and curve != 'linear':
            found.append((side, curve))
    return found


def layer_envelope_curves(layer):
    """Non-linear curves of the PRESENT A3 envelopes of a validated layer.

    Returns a list of (kind, curve) in gain then pan order, keeping
    only envelopes that actually exist (a non-empty keyframe list)
    with a curve other than 'linear'. An envelope's curve shapes
    every segment (at t=1 of a 0 -> 1 gain envelope over 4 s the
    effective gain is 0.25 linear, 0.0625 exponential, 0.50
    logarithmic), so two layers with the same envelope range can
    sound very different; the range alone does not state the curve.
    Linear curves and absent envelopes contribute nothing, so a
    layer without non-linear present envelopes returns an empty
    list.
    """
    found = []
    for kind, envelope_key, curve_key in (
            ('gain', 'gain_envelope', 'gain_envelope_curve'),
            ('pan', 'pan_envelope', 'pan_envelope_curve')):
        if not layer.get(envelope_key):
            continue
        curve = layer.get(curve_key) or 'linear'
        if curve in _FADE_CURVE_SHORT and curve != 'linear':
            found.append((kind, curve))
    return found


def layer_v2_envelope_curves(layer):
    """Non-linear curves of the PRESENT V2 envelopes of a validated layer.

    Returns a list of (kind, curve) in opacity, position, rotation
    then size order, keeping only envelopes that actually exist (a
    non-empty keyframe list) with a curve other than 'linear'. An
    envelope's curve shapes every segment (at t=1 of a 0 -> 90
    degree rotation envelope over 4 s the effective rotation is
    22.5 linear, 5.625 exponential, 45.0 logarithmic), so two
    layers with the same envelope ranges can look very different;
    the ranges alone do not state the curves. Linear curves and
    absent envelopes contribute nothing, so a layer without
    non-linear present V2 envelopes returns an empty list.
    """
    found = []
    for kind, envelope_key, curve_key in (
            ('opacity', 'opacity_envelope', 'opacity_envelope_curve'),
            ('position', 'position_envelope', 'position_envelope_curve'),
            ('rotation', 'rotation_envelope', 'rotation_envelope_curve'),
            ('size', 'size_envelope', 'size_envelope_curve')):
        if not layer.get(envelope_key):
            continue
        curve = layer.get(curve_key) or 'linear'
        if curve in _FADE_CURVE_SHORT and curve != 'linear':
            found.append((kind, curve))
    return found


def layer_flip_modes(layer):
    """Distinct effective flip modes of a validated V2 layer, in visit order.

    A flip is discrete (step semantics), so it has no numeric range:
    what the timeline can truthfully show is the ordered set of modes
    the layer actually passes through. The flip envelope replaces
    the fixed flip in the render, so with an envelope the modes are
    its keyframe modes in order (each one holds until the next
    keyframe, and the last holds to the layer end); without one the
    fixed mode is the only entry. Consecutive duplicates collapse
    and a mode already visited is not repeated. Without a usable
    span, the mode at the layer start is the only entry, exactly as
    layer_opacity_range falls back to the start value.
    """
    try:
        start = float(layer.get('start') or 0)
        end = float(layer.get('end'))
    except (TypeError, ValueError):
        start, end = 0.0, 0.0
    if not math.isfinite(start) or not math.isfinite(end) or end <= start:
        return (layer_flip_at(layer, start),)
    envelope = layer.get('flip_envelope')
    if envelope:
        modes = []
        for keyframe in envelope:
            mode = keyframe.get('flip') if isinstance(keyframe, dict) else None
            mode = _validate_flip(mode)
            if mode not in modes:
                modes.append(mode)
        return tuple(modes)
    return (_validate_flip(layer.get('flip')),)


def _validate_rotation_envelope(raw, length):
    """Canonicalize a V2 rotation envelope: >=2 keyframes, first at t=0.

    Each keyframe is {'t': seconds from the layer start, 'rotation':
    degrees -180..180, positive = clockwise}. Times must be strictly
    increasing and inside the layer duration (end-start). Envelope
    angles are absolute: they replace the fixed rotation over time,
    exactly as the opacity envelope replaces the fixed opacity.
    """
    if raw is None:
        return None
    if not isinstance(raw, list) or len(raw) < 2:
        raise ValueError('La envolvente de rotación requiere al menos 2 keyframes.')
    if len(raw) > 32:
        raise ValueError('La envolvente de rotación admite hasta 32 keyframes.')
    result = []
    previous = None
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError('Keyframe de rotación invalido.')
        t = _real(item.get('t'), 'Tiempo de keyframe', 0, length)
        rotation = _validate_rotation(item.get('rotation'))
        if previous is not None and t <= previous:
            raise ValueError('Los keyframes de rotación deben crecer en tiempo.')
        previous = t
        result.append({'t': t, 'rotation': rotation})
    if result[0]['t'] != 0:
        raise ValueError('El primer keyframe de rotación debe estar en t=0.')
    return result


def _validate_rotation_envelope_curve(raw):
    """Canonicalize the V2 rotation-envelope curve; 'linear' is default.

    The curve family is the fade-curve family (FADE_CURVES): an unknown
    name is rejected before any render instead of being silently
    treated as linear.
    """
    curve = 'linear' if raw is None else raw
    if curve not in FADE_CURVES:
        raise ValueError(f'Curva de envolvente de rotación: curva no soportada: {curve!r}.')
    return curve


def rotation_at(envelope, t, base_rotation=0, curve='linear'):
    """Rotation (degrees) at time t (seconds from layer start).

    Base rotation without an envelope. With one, each segment's 0..1
    progress is shaped by `curve` (the fade-curve family); 'linear'
    (the default) is plain interpolation, and every curve preserves
    the keyframe values at the segment endpoints. Before the first
    keyframe and after the last one the nearest value holds.
    """
    curve = _validate_rotation_envelope_curve(curve)
    if not envelope:
        return base_rotation
    if t <= envelope[0]['t']:
        return envelope[0]['rotation']
    for first, second in zip(envelope, envelope[1:]):
        if t <= second['t']:
            span = second['t'] - first['t']
            frac = 0 if span <= 0 else (t - first['t']) / span
            shaped = _curve_shape(curve, frac)
            return round(first['rotation'] +
                         (second['rotation'] - first['rotation']) * shaped, 4)
    return envelope[-1]['rotation']


def rotation_envelope_expression(envelope, start=0, curve='linear'):
    """FFmpeg expression for a rotation envelope, in RADIANS (piecewise in T).

    The geq filter sees T (absolute composition time), so keyframe
    times are evaluated against the layer-local time (T-start), as in
    opacity_envelope_expression. Keyframe angles are converted to
    radians here because the geq coordinate rotation works in radians.
    Each segment's 0..1 progress is shaped by `curve`; 'linear' (the
    default) keeps the plain interpolation form.
    """
    curve = _validate_rotation_envelope_curve(curve)
    local = 'T' if not start else f'(T-{start:.4f})'
    last = math.radians(envelope[-1]['rotation'])
    expr = f"{last:.4f}"
    for first, second in reversed(list(zip(envelope, envelope[1:]))):
        span = second['t'] - first['t']
        a0 = math.radians(first['rotation'])
        a1 = math.radians(second['rotation'])
        if curve == 'linear':
            segment = (f"({a0:.4f}+({a1:.4f}-{a0:.4f})"
                       f"*({local}-{first['t']:.4f})/{span:.4f})")
        else:
            progress = f"(({local}-{first['t']:.4f})/{span:.4f})"
            shaped = _curve_expression(curve, progress)
            segment = (f"({a0:.4f}+({a1:.4f}-{a0:.4f})"
                       f"*{shaped})")
        expr = f"if(lt({local},{second['t']:.4f}),{segment},{expr})"
    return expr


def layer_rotation_at(layer, t):
    """Effective rotation (degrees) of a validated V2 image layer.

    `t` is absolute composition time: the fixed rotation inside
    [start, end] and 0 outside the window (the layer is not visible
    there), so preview and render agree. With a rotation_envelope
    the envelope's angle at the layer-local time replaces the fixed
    rotation inside the window.
    """
    start = layer.get('start') or 0
    end = layer.get('end')
    if end is None or t < start or t > end:
        return 0.0
    envelope = layer.get('rotation_envelope')
    if envelope:
        return rotation_at(envelope, t - start,
                           curve=layer.get('rotation_envelope_curve')
                           or 'linear')
    return float(layer.get('rotation') or 0)


def layer_rotation_range(layer):
    """(min, max) effective rotation (degrees) of a validated V2 layer.

    The rotation envelope replaces the fixed rotation in the render,
    so a single 'rotation' number misstates a layer whose angle sweeps
    (an envelope -30 -> 90 over a fixed rotation 0 passes through 0,
    it is not '0 degrees'). Envelope segments are monotonic between
    their endpoints (every curve shape in the fade-curve family is
    monotonic on 0..1), so the extrema of layer_rotation_at over the
    layer occur at its start, its end and the envelope keyframe times
    (layer-local, shifted by the layer start); evaluating exactly
    those points gives the true range the render will emit. Without
    a usable span, the rotation at the layer start is both bounds.
    """
    try:
        start = float(layer.get('start') or 0)
        end = float(layer.get('end'))
    except (TypeError, ValueError):
        start, end = 0.0, 0.0
    if not math.isfinite(start) or not math.isfinite(end) or end <= start:
        value = layer_rotation_at(layer, start)
        return (value, value)
    times = {start, end}
    for keyframe in layer.get('rotation_envelope') or []:
        try:
            t = float(keyframe.get('t'))
        except (AttributeError, TypeError, ValueError):
            continue
        if math.isfinite(t) and 0.0 <= t <= end - start:
            times.add(start + t)
    values = [layer_rotation_at(layer, t) for t in sorted(times)]
    return (min(values), max(values))


def _validate_size_envelope(raw, length):
    """Canonicalize a V2 size envelope: >=2 keyframes, first at t=0.

    Each keyframe is {'t': seconds from the layer start, 'width':
    relative width .04..85, the same range as the fixed layer width}.
    Times must be strictly increasing and inside the layer duration
    (end-start). Envelope widths are absolute: they replace the fixed
    width over time, exactly as the opacity envelope replaces the
    fixed opacity.
    """
    if raw is None:
        return None
    if not isinstance(raw, list) or len(raw) < 2:
        raise ValueError('La envolvente de tamaño requiere al menos 2 keyframes.')
    if len(raw) > 32:
        raise ValueError('La envolvente de tamaño admite hasta 32 keyframes.')
    result = []
    previous = None
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError('Keyframe de tamaño invalido.')
        t = _real(item.get('t'), 'Tiempo de keyframe', 0, length)
        width = _real(item.get('width'), 'Ancho de keyframe', .04, .85)
        if previous is not None and t <= previous:
            raise ValueError('Los keyframes de tamaño deben crecer en tiempo.')
        previous = t
        result.append({'t': t, 'width': width})
    if result[0]['t'] != 0:
        raise ValueError('El primer keyframe de tamaño debe estar en t=0.')
    return result


def _validate_size_envelope_curve(raw):
    """Canonicalize the V2 size-envelope curve; 'linear' is default.

    The curve family is the fade-curve family (FADE_CURVES): an unknown
    name is rejected before any render instead of being silently
    treated as linear.
    """
    curve = 'linear' if raw is None else raw
    if curve not in FADE_CURVES:
        raise ValueError(f'Curva de envolvente de tamaño: curva no soportada: {curve!r}.')
    return curve


def size_at(envelope, t, base_width=.24, curve='linear'):
    """Relative width at time t (seconds from layer start).

    Base width without an envelope. With one, each segment's 0..1
    progress is shaped by `curve` (the fade-curve family); 'linear'
    (the default) is plain interpolation, and every curve preserves
    the keyframe values at the segment endpoints. Before the first
    keyframe and after the last one the nearest value holds.
    """
    curve = _validate_size_envelope_curve(curve)
    if not envelope:
        return base_width
    if t <= envelope[0]['t']:
        return envelope[0]['width']
    for first, second in zip(envelope, envelope[1:]):
        if t <= second['t']:
            span = second['t'] - first['t']
            frac = 0 if span <= 0 else (t - first['t']) / span
            shaped = _curve_shape(curve, frac)
            return round(first['width'] +
                         (second['width'] - first['width']) * shaped, 4)
    return envelope[-1]['width']


def size_envelope_expression(envelope, start=0, curve='linear'):
    """FFmpeg expression for a size envelope: the relative width, piecewise in T.

    The geq filter sees T (absolute composition time), so keyframe
    times are evaluated against the layer-local time (T-start), as in
    rotation_envelope_expression. Each segment's 0..1 progress is
    shaped by `curve`; 'linear' (the default) keeps the plain
    interpolation form.
    """
    curve = _validate_size_envelope_curve(curve)
    local = 'T' if not start else f'(T-{start:.4f})'
    expr = f"{envelope[-1]['width']:.4f}"
    for first, second in reversed(list(zip(envelope, envelope[1:]))):
        span = second['t'] - first['t']
        w0 = first['width']
        w1 = second['width']
        if curve == 'linear':
            segment = (f"({w0:.4f}+({w1:.4f}-{w0:.4f})"
                       f"*({local}-{first['t']:.4f})/{span:.4f})")
        else:
            progress = f"(({local}-{first['t']:.4f})/{span:.4f})"
            shaped = _curve_expression(curve, progress)
            segment = (f"({w0:.4f}+({w1:.4f}-{w0:.4f})"
                       f"*{shaped})")
        expr = f"if(lt({local},{second['t']:.4f}),{segment},{expr})"
    return expr


def layer_width_at(layer, t):
    """Effective relative width of a validated V2 image layer at time t.

    `t` is absolute composition time. Inside [start, end] the size
    envelope (with its curve) evaluated at layer-local time replaces
    the fixed width; outside the window, or without an envelope, the
    fixed width holds, so preview and render agree, exactly as
    layer_position_at does for the position.
    """
    start = layer.get('start') or 0
    end = layer.get('end')
    base = layer.get('width', .24)
    envelope = layer.get('size_envelope')
    if not envelope or end is None or t < start or t > end:
        return base
    return size_at(envelope, t - start, base_width=base,
                   curve=layer.get('size_envelope_curve') or 'linear')


def layer_width_range(layer):
    """(min, max) effective relative width of a validated V2 layer.

    The size envelope replaces the fixed width in the render, so a
    single 'width' number misstates a layer whose width sweeps (an
    envelope 0.20 -> 0.60 over a fixed width 0.24 passes through the
    middle, it is not at its fixed width). Envelope segments are
    monotonic between their endpoints (every curve shape in the
    fade-curve family is monotonic on 0..1), so the extrema of
    layer_width_at over the layer occur at its start, its end and
    the envelope keyframe times (layer-local, shifted by the layer
    start); evaluating exactly those points gives the true range
    the render will emit. Without a usable span, the width at the
    layer start is both bounds (layer_width_at's own contract:
    outside its window the fixed width holds).
    """
    try:
        start = float(layer.get('start') or 0)
        end = float(layer.get('end'))
    except (TypeError, ValueError):
        start, end = 0.0, 0.0
    if not math.isfinite(start) or not math.isfinite(end) or end <= start:
        value = layer_width_at(layer, start)
        return (value, value)
    times = {start, end}
    for keyframe in layer.get('size_envelope') or []:
        try:
            t = float(keyframe.get('t'))
        except (AttributeError, TypeError, ValueError):
            continue
        if math.isfinite(t) and 0.0 <= t <= end - start:
            times.add(start + t)
    values = [layer_width_at(layer, t) for t in sorted(times)]
    return (min(values), max(values))


def image_fade_expression(item):
    """FFmpeg expression for a V2 layer's fade multiplier over time.

    The variable is T (absolute composition time, as the geq filter
    sees the looped image stream): ramps run over
    [start, start+fade_in] and [end-fade_out, end], each shaped by its
    curve from the FADE_CURVES family. '1' when the layer has no fades.
    """
    fade_in = item.get('fade_in') or 0
    fade_out = item.get('fade_out') or 0
    parts = []
    if fade_in and fade_in > 0:
        start = item.get('start') or 0
        parts.append(_curve_expression(
            item.get('fade_in_curve') or 'linear',
            f'min(1,max(0,(T-{start:.4f})/{fade_in:.4f}))'))
    if fade_out and fade_out > 0:
        end = item.get('end') or 0
        parts.append(_curve_expression(
            item.get('fade_out_curve') or 'linear',
            f'min(1,max(0,({end:.4f}-T)/{fade_out:.4f}))'))
    if not parts:
        return '1'
    if len(parts) == 1:
        return parts[0]
    return f'min({parts[0]},{parts[1]})'


def image_size(path):
    """Get an image's pixel size (width, height) via ffprobe."""
    output = run([
        required('ffprobe'), '-v', 'error', '-select_streams', 'v:0',
        '-show_entries', 'stream=width,height', '-of', 'json', path,
    ]).stdout
    parsed = json.loads(output)
    streams = parsed.get('streams', [])
    if not streams:
        raise ValueError('La imagen importada no contiene imagen.')
    width = int(streams[0].get('width') or 0)
    height = int(streams[0].get('height') or 0)
    if width <= 0 or height <= 0:
        raise ValueError('El tamaño de la imagen es inválido.')
    return width, height


def audio_length(path):
    """Get audio duration and require a real audio stream; no video needed."""
    output = run([
        required('ffprobe'), '-v', 'error', '-show_entries',
        'stream=codec_type:format=duration', '-of', 'json', path,
    ]).stdout
    parsed = json.loads(output)
    if not any(s.get('codec_type') == 'audio' for s in parsed.get('streams', [])):
        raise ValueError('La pista importada no contiene audio.')
    duration = float(parsed.get('format', {}).get('duration') or 0)
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError('La duración del audio es inválida.')
    return duration


def validate_layers(layers, duration):
    """Canonicalize asset tracks; fail *before* touching output files."""
    duration = _real(duration, 'Duración del montaje', .1, 172800)
    if layers is None:
        layers = {}
    if not isinstance(layers, dict):
        raise ValueError('Las capas deben ser un objeto JSON.')
    images = layers.get('images', [])
    audio = layers.get('audio', [])
    if not isinstance(images, list) or len(images) > 6:
        raise ValueError('V2 admite hasta 6 imágenes.')
    if not isinstance(audio, list) or len(audio) > 4:
        raise ValueError('A3 admite hasta 4 pistas de música.')
    result = {'images': [], 'audio': []}
    for raw in images:
        if not isinstance(raw, dict):
            raise ValueError('Capa de imagen inválida.')
        start = _real(raw.get('start', 0), 'Inicio de overlay', 0, duration)
        end = _real(raw.get('end', duration), 'Fin de overlay', 0, duration)
        if end - start < .1:
            raise ValueError('El overlay debe durar al menos 0,1 segundos.')
        img_fade_in, img_fade_out = _validate_fades(
            raw.get('fade_in'), raw.get('fade_out'), end - start)
        img_fade_in_curve, img_fade_out_curve = _validate_fade_curves(
            raw.get('fade_in_curve'), raw.get('fade_out_curve'))
        img_entry = {
            'path': _file(raw.get('path'), IMAGE_SUFFIXES, 'Imagen'),
            'start': start, 'end': end,
            'width': _real(raw.get('width', .24), 'Ancho relativo', .04, .85),
            'x': _real(raw.get('x', .5), 'Posición X', 0, 1),
            'y': _real(raw.get('y', .8), 'Posición Y', 0, 1),
            'opacity': _real(raw.get('opacity', 1), 'Opacidad', 0, 1),
            'rotation': _validate_rotation(raw.get('rotation')),
            'flip': _validate_flip(raw.get('flip')),
            'fade_in': img_fade_in, 'fade_out': img_fade_out,
            'fade_in_curve': img_fade_in_curve,
            'fade_out_curve': img_fade_out_curve,
        }
        img_entry['rotation_envelope_curve'] = _validate_rotation_envelope_curve(
            raw.get('rotation_envelope_curve'))
        img_entry['size_envelope_curve'] = _validate_size_envelope_curve(
            raw.get('size_envelope_curve'))
        img_entry['opacity_envelope_curve'] = _validate_opacity_envelope_curve(
            raw.get('opacity_envelope_curve'))
        img_entry['position_envelope_curve'] = _validate_position_envelope_curve(
            raw.get('position_envelope_curve'))
        img_envelope = _validate_opacity_envelope(
            raw.get('opacity_envelope'), end - start)
        if img_envelope is not None:
            img_entry['opacity_envelope'] = img_envelope
        img_position_envelope = _validate_position_envelope(
            raw.get('position_envelope'), end - start)
        if img_position_envelope is not None:
            img_entry['position_envelope'] = img_position_envelope
        img_flip_envelope = _validate_flip_envelope(
            raw.get('flip_envelope'), end - start)
        if img_flip_envelope is not None:
            img_entry['flip_envelope'] = img_flip_envelope
        img_rotation_envelope = _validate_rotation_envelope(
            raw.get('rotation_envelope'), end - start)
        if img_rotation_envelope is not None:
            img_entry['rotation_envelope'] = img_rotation_envelope
        img_size_envelope = _validate_size_envelope(
            raw.get('size_envelope'), end - start)
        if img_size_envelope is not None:
            img_entry['size_envelope'] = img_size_envelope
        result['images'].append(img_entry)
    for raw in audio:
        if not isinstance(raw, dict):
            raise ValueError('Capa de sonido inválida.')
        path = _file(raw.get('path'), AUDIO_SUFFIXES, 'Música')
        start = _real(raw.get('start', 0), 'Inicio de música', 0, duration)
        source_start = _real(raw.get('source_start', 0), 'Inicio dentro del archivo', 0, 172800)
        length = _real(raw.get('duration', duration-start), 'Duración musical', .1, duration)
        if start + length > duration + .025:
            raise ValueError('La música no puede continuar fuera de la composición.')
        if source_start + length > audio_length(path) + .05:
            raise ValueError('El archivo de música es demasiado corto para el fragmento.')
        fade_in, fade_out = _validate_fades(
            raw.get('fade_in'), raw.get('fade_out'), length)
        fade_in_curve, fade_out_curve = _validate_fade_curves(
            raw.get('fade_in_curve'), raw.get('fade_out_curve'))
        gain_envelope_curve = _validate_gain_envelope_curve(
            raw.get('gain_envelope_curve'))
        pan_envelope_curve = _validate_pan_envelope_curve(
            raw.get('pan_envelope_curve'))
        pan = _validate_pan(raw.get('pan'))
        entry = {
            'path': path, 'start': start,
            'source_start': source_start, 'duration': length,
            'gain': _real(raw.get('gain', .35), 'Ganancia musical', 0, 2),
            'fade_in': fade_in, 'fade_out': fade_out,
            'fade_in_curve': fade_in_curve, 'fade_out_curve': fade_out_curve,
            'gain_envelope_curve': gain_envelope_curve,
            'pan_envelope_curve': pan_envelope_curve,
            'pan': pan,
        }
        envelope = _validate_gain_envelope(raw.get('gain_envelope'), length)
        if envelope is not None:
            entry['gain_envelope'] = envelope
        pan_envelope = _validate_pan_envelope(raw.get('pan_envelope'), length)
        if pan_envelope is not None:
            entry['pan_envelope'] = pan_envelope
        result['audio'].append(entry)
    return result



def _volume_filter(item):
    envelope = item.get('gain_envelope')
    fade_in = item.get('fade_in') or 0
    fade_out = item.get('fade_out') or 0
    has_fades = fade_in > 0 or fade_out > 0
    if envelope:
        expr = gain_envelope_expression(
            envelope, curve=item.get('gain_envelope_curve') or 'linear')
    else:
        expr = f"{item['gain']:.4f}"
    if has_fades:
        fade_expr = fade_expression(fade_in, fade_out, item['duration'],
                                    item.get('fade_in_curve') or 'linear',
                                    item.get('fade_out_curve') or 'linear')
        expr = f"({expr})*({fade_expr})"
    if envelope or has_fades:
        return f"volume='{expr}':eval=frame"
    return f"volume={item['gain']:.4f}"

def compose_layers(cmd, filters, current_video, current_audio, *, first_input, layers, width, height):
    """Append actual file inputs and FFmpeg filter nodes.

    Existing inputs are [joined video, optional watermark/memes, optional narration].
    Returns (video_output_label, audio_output_label, extra_input_count).
    """
    image_layers = layers['images']
    audio_layers = layers['audio']
    idx = first_input
    for item in image_layers:
        cmd.extend(['-loop', '1', '-i', item['path']])
    for item in audio_layers:
        cmd.extend(['-i', item['path']])
    for index, item in enumerate(image_layers):
        slot = idx + index
        size_envelope = item.get('size_envelope')
        # With a size envelope the layer is scaled ONCE to the widest
        # keyframe and the geq segment below samples it smaller per
        # frame (center-anchored): shrinking from the max keeps every
        # frame at or below the best available resolution.
        base_width = (max(kf['width'] for kf in size_envelope)
                      if size_envelope else item['width'])
        scale_width = max(2, 2 * round(width * base_width / 2))
        envelope = item.get('opacity_envelope')
        # The envelope is absolute: with one, the fixed opacity must
        # not pre-scale the alpha channel (aa=1 keeps the source alpha
        # and the geq segment below applies the envelope per frame).
        opacity = 1 if envelope else item['opacity']
        chain = (
            f'[{slot}:v]scale={scale_width}:-2:flags=lanczos,'
            f'format=rgba,colorchannelmixer=aa={opacity:.4f}'
        )
        if size_envelope:
            # Per-frame size via geq coordinate sampling: the `scale`
            # filter with eval=frame does not re-evaluate w/h between
            # frames on this FFmpeg 6.1.1 (measured in
            # fusion-v2-rotation), but geq CAN sample the source at
            # per-frame coordinates -- the route the flip and rotation
            # envelopes already use. The canvas is the max-size frame;
            # at factor f the source is sampled around the center and
            # everything outside the shrunk image is cut by an explicit
            # bounds guard (geq clamps out-of-range coordinates to the
            # edge, measured raw: without the guard a f=0.5 shrink
            # still paints the full canvas). Raw probe on this FFmpeg:
            # f=1 -> bbox 112x38, f=0.5 -> 56x18 with the center exact,
            # switching exactly at the keyframe time.
            width_expr = size_envelope_expression(
                size_envelope, start=item.get('start') or 0,
                curve=item.get('size_envelope_curve') or 'linear')
            factor = f"({width_expr}/{base_width:.4f})"
            sx = f"(W/2+(X-W/2)/{factor})"
            sy = f"(H/2+(Y-H/2)/{factor})"
            inside = (f"(1-lt({sx},0))*(1-gt({sx},W-1))"
                      f"*(1-lt({sy},0))*(1-gt({sy},H-1))")
            chain += (
                f",geq=r='if({inside},r({sx},{sy}),0)':"
                f"g='if({inside},g({sx},{sy}),0)':"
                f"b='if({inside},b({sx},{sy}),0)':"
                f"a='if({inside},alpha({sx},{sy}),0)'")
        flip_envelope = item.get('flip_envelope')
        if flip_envelope:
            # Per-frame mirror: hflip/vflip have no per-frame eval,
            # so a geq coordinate swap applies the envelope's step
            # mode at each frame (measured clean on this FFmpeg: the
            # mirror switches exactly at the keyframe time). It sits
            # where the fixed flip sits -- right after scaling,
            # before any alpha/rotation work.
            h_expr, v_expr = flip_envelope_expressions(
                flip_envelope, start=item.get('start') or 0)
            xs = f'if(({h_expr}),W-1-X,X)'
            ys = f'if(({v_expr}),H-1-Y,Y)'
            chain += (
                f",geq=r='r({xs},{ys})':g='g({xs},{ys})':"
                f"b='b({xs},{ys})':a='alpha({xs},{ys})'")
        else:
            flip_node = flip_filter(item.get('flip') or 'none')
            if flip_node:
                # Mirror the scaled image before any alpha/rotation work:
                # flip and rotation compose in that order, and a flip
                # never changes the image dimensions.
                chain += f',{flip_node}'
        factors = []
        if envelope:
            factors.append(opacity_envelope_expression(
                envelope, start=item.get('start') or 0,
                curve=item.get('opacity_envelope_curve') or 'linear'))
        if (item.get('fade_in') or 0) > 0 or (item.get('fade_out') or 0) > 0:
            factors.append(image_fade_expression(item))
        if factors:
            # The fade filter is linear-only; geq scales the alpha
            # channel per frame with the envelope/fade expressions, the
            # video analogue of the A3 volume='...':eval=frame chain.
            joined = '*'.join(f'({factor})' for factor in factors)
            chain += (
                f",geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':"
                f"a='alpha(X,Y)*{joined}'"
            )
        rotation_envelope = item.get('rotation_envelope')
        rotation = 0 if rotation_envelope else (item.get('rotation') or 0)
        scaled_h = None
        if rotation_envelope:
            # Per-frame rotation via geq coordinate rotation on a
            # transparent diagonal canvas: the rotate filter with a
            # per-frame angle sweeps a union of intermediate angles
            # (measured in fusion-v2-rotation), while a raw geq probe
            # kept the bar's pixel count stable at every angle and
            # evolved its bbox cleanly 0 -> 90 degrees. The scaled
            # height is probed from the real file because placement
            # below is center-anchored and needs it.
            src_w, src_h = image_size(item['path'])
            scaled_h = max(2, 2 * round(scale_width * src_h / src_w / 2))
            canvas = math.ceil(math.hypot(scale_width, scaled_h))
            pad_x = (canvas - scale_width) // 2
            pad_y = (canvas - scaled_h) // 2
            angle = rotation_envelope_expression(
                rotation_envelope, start=item.get('start') or 0,
                curve=item.get('rotation_envelope_curve') or 'linear')
            sx = (f"(W/2+cos({angle})*(X-W/2)"
                  f"+sin({angle})*(Y-H/2))")
            sy = (f"(H/2-sin({angle})*(X-W/2)"
                  f"+cos({angle})*(Y-H/2))")
            chain += (
                f",pad={canvas}:{canvas}:{pad_x}:{pad_y}:color=black@0,"
                f"geq=r='r({sx},{sy})':g='g({sx},{sy})':"
                f"b='b({sx},{sy})':a='alpha({sx},{sy})'")
        if rotation:
            # A fixed angle renders exactly; the diagonal canvas
            # (transparent fill) keeps the whole image at any angle.
            # The scaled height is probed from the real file because
            # the placement below is center-anchored and needs it.
            src_w, src_h = image_size(item['path'])
            scaled_h = max(2, 2 * round(scale_width * src_h / src_w / 2))
            chain += (
                f",rotate=a={math.radians(rotation):.6f}"
                f":ow='ceil(hypot(iw,ih))':oh='ceil(hypot(iw,ih))'"
                f':c=none'
            )
        centered = bool(rotation or rotation_envelope or size_envelope)
        if centered and scaled_h is None:
            # Center-anchored placement needs the scaled height: probe
            # it from the real file, as the rotation branches do.
            src_w, src_h = image_size(item['path'])
            scaled_h = max(2, 2 * round(scale_width * src_h / src_w / 2))
        filters.append(chain + f'[layerimg{index}]')
        out = f'[vextra{index}]'
        position_envelope = item.get('position_envelope')
        if position_envelope:
            # The overlay filter evaluates x/y per frame (variable t,
            # absolute time): the envelope moves the layer for real,
            # the position analogue of the geq alpha chain above.
            pos_x, pos_y = position_envelope_expressions(
                position_envelope, start=item.get('start') or 0,
                curve=item.get('position_envelope_curve') or 'linear')
            if centered:
                # Center-anchored: the envelope point is the image
                # center; w/h are the rotated canvas dimensions.
                overlay_position = (
                    f"x='((W-{scale_width})*({pos_x})"
                    f"+{scale_width}/2)-w/2'"
                    f":y='((H-{scaled_h})*({pos_y})"
                    f"+{scaled_h}/2)-h/2'")
            else:
                overlay_position = (
                    f"x='(W-w)*({pos_x})':y='(H-h)*({pos_y})'")
        elif centered:
            overlay_position = (
                f"x='((W-{scale_width})*{item['x']:.4f}"
                f"+{scale_width}/2)-w/2'"
                f":y='((H-{scaled_h})*{item['y']:.4f}"
                f"+{scaled_h}/2)-h/2'")
        else:
            overlay_position = (
                f'x=(W-w)*{item["x"]:.4f}:y=(H-h)*{item["y"]:.4f}')
        filters.append(
            f'{current_video}[layerimg{index}]'
            f'overlay={overlay_position}:'
            f'enable=\'between(t,{item["start"]:.4f},{item["end"]:.4f})\':'
            f'shortest=1{out}'
        )
        current_video = out
    audio_nodes = [current_audio]
    for index, item in enumerate(audio_layers):
        slot = idx + len(image_layers) + index
        delay_ms = round(item['start']*1000)
        base_chain = (
            f'[{slot}:a]atrim=start={item["source_start"]:.4f}:'
            f'duration={item["duration"]:.4f},'
            f'asetpts=PTS-STARTPTS,aresample=48000,'
            f'aformat=channel_layouts=stereo,{_volume_filter(item)}'
        )
        if item.get('pan_envelope'):
            filters.append(f'{base_chain}[apre{index}]')
            filters.extend(pan_envelope_filters(
                item, index, f'[apre{index}]', delay_ms))
        else:
            pan_node = pan_filter(item)
            pan_segment = f'{pan_node},' if pan_node else ''
            filters.append(
                f'{base_chain},{pan_segment}adelay={delay_ms}:all=1'
                f'[atrack{index}]'
            )
        audio_nodes.append(f'[atrack{index}]')
    if audio_layers:
        filters.append(
            ''.join(audio_nodes) +
            f'amix=inputs={len(audio_nodes)}:duration=first:dropout_transition=0[atotal]'
        )
        current_audio = '[atotal]'
    return current_video, current_audio, len(image_layers)+len(audio_layers)
