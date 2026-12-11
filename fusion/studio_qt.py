"""DEXTER FUSION STUDIO — Qt native professional editing workspace.

V1 export uses the real FFmpeg rendering engine. The source preview is not
yet a composited multi-track output preview; unsupported tracks are labelled.
"""
from __future__ import annotations

import math
import os
from pathlib import Path
import subprocess
import sys

from PySide6.QtCore import Qt, QThread, Signal, QUrl, QSize
from PySide6.QtGui import (
    QAction, QColor, QBrush, QPen, QFont, QIcon, QPainter, QPixmap,
    QKeySequence, QShortcut, QLinearGradient,
)
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QFileDialog, QSplitter, QListWidget,
    QListWidgetItem, QComboBox, QDoubleSpinBox, QSlider, QLineEdit,
    QMessageBox, QToolBar, QFrame, QProgressBar, QGraphicsScene,
    QGraphicsView, QGraphicsRectItem, QGraphicsSimpleTextItem, QGraphicsPixmapItem,
    QSizePolicy, QScrollArea, QGroupBox, QInputDialog, QDockWidget, QStackedWidget,
    QDialog, QFormLayout, QDialogButtonBox,
)
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput
from PySide6.QtMultimediaWidgets import QVideoWidget

from .engine import EFFECTS, export_plan
from .media import required
from .phase2 import apply_timeline
from .project import create_project
from .profiles import GUEST_SLUG, ProfileManager
from .studio_model import StudioDocument
from .waveform import audio_peaks, peaks_for_layer_stereo
from .audio_meters import (classify_db, db_to_fraction, levels_for_layer,
                           summarize_levels, summarize_levels_stereo)
from .composition_layers import (FADE_CURVES, FLIP_MODES,
                                 _FADE_CURVE_LONG, _FADE_CURVE_SHORT,
                                 _FLIP_LONG, _FLIP_SHORT, gain_at,
                                 layer_envelope_curves,
                                 layer_fade_curves, layer_flip_modes,
                                 layer_gain_at, layer_gain_range,
                                 layer_opacity_range, layer_pan_range,
                                 layer_v2_envelope_curves,
                                 layer_position_range,
                                 layer_rotation_range,
                                 layer_width_range)
from .caption_styles import CAPTION_STYLES
from .director import parse_prompt, render_motion

ACCENT = '#28E7B6'
BG = '#0B1019'
PANEL = '#151D2A'
BORDER = '#293448'
TEXT = '#E8EEF9'
DIM = '#8190AA'

STYLE = """
QWidget { background: #0B1019; color: #E8EEF9; font-family: 'Segoe UI'; font-size: 12px; }
QMainWindow, QSplitter { background: #0B1019; }
QFrame#Surface, QGroupBox { background: #151D2A; border: 1px solid #293448; border-radius: 10px; }
QGroupBox { margin-top: 15px; padding: 12px 9px 8px; font-weight: 700; }
QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 0 5px; color: #E8EEF9; }
QLabel#Section { color: #F6FAFF; font-size: 13px; font-weight: 700; }
QLabel#Muted { color: #8190AA; font-size: 11px; }
QLabel#ProjectTitle { font-size: 15px; color: #F6FAFF; font-weight: 750; }
QLabel#Brand { font-size: 16px; color: #EAF8F8; font-weight: 800; letter-spacing: 1px; }
QPushButton { background: #233148; border: 1px solid #34445F; border-radius: 7px; padding: 8px 12px; font-weight: 650; }
QPushButton:hover { background: #344560; border-color: #28E7B6; }
QPushButton:pressed { background: #1C8170; }
QPushButton#Primary { background: #21D8AC; color: #061A18; border: 0; font-weight: 800; }
QPushButton#Primary:hover { background: #77FFDB; }
QPushButton:disabled { color: #66758B; background: #182130; border-color: #283244; }
QComboBox, QDoubleSpinBox, QLineEdit { background: #101725; border: 1px solid #34445F; border-radius: 6px; padding: 6px; min-height: 24px; }
QComboBox::drop-down { border: none; width: 22px; }
QComboBox QAbstractItemView { background: #192338; selection-background-color: #276558; }
QListWidget { background: #111A29; border: 1px solid #293448; border-radius: 7px; padding: 5px; }
QListWidget::item { padding: 6px; border-radius: 5px; }
QListWidget::item:selected { background: #1D5049; color: white; }
QSlider::groove:horizontal { background: #303E55; height: 5px; border-radius: 2px; }
QSlider::handle:horizontal { background: #28E7B6; width: 14px; margin: -5px 0; border-radius: 7px; }
QProgressBar { background: #1F2D41; color: #E8EEF9; border: 0; border-radius: 5px; min-height: 8px; }
QProgressBar::chunk { background: #28E7B6; border-radius: 5px; }
QScrollBar:horizontal, QScrollBar:vertical { background: #151D2A; width: 12px; height: 12px; }
QScrollBar::handle:horizontal, QScrollBar::handle:vertical { background: #3A4A62; border-radius: 5px; min-height: 25px; }
QToolBar { background: #111A29; border-bottom: 1px solid #293448; padding: 7px; spacing: 6px; }
QMenuBar { background: #111A29; padding: 4px; }
QMenuBar::item:selected, QMenu::item:selected { background: #21483F; }
QMenu { background: #192338; border: 1px solid #34445F; }
QStatusBar { background: #101725; color: #96A8C2; border-top: 1px solid #293448; }
QSplitter::handle { background: #293448; }
"""


def label(text, kind='Muted'):
    result = QLabel(text)
    result.setObjectName(kind)
    return result


def format_time(seconds):
    total = max(0, float(seconds))
    hrs = int(total // 3600)
    minutes = int((total % 3600) // 60)
    secs = int(total % 60)
    frames = round((total - math.floor(total)) * 30)
    return f'{hrs:02}:{minutes:02}:{secs:02}:{frames:02}'


def _fps_text(raw):
    """Display text for a source frame rate.

    media.probe returns the raw avg_frame_rate rational ('24/1',
    '30000/1001'); an integral rate reads as an integer ('24 fps'),
    a fractional one with two decimals ('29.97 fps'), and a missing,
    zero or unparseable rate returns '' so the caller keeps its
    exact previous text instead of inventing a rate.
    """
    try:
        num, sep, den = str(raw or '').partition('/')
        value = float(num) / float(den) if sep else float(num)
    except (TypeError, ValueError, ZeroDivisionError):
        return ''
    if value <= 0:
        return ''
    if abs(value - round(value)) < 0.01:
        return f'{int(round(value))} fps'
    return f'{value:.2f} fps'


def _audio_text(value):
    """Display text for a source's audio presence.

    media.probe returns 'audio' as a bool (any audio stream in the
    source); True reads 'con audio', False reads 'sin audio', and a
    missing or non-bool value returns '' so the caller keeps its
    exact previous text instead of inventing a presence.
    """
    if value is True:
        return 'con audio'
    if value is False:
        return 'sin audio'
    return ''


def _codec_text(value):
    """Display text for a source's video codec.

    media.probe returns 'codec' as the ffprobe codec_name of the
    video stream ('h264', 'mpeg4', 'hevc'); a non-empty string
    reads as the codec name itself, and a missing, empty or
    non-string value returns '' so the caller keeps its exact
    previous text instead of inventing a codec.
    """
    if isinstance(value, str) and value.strip():
        return value.strip()
    return ''


def _audio_codec_text(value):
    """Display text for a source's audio codec.

    media.probe returns 'audio_codec' as the ffprobe codec_name of
    the audio stream ('aac', 'mp3', 'opus'); a non-empty string
    reads as the codec name itself, and a missing, empty or
    non-string value returns '' so the caller keeps its exact
    previous text instead of inventing an audio codec.
    """
    if isinstance(value, str) and value.strip():
        return value.strip()
    return ''


def _audio_channels_text(value):
    """Display text for a source's audio channel count.

    media.probe returns 'audio_channels' as the ffprobe channels
    count of the audio stream; 1 reads 'mono', 2 reads 'estéreo',
    more read 'N canales', and a missing, zero, negative, bool or
    non-integer value returns '' so the caller keeps its exact
    previous text instead of inventing a channel layout.
    """
    if isinstance(value, bool) or not isinstance(value, int):
        return ''
    if value == 1:
        return 'mono'
    if value == 2:
        return 'estéreo'
    if value > 2:
        return f'{value} canales'
    return ''


def _audio_sample_rate_text(value):
    """Display text for a source's audio sample rate.

    media.probe returns 'audio_sample_rate' as the ffprobe
    sample_rate of the audio stream; a positive integer reads
    'N Hz', and a missing, zero, negative, bool or non-integer
    value returns '' so the caller keeps its exact previous
    text instead of inventing a sample rate.
    """
    if isinstance(value, bool) or not isinstance(value, int):
        return ''
    if value > 0:
        return f'{value} Hz'
    return ''


def _audio_bit_rate_text(value):
    """Display text for a source's audio bit rate.

    media.probe returns 'audio_bit_rate' as the ffprobe bit_rate
    of the audio stream, in bits per second; a positive integer
    reads in whole kbps, rounded ('65 kbps' for 64914), and a
    missing, zero, negative, sub-kbps, bool or non-integer value
    returns '' so the caller keeps its exact previous text
    instead of inventing a bit rate.
    """
    if isinstance(value, bool) or not isinstance(value, int):
        return ''
    if value > 0:
        kbps = round(value / 1000)
        if kbps > 0:
            return f'{kbps} kbps'
    return ''


def _video_bit_rate_text(value):
    """Display text for a source's video bit rate.

    media.probe returns 'video_bit_rate' as the ffprobe bit_rate
    of the video stream, in bits per second; a positive integer
    reads in whole kbps, rounded ('698 kbps' for 698340), and a
    missing, zero, negative, sub-kbps, bool or non-integer value
    returns '' so the caller keeps its exact previous text
    instead of inventing a bit rate. The caller prefixes it
    with 'video' so it never merges with the audio bit rate
    named just before it.
    """
    if isinstance(value, bool) or not isinstance(value, int):
        return ''
    if value > 0:
        kbps = round(value / 1000)
        if kbps > 0:
            return f'{kbps} kbps'
    return ''


def _rotation_text(value):
    """Display text for a source's display rotation.

    media.probe returns 'rotation' as the ffprobe display-matrix
    rotation of the video stream, in degrees, exactly as ffprobe
    reports it (a phone recording stored sideways reports -90);
    a non-zero integer reads 'rotación N°' with that value, and
    a missing, zero, bool or non-integer value returns '' so
    the caller keeps its exact previous text instead of
    inventing a rotation.
    """
    if isinstance(value, bool) or not isinstance(value, int):
        return ''
    if value != 0:
        return f'rotación {value}°'
    return ''


def _aspect_text(value):
    """Display text for a source's display aspect ratio.

    media.probe returns 'display_aspect' as the ffprobe
    display_aspect_ratio of the video stream, but only for an
    anamorphic source (non-square sample aspect ratio), where
    the size on screen differs from the coded size a player
    shows ('4:3' for a 320x180 frame stored with SAR 3:4); a
    well-formed positive 'N:M' ratio reads 'aspecto N:M', and
    a missing, empty, malformed, zero-part or non-string value
    returns '' so the caller keeps its exact previous text
    instead of inventing an aspect.
    """
    if not isinstance(value, str):
        return ''
    num, sep, den = value.strip().partition(':')
    if not sep:
        return ''
    try:
        top = int(num)
        bottom = int(den)
    except ValueError:
        return ''
    if top <= 0 or bottom <= 0:
        return ''
    return f'aspecto {top}:{bottom}'


def _color_range_text(value):
    """Display text for a source's color range.

    media.probe returns 'color_range' as the ffprobe color_range
    of the video stream ('pc' for a full-range source, 'tv' for a
    limited-range one, 'unknown' when the file carries no tag);
    only a full range reads text ('rango completo'), because
    limited is the range every player assumes by default, and a
    missing, empty, unknown or non-string value returns '' so
    the caller keeps its exact previous text instead of
    inventing a range.
    """
    if not isinstance(value, str):
        return ''
    if value.strip() in ('pc', 'jpeg'):
        return 'rango completo'
    return ''


def _colorimetry_text(primaries, transfer):
    """Display text for a source's colorimetry.

    media.probe returns 'color_primaries' and 'color_transfer'
    as the ffprobe color_primaries / color_transfer of the video
    stream ('bt2020' primaries for a wide-gamut source,
    'smpte2084' for a PQ HDR transfer, 'arib-std-b67' for an
    HLG one, 'unknown' when the file carries no tags); only a
    wide gamut or an HDR transfer reads text ('BT.2020',
    'HDR PQ', 'HDR HLG', combined 'BT.2020 HDR PQ'), because
    BT.709 SDR is what every player assumes by default, and a
    missing, empty, unknown or non-string value returns '' so
    the caller keeps its exact previous text instead of
    inventing a colorimetry.
    """
    if not isinstance(primaries, str) or not isinstance(transfer, str):
        return ''
    parts = []
    if primaries.strip() == 'bt2020':
        parts.append('BT.2020')
    if transfer.strip() == 'smpte2084':
        parts.append('HDR PQ')
    elif transfer.strip() == 'arib-std-b67':
        parts.append('HDR HLG')
    return ' '.join(parts)


def _color_transfer_linear_text(value):
    """Display text for a source's linear transfer.

    media.probe returns 'color_transfer' as the ffprobe
    color_transfer of the video stream ('linear' for a
    linear-light source, 'bt709' for an ordinary HD
    one); _colorimetry_text reads that tag only for an
    HDR transfer (PQ/HLG), so it discards the linear
    transfer compositing/VFX masters and linear
    color-correction workflows carry, and only a
    linear tag reads text ('lineal'), because the
    BT.709 gamma transfer is the one every player
    assumes by default, and a missing, empty, BT.709,
    HDR or non-string value returns '' so the caller
    keeps its exact previous text instead of inventing
    a transfer (an HDR source keeps the text
    _colorimetry_text already gives it).
    """
    if not isinstance(value, str):
        return ''
    if value.strip() == 'linear':
        return 'lineal'
    return ''


def _color_transfer_srgb_text(value):
    """Display text for a source's sRGB transfer.

    media.probe returns 'color_transfer' as the ffprobe
    color_transfer of the video stream ('iec61966-2-1'
    for a source with an sRGB transfer, 'bt709' for an
    ordinary HD one); _colorimetry_text reads that tag
    only for an HDR transfer (PQ/HLG) and
    _color_transfer_linear_text reads it only for a
    linear one, so both discard the sRGB transfer
    (IEC 61966-2-1) that screen recordings, graphics
    and computer-generated content tagged sRGB carry,
    and only an 'iec61966-2-1' tag reads text ('sRGB'),
    because the BT.709 gamma transfer is the one every
    player assumes by default, and a missing, empty,
    BT.709, HDR, linear or non-string value returns ''
    so the caller keeps its exact previous text
    instead of inventing a transfer (an HDR source
    keeps the text _colorimetry_text already gives it
    and a linear source keeps the text
    _color_transfer_linear_text already gives it).
    """
    if not isinstance(value, str):
        return ''
    if value.strip() == 'iec61966-2-1':
        return 'sRGB'
    return ''


def _color_transfer_log_text(value):
    """Display text for a source's logarithmic transfer.

    media.probe returns 'color_transfer' as the ffprobe
    color_transfer of the video stream ('log100' for a
    source with a logarithmic transfer -- the tag
    ffprobe reports for the 'log' transfer an encoder
    is asked for --, 'bt709' for an ordinary HD one);
    _colorimetry_text reads that tag only for a wide
    gamut or an HDR transfer (PQ/HLG),
    _color_transfer_linear_text reads it only for a
    linear one and _color_transfer_srgb_text reads it
    only for an sRGB one, so all three discard the
    logarithmic transfer (the log curve that
    color-grading masters and camera/VFX log
    workflows carry), and only a 'log100' tag reads
    text ('logarítmica'), because the BT.709 gamma
    transfer is the one every player assumes by
    default, and a missing, empty, BT.709, HDR,
    linear, sRGB, log-sqrt ('log316', a different
    tag) or non-string value returns '' so the
    caller keeps its exact previous text instead of
    inventing a transfer (an HDR source keeps the
    text _colorimetry_text already gives it, a
    linear source keeps the text
    _color_transfer_linear_text already gives it
    and an sRGB source keeps the text
    _color_transfer_srgb_text already gives it).
    """
    if not isinstance(value, str):
        return ''
    if value.strip() == 'log100':
        return 'logarítmica'
    return ''


def _color_transfer_logsqrt_text(value):
    """Display text for a source's log-sqrt transfer.

    media.probe returns 'color_transfer' as the ffprobe
    color_transfer of the video stream ('log316' for a
    source with a square-root logarithmic transfer --
    the tag ffprobe reports for the 'log_sqrt'
    transfer an encoder is asked for --, 'bt709' for
    an ordinary HD one); _colorimetry_text reads that
    tag only for a wide gamut or an HDR transfer
    (PQ/HLG), _color_transfer_linear_text reads it
    only for a linear one, _color_transfer_srgb_text
    reads it only for an sRGB one and
    _color_transfer_log_text reads it only for a
    logarithmic one ('log100'), so all four discard
    the log-sqrt transfer (the square-root log curve
    of the log family), and only a 'log316' tag reads
    text ('logarítmica raíz'), because the BT.709
    gamma transfer is the one every player assumes
    by default, and a missing, empty, BT.709, HDR,
    linear, sRGB, logarithmic ('log100', a different
    tag) or non-string value returns '' so the
    caller keeps its exact previous text instead of
    inventing a transfer (an HDR source keeps the
    text _colorimetry_text already gives it, a
    linear source keeps the text
    _color_transfer_linear_text already gives it, an
    sRGB source keeps the text
    _color_transfer_srgb_text already gives it and
    a logarithmic source keeps the text
    _color_transfer_log_text already gives it).
    """
    if not isinstance(value, str):
        return ''
    if value.strip() == 'log316':
        return 'logarítmica raíz'
    return ''


def _color_transfer_xvycc_text(value):
    """Display text for a source's xvYCC transfer.

    media.probe returns 'color_transfer' as the ffprobe
    color_transfer of the video stream ('iec61966-2-4'
    for a source with an xvYCC transfer -- the
    extended-gamut YCC transfer of IEC 61966-2-4 --,
    'bt709' for an ordinary HD one); _colorimetry_text
    reads that tag only for a wide gamut or an HDR
    transfer (PQ/HLG), _color_transfer_linear_text
    reads it only for a linear one,
    _color_transfer_srgb_text reads it only for an
    sRGB one, _color_transfer_log_text reads it only
    for a logarithmic one ('log100') and
    _color_transfer_logsqrt_text reads it only for a
    log-sqrt one ('log316'), so all five discard the
    xvYCC transfer (the extended-gamut YCC transfer
    HDMI xvYCC camcorders and AVCHD content carry),
    and only an 'iec61966-2-4' tag reads text
    ('xvYCC'), because the BT.709 gamma transfer is
    the one every player assumes by default, and a
    missing, empty, BT.709, HDR, linear, sRGB
    ('iec61966-2-1', a different tag), logarithmic or
    log-sqrt value or a non-string value returns ''
    so the caller keeps its exact previous text
    instead of inventing a transfer (an HDR source
    keeps the text _colorimetry_text already gives
    it, a linear source keeps the text
    _color_transfer_linear_text already gives it, an
    sRGB source keeps the text
    _color_transfer_srgb_text already gives it, a
    logarithmic source keeps the text
    _color_transfer_log_text already gives it and a
    log-sqrt source keeps the text
    _color_transfer_logsqrt_text already gives it).
    """
    if not isinstance(value, str):
        return ''
    if value.strip() == 'iec61966-2-4':
        return 'xvYCC'
    return ''


def _color_transfer_bt2020_10_text(value):
    """Display text for a source's BT.2020 10-bit transfer.

    media.probe returns 'color_transfer' as the ffprobe
    color_transfer of the video stream ('bt2020-10'
    for a source with a BT.2020 10-bit transfer,
    'bt709' for an ordinary HD one); _colorimetry_text
    reads that tag only for a wide gamut or an HDR
    transfer (PQ/HLG), _color_transfer_linear_text
    reads it only for a linear one,
    _color_transfer_srgb_text reads it only for an
    sRGB one, _color_transfer_log_text reads it only
    for a logarithmic one ('log100'),
    _color_transfer_logsqrt_text reads it only for a
    log-sqrt one ('log316') and
    _color_transfer_xvycc_text reads it only for an
    xvYCC one ('iec61966-2-4'), so all six discard the
    BT.2020 10-bit transfer (the transfer function
    ITU-R BT.2020 defines for 10-bit sources, which
    10-bit SDR BT.2020 masters and broadcasts carry),
    and only a 'bt2020-10' tag reads text
    ('BT.2020 10 bits'), because the BT.709 gamma
    transfer is the one every player assumes by
    default, and a missing, empty, BT.709, HDR,
    linear, sRGB ('iec61966-2-1', a different tag),
    logarithmic, log-sqrt, xvYCC or BT.2020 12-bit
    ('bt2020-12', a different tag) value or a
    non-string value returns '' so the caller keeps
    its exact previous text instead of inventing a
    transfer (an HDR source keeps the text
    _colorimetry_text already gives it, a linear
    source keeps the text
    _color_transfer_linear_text already gives it, an
    sRGB source keeps the text
    _color_transfer_srgb_text already gives it, a
    logarithmic source keeps the text
    _color_transfer_log_text already gives it, a
    log-sqrt source keeps the text
    _color_transfer_logsqrt_text already gives it
    and an xvYCC source keeps the text
    _color_transfer_xvycc_text already gives it).
    """
    if not isinstance(value, str):
        return ''
    if value.strip() == 'bt2020-10':
        return 'BT.2020 10 bits'
    return ''


def _color_transfer_bt2020_12_text(value):
    """Display text for a source's BT.2020 12-bit transfer.

    media.probe returns 'color_transfer' as the ffprobe
    color_transfer of the video stream ('bt2020-12'
    for a source with a BT.2020 12-bit transfer,
    'bt709' for an ordinary HD one); _colorimetry_text
    reads that tag only for a wide gamut or an HDR
    transfer (PQ/HLG), _color_transfer_linear_text
    reads it only for a linear one,
    _color_transfer_srgb_text reads it only for an
    sRGB one, _color_transfer_log_text reads it only
    for a logarithmic one ('log100'),
    _color_transfer_logsqrt_text reads it only for a
    log-sqrt one ('log316'),
    _color_transfer_xvycc_text reads it only for an
    xvYCC one ('iec61966-2-4') and
    _color_transfer_bt2020_10_text reads it only for
    a BT.2020 10-bit one ('bt2020-10'), so all seven
    discard the BT.2020 12-bit transfer (the transfer
    function ITU-R BT.2020 defines for 12-bit
    sources, which 12-bit SDR BT.2020 masters
    carry), and only a 'bt2020-12' tag reads text
    ('BT.2020 12 bits'), because the BT.709 gamma
    transfer is the one every player assumes by
    default, and a missing, empty, BT.709, HDR,
    linear, sRGB ('iec61966-2-1', a different tag),
    logarithmic, log-sqrt, xvYCC or BT.2020 10-bit
    ('bt2020-10', a different tag) value or a
    non-string value returns '' so the caller keeps
    its exact previous text instead of inventing a
    transfer (an HDR source keeps the text
    _colorimetry_text already gives it, a linear
    source keeps the text
    _color_transfer_linear_text already gives it, an
    sRGB source keeps the text
    _color_transfer_srgb_text already gives it, a
    logarithmic source keeps the text
    _color_transfer_log_text already gives it, a
    log-sqrt source keeps the text
    _color_transfer_logsqrt_text already gives it,
    an xvYCC source keeps the text
    _color_transfer_xvycc_text already gives it and
    a BT.2020 10-bit source keeps the text
    _color_transfer_bt2020_10_text already gives
    it).
    """
    if not isinstance(value, str):
        return ''
    if value.strip() == 'bt2020-12':
        return 'BT.2020 12 bits'
    return ''


def _color_transfer_bt470m_text(value):
    """Display text for a source's BT.470 M transfer.

    media.probe returns 'color_transfer' as the ffprobe
    color_transfer of the video stream ('bt470m'
    for a source with a BT.470 M transfer,
    'bt709' for an ordinary HD one); _colorimetry_text
    reads that tag only for a wide gamut or an HDR
    transfer (PQ/HLG), _color_transfer_linear_text
    reads it only for a linear one,
    _color_transfer_srgb_text reads it only for an
    sRGB one, _color_transfer_log_text reads it only
    for a logarithmic one ('log100'),
    _color_transfer_logsqrt_text reads it only for a
    log-sqrt one ('log316'),
    _color_transfer_xvycc_text reads it only for an
    xvYCC one ('iec61966-2-4'),
    _color_transfer_bt2020_10_text reads it only for
    a BT.2020 10-bit one ('bt2020-10') and
    _color_transfer_bt2020_12_text reads it only for
    a BT.2020 12-bit one ('bt2020-12'), so all eight
    discard the BT.470 M transfer (the gamma 2.2
    transfer function of ITU-R BT.470 System M,
    which legacy NTSC/M broadcast masters carry;
    ffprobe names its enum 4 'bt470m', the canonical
    name this helper keys on -- 'gamma22' is only
    the ffmpeg input alias for that same enum and
    never comes back from ffprobe), and only a
    'bt470m' tag reads text ('BT.470 M'), because
    the BT.709 gamma transfer is the one every
    player assumes by default, and a missing, empty,
    BT.709, HDR, linear, sRGB ('iec61966-2-1', a
    different tag), logarithmic, log-sqrt, xvYCC,
    BT.2020 10-bit ('bt2020-10', a different tag)
    or BT.2020 12-bit ('bt2020-12', a different
    tag) value or a non-string value returns '' so
    the caller keeps its exact previous text instead
    of inventing a transfer (an HDR source keeps the
    text _colorimetry_text already gives it, a
    linear source keeps the text
    _color_transfer_linear_text already gives it, an
    sRGB source keeps the text
    _color_transfer_srgb_text already gives it, a
    logarithmic source keeps the text
    _color_transfer_log_text already gives it, a
    log-sqrt source keeps the text
    _color_transfer_logsqrt_text already gives it,
    an xvYCC source keeps the text
    _color_transfer_xvycc_text already gives it, a
    BT.2020 10-bit source keeps the text
    _color_transfer_bt2020_10_text already gives it
    and a BT.2020 12-bit source keeps the text
    _color_transfer_bt2020_12_text already gives
    it). This is the transfer tag, not the BT.470 M
    matrix: _color_primaries_bt470m_text reads the
    color primaries, and the color_space matrix has
    no BT.470 M value in FFmpeg at all.
    """
    if not isinstance(value, str):
        return ''
    if value.strip() == 'bt470m':
        return 'BT.470 M'
    return ''


def _color_transfer_bt470bg_text(value):
    """Display text for a source's BT.470 BG transfer.

    media.probe returns 'color_transfer' as the ffprobe
    color_transfer of the video stream ('bt470bg'
    for a source with a BT.470 BG transfer,
    'bt709' for an ordinary HD one); _colorimetry_text
    reads that tag only for a wide gamut or an HDR
    transfer (PQ/HLG), _color_transfer_linear_text
    reads it only for a linear one,
    _color_transfer_srgb_text reads it only for an
    sRGB one, _color_transfer_log_text reads it only
    for a logarithmic one ('log100'),
    _color_transfer_logsqrt_text reads it only for a
    log-sqrt one ('log316'),
    _color_transfer_xvycc_text reads it only for an
    xvYCC one ('iec61966-2-4'),
    _color_transfer_bt2020_10_text reads it only for
    a BT.2020 10-bit one ('bt2020-10'),
    _color_transfer_bt2020_12_text reads it only for
    a BT.2020 12-bit one ('bt2020-12') and
    _color_transfer_bt470m_text reads it only for a
    BT.470 M one ('bt470m'), so all nine discard the
    BT.470 BG transfer (the gamma 2.8 transfer
    function of ITU-R BT.470 System B/G, which legacy
    PAL/SECAM broadcast masters carry; ffprobe names
    its enum 5 'bt470bg', the canonical name this
    helper keys on -- 'gamma28' is only the ffmpeg
    input alias for that same enum and never comes
    back from ffprobe), and only a 'bt470bg' tag
    reads text ('BT.470 BG'), because the BT.709
    gamma transfer is the one every player assumes
    by default, and a missing, empty, BT.709, HDR,
    linear, sRGB ('iec61966-2-1', a different tag),
    logarithmic, log-sqrt, xvYCC, BT.2020 10-bit
    ('bt2020-10', a different tag), BT.2020 12-bit
    ('bt2020-12', a different tag) or BT.470 M
    ('bt470m', a different tag) value or a
    non-string value returns '' so the caller keeps
    its exact previous text instead of inventing a
    transfer (an HDR source keeps the text
    _colorimetry_text already gives it, a linear
    source keeps the text
    _color_transfer_linear_text already gives it, an
    sRGB source keeps the text
    _color_transfer_srgb_text already gives it, a
    logarithmic source keeps the text
    _color_transfer_log_text already gives it, a
    log-sqrt source keeps the text
    _color_transfer_logsqrt_text already gives it,
    an xvYCC source keeps the text
    _color_transfer_xvycc_text already gives it, a
    BT.2020 10-bit source keeps the text
    _color_transfer_bt2020_10_text already gives it,
    a BT.2020 12-bit source keeps the text
    _color_transfer_bt2020_12_text already gives it
    and a BT.470 M source keeps the text
    _color_transfer_bt470m_text already gives it).
    This is the transfer tag, not the primaries or
    the matrix: _color_primaries_pal_text reads the
    color primaries ('bt470bg' there reads 'PAL')
    and _color_space_bt470bg_text reads the same
    string in the color_space matrix.
    """
    if not isinstance(value, str):
        return ''
    if value.strip() == 'bt470bg':
        return 'BT.470 BG'
    return ''


def _color_transfer_smpte170m_text(value):
    """Display text for a source's SMPTE 170M transfer.

    media.probe returns 'color_transfer' as the ffprobe
    color_transfer of the video stream ('smpte170m'
    for a source with an SMPTE 170M transfer,
    'bt709' for an ordinary HD one); _colorimetry_text
    reads that tag only for a wide gamut or an HDR
    transfer (PQ/HLG), _color_transfer_linear_text
    reads it only for a linear one,
    _color_transfer_srgb_text reads it only for an
    sRGB one, _color_transfer_log_text reads it only
    for a logarithmic one ('log100'),
    _color_transfer_logsqrt_text reads it only for a
    log-sqrt one ('log316'),
    _color_transfer_xvycc_text reads it only for an
    xvYCC one ('iec61966-2-4'),
    _color_transfer_bt2020_10_text reads it only for
    a BT.2020 10-bit one ('bt2020-10'),
    _color_transfer_bt2020_12_text reads it only for
    a BT.2020 12-bit one ('bt2020-12'),
    _color_transfer_bt470m_text reads it only for a
    BT.470 M one ('bt470m') and
    _color_transfer_bt470bg_text reads it only for a
    BT.470 BG one ('bt470bg'), so all ten discard the
    SMPTE 170M transfer (the transfer characteristic
    of SMPTE 170M, which BT.601-era SD broadcast
    masters carry; ffprobe names its enum 6
    'smpte170m', the canonical name this helper keys
    on, and ffmpeg accepts the same name on input),
    and only a 'smpte170m' tag reads text
    ('SMPTE 170M'), because the BT.709 gamma transfer
    is the one every player assumes by default, and a
    missing, empty, BT.709, HDR, linear, sRGB
    ('iec61966-2-1', a different tag), logarithmic,
    log-sqrt, xvYCC, BT.2020 10-bit ('bt2020-10', a
    different tag), BT.2020 12-bit ('bt2020-12', a
    different tag), BT.470 M ('bt470m', a different
    tag) or BT.470 BG ('bt470bg', a different tag)
    value or a non-string value returns '' so the
    caller keeps its exact previous text instead of
    inventing a transfer (an HDR source keeps the
    text _colorimetry_text already gives it, a linear
    source keeps the text
    _color_transfer_linear_text already gives it, an
    sRGB source keeps the text
    _color_transfer_srgb_text already gives it, a
    logarithmic source keeps the text
    _color_transfer_log_text already gives it, a
    log-sqrt source keeps the text
    _color_transfer_logsqrt_text already gives it,
    an xvYCC source keeps the text
    _color_transfer_xvycc_text already gives it, a
    BT.2020 10-bit source keeps the text
    _color_transfer_bt2020_10_text already gives it,
    a BT.2020 12-bit source keeps the text
    _color_transfer_bt2020_12_text already gives it,
    a BT.470 M source keeps the text
    _color_transfer_bt470m_text already gives it and
    a BT.470 BG source keeps the text
    _color_transfer_bt470bg_text already gives it).
    This is the transfer tag, not the primaries or
    the matrix: _color_primaries_ntsc_text reads the
    color primaries ('smpte170m' there reads 'NTSC')
    and _color_space_bt601_text reads the same
    string in the color_space matrix ('BT.601').
    """
    if not isinstance(value, str):
        return ''
    if value.strip() == 'smpte170m':
        return 'SMPTE 170M'
    return ''


def _color_transfer_smpte240m_text(value):
    """Display text for a source's SMPTE 240M transfer.

    media.probe returns 'color_transfer' as the ffprobe
    color_transfer of the video stream ('smpte240m'
    for a source with an SMPTE 240M transfer,
    'bt709' for an ordinary HD one); _colorimetry_text
    reads that tag only for a wide gamut or an HDR
    transfer (PQ/HLG), _color_transfer_linear_text
    reads it only for a linear one,
    _color_transfer_srgb_text reads it only for an
    sRGB one, _color_transfer_log_text reads it only
    for a logarithmic one ('log100'),
    _color_transfer_logsqrt_text reads it only for a
    log-sqrt one ('log316'),
    _color_transfer_xvycc_text reads it only for an
    xvYCC one ('iec61966-2-4'),
    _color_transfer_bt2020_10_text reads it only for
    a BT.2020 10-bit one ('bt2020-10'),
    _color_transfer_bt2020_12_text reads it only for
    a BT.2020 12-bit one ('bt2020-12'),
    _color_transfer_bt470m_text reads it only for a
    BT.470 M one ('bt470m') and
    _color_transfer_bt470bg_text reads it only for a
    BT.470 BG one ('bt470bg') and
    _color_transfer_smpte170m_text reads it only for
    an SMPTE 170M one ('smpte170m'), so all eleven
    discard the
    SMPTE 240M transfer (the transfer characteristic
    of SMPTE 240M, the early
    HDTV studio / film-transfer standard; ffprobe names its enum 7
    'smpte240m', the canonical name this helper keys
    on, and ffmpeg accepts the same name on input),
    and only a 'smpte240m' tag reads text
    ('SMPTE 240M'), because the BT.709 gamma transfer
    is the one every player assumes by default, and a
    missing, empty, BT.709, HDR, linear, sRGB
    ('iec61966-2-1', a different tag), logarithmic,
    log-sqrt, xvYCC, BT.2020 10-bit ('bt2020-10', a
    different tag), BT.2020 12-bit ('bt2020-12', a
    different tag), BT.470 M ('bt470m', a different
    tag), BT.470 BG ('bt470bg', a different
    tag) or SMPTE 170M ('smpte170m', a different tag)
    value or a non-string value returns '' so the
    caller keeps its exact previous text instead of
    inventing a transfer (an HDR source keeps the
    text _colorimetry_text already gives it, a linear
    source keeps the text
    _color_transfer_linear_text already gives it, an
    sRGB source keeps the text
    _color_transfer_srgb_text already gives it, a
    logarithmic source keeps the text
    _color_transfer_log_text already gives it, a
    log-sqrt source keeps the text
    _color_transfer_logsqrt_text already gives it,
    an xvYCC source keeps the text
    _color_transfer_xvycc_text already gives it, a
    BT.2020 10-bit source keeps the text
    _color_transfer_bt2020_10_text already gives it,
    a BT.2020 12-bit source keeps the text
    _color_transfer_bt2020_12_text already gives it,
    a BT.470 M source keeps the text
    _color_transfer_bt470m_text already gives it and
    a BT.470 BG source keeps the text
    _color_transfer_bt470bg_text already gives it
    and an SMPTE 170M source keeps the text
    _color_transfer_smpte170m_text already gives it).
    This is the transfer tag, not the primaries or
    the matrix: _color_primaries_smpte240m_text reads
    the color primaries ('smpte240m' there also reads
    'SMPTE 240M', a different field) and
    _color_space_smpte240m_text reads the same string
    in the color_space matrix.
    """
    if not isinstance(value, str):
        return ''
    if value.strip() == 'smpte240m':
        return 'SMPTE 240M'
    return ''


def _color_transfer_bt1361e_text(value):
    """Display text for a source's BT.1361 E transfer.

    media.probe returns 'color_transfer' as the ffprobe
    color_transfer of the video stream ('bt1361e'
    for a source with a BT.1361 extended transfer,
    'bt709' for an ordinary HD one); _colorimetry_text
    reads that tag only for a wide gamut or an HDR
    transfer (PQ/HLG), _color_transfer_linear_text
    reads it only for a linear one,
    _color_transfer_srgb_text reads it only for an
    sRGB one, _color_transfer_log_text reads it only
    for a logarithmic one ('log100'),
    _color_transfer_logsqrt_text reads it only for a
    log-sqrt one ('log316'),
    _color_transfer_xvycc_text reads it only for an
    xvYCC one ('iec61966-2-4'),
    _color_transfer_bt2020_10_text reads it only for
    a BT.2020 10-bit one ('bt2020-10'),
    _color_transfer_bt2020_12_text reads it only for
    a BT.2020 12-bit one ('bt2020-12'),
    _color_transfer_bt470m_text reads it only for a
    BT.470 M one ('bt470m'),
    _color_transfer_bt470bg_text reads it only for a
    BT.470 BG one ('bt470bg'),
    _color_transfer_smpte170m_text reads it only for
    an SMPTE 170M one ('smpte170m') and
    _color_transfer_smpte240m_text reads it only for
    an SMPTE 240M one ('smpte240m'), so all twelve
    discard the
    BT.1361 E transfer (the extended colour gamut
    transfer characteristic of ITU-R BT.1361;
    ffprobe names its enum 12
    'bt1361e', the canonical name this helper keys
    on, and ffmpeg accepts the same name on input),
    and only a 'bt1361e' tag reads text
    ('BT.1361 E'), because the BT.709 gamma transfer
    is the one every player assumes by default, and a
    missing, empty, BT.709, HDR, linear, sRGB
    ('iec61966-2-1', a different tag), logarithmic,
    log-sqrt, xvYCC, BT.2020 10-bit ('bt2020-10', a
    different tag), BT.2020 12-bit ('bt2020-12', a
    different tag), BT.470 M ('bt470m', a different
    tag), BT.470 BG ('bt470bg', a different
    tag), SMPTE 170M ('smpte170m', a different tag)
    or SMPTE 240M ('smpte240m', a different tag)
    value or a non-string value returns '' so the
    caller keeps its exact previous text instead of
    inventing a transfer (an HDR source keeps the
    text _colorimetry_text already gives it, a linear
    source keeps the text
    _color_transfer_linear_text already gives it, an
    sRGB source keeps the text
    _color_transfer_srgb_text already gives it, a
    logarithmic source keeps the text
    _color_transfer_log_text already gives it, a
    log-sqrt source keeps the text
    _color_transfer_logsqrt_text already gives it,
    an xvYCC source keeps the text
    _color_transfer_xvycc_text already gives it, a
    BT.2020 10-bit source keeps the text
    _color_transfer_bt2020_10_text already gives it,
    a BT.2020 12-bit source keeps the text
    _color_transfer_bt2020_12_text already gives it,
    a BT.470 M source keeps the text
    _color_transfer_bt470m_text already gives it, a
    BT.470 BG source keeps the text
    _color_transfer_bt470bg_text already gives it,
    an SMPTE 170M source keeps the text
    _color_transfer_smpte170m_text already gives it
    and an SMPTE 240M source keeps the text
    _color_transfer_smpte240m_text already gives it).
    This is the transfer tag, not the primaries or
    the matrix.
    """
    if not isinstance(value, str):
        return ''
    if value.strip() == 'bt1361e':
        return 'BT.1361 E'
    return ''


def _color_transfer_smpte428_text(value):
    """Display text for a source's SMPTE 428-1 transfer.

    media.probe returns 'color_transfer' as the ffprobe
    color_transfer of the video stream ('smpte428'
    for a source with an SMPTE ST 428-1 transfer,
    'bt709' for an ordinary HD one); the thirteen
    earlier transfer helpers read that tag only for
    their own transfers (wide gamut / HDR, linear,
    sRGB, log100, log316, xvYCC, BT.2020 10-bit,
    BT.2020 12-bit, BT.470 M, BT.470 BG, SMPTE 170M,
    SMPTE 240M and BT.1361 E), so all thirteen discard
    the SMPTE 428-1 transfer (the transfer
    characteristic of SMPTE ST 428-1, the X'Y'Z'
    encoding digital cinema masters (DCDM) carry;
    ffprobe names its enum 17
    'smpte428', the canonical name this helper keys
    on, and ffmpeg accepts the same name on input),
    and only an 'smpte428' tag reads text
    ('SMPTE 428-1'), because the BT.709 gamma transfer
    is the one every player assumes by default, and a
    missing, empty, BT.709, HDR, linear, sRGB,
    logarithmic, log-sqrt, xvYCC, BT.2020, BT.470,
    SMPTE 170M, SMPTE 240M or BT.1361 E value or a
    non-string value returns '' so the caller keeps
    its exact previous text instead of inventing a
    transfer (each other source keeps the text its
    own helper already gives it). This is the
    transfer tag, not the primaries: the same
    'smpte428' string in color_primaries is the XYZ
    primaries tag _color_primaries_xyz_text reads.
    """
    if not isinstance(value, str):
        return ''
    if value.strip() == 'smpte428':
        return 'SMPTE 428-1'
    return ''


def _color_primaries_p3_text(value):
    """Display text for a source's P3 color primaries.

    media.probe returns 'color_primaries' as the ffprobe
    color_primaries of the video stream ('smpte432' for a
    Display P3 source, 'smpte431' for a DCI-P3 one, 'bt709'
    for an ordinary HD one); _colorimetry_text reads that
    tag only for a BT.2020 gamut or an HDR transfer, so it
    discards the P3 gamut a cinema or phone master carries,
    and only a P3 tag reads text ('Display P3', 'DCI-P3'),
    because BT.709 is the gamut every player assumes by
    default, and a missing, empty, BT.709, BT.2020 or
    non-string value returns '' so the caller keeps its
    exact previous text instead of inventing a gamut (a
    BT.2020 source keeps the text _colorimetry_text
    already gives it).
    """
    if not isinstance(value, str):
        return ''
    tag = value.strip()
    if tag == 'smpte432':
        return 'Display P3'
    if tag == 'smpte431':
        return 'DCI-P3'
    return ''


def _color_primaries_xyz_text(value):
    """Display text for a source's XYZ color primaries.

    media.probe returns 'color_primaries' as the ffprobe
    color_primaries of the video stream ('smpte428' for an
    X'Y'Z' source, 'bt709' for an ordinary HD one);
    _colorimetry_text reads that tag only for a BT.2020
    gamut or an HDR transfer and _color_primaries_p3_text
    reads it only for P3, so both discard the XYZ
    primaries a digital cinema master (DCDM) carries, and
    only an XYZ tag reads text ('XYZ'), because BT.709 is
    the gamut every player assumes by default, and a
    missing, empty, BT.709, BT.2020, P3 or non-string
    value returns '' so the caller keeps its exact
    previous text instead of inventing a gamut (a P3
    source keeps the text _color_primaries_p3_text
    already gives it).
    """
    if not isinstance(value, str):
        return ''
    if value.strip() == 'smpte428':
        return 'XYZ'
    return ''


def _color_primaries_film_text(value):
    """Display text for a source's film color primaries.

    media.probe returns 'color_primaries' as the ffprobe
    color_primaries of the video stream ('film' for a
    source with generic film primaries, 'bt709' for an
    ordinary HD one); _colorimetry_text reads that tag
    only for a BT.2020 gamut or an HDR transfer,
    _color_primaries_p3_text reads it only for P3 and
    _color_primaries_xyz_text reads it only for XYZ,
    so all of them discard the film primaries a film
    scan master carries, and only a film tag reads
    text ('película'), because BT.709 is the gamut
    every player assumes by default, and a missing,
    empty, BT.709, BT.2020, P3, XYZ or non-string
    value returns '' so the caller keeps its exact
    previous text instead of inventing a gamut (a P3
    source keeps the text _color_primaries_p3_text
    already gives it, and an XYZ source keeps the
    text _color_primaries_xyz_text already gives it).
    """
    if not isinstance(value, str):
        return ''
    if value.strip() == 'film':
        return 'película'
    return ''


def _color_primaries_ntsc_text(value):
    """Display text for a source's NTSC color primaries.

    media.probe returns 'color_primaries' as the ffprobe
    color_primaries of the video stream ('smpte170m' for a
    source with NTSC primaries, 'bt709' for an
    ordinary HD one); _colorimetry_text reads that tag
    only for a BT.2020 gamut or an HDR transfer,
    _color_primaries_p3_text reads it only for P3,
    _color_primaries_xyz_text reads it only for XYZ
    and _color_primaries_film_text reads it only for
    film, so all of them discard the NTSC primaries
    (SMPTE 170M) an analog SD capture or an NTSC
    master carries, and only an NTSC tag reads text
    ('NTSC'), because BT.709 is the gamut every
    player assumes by default, and a missing, empty,
    BT.709, BT.2020, P3, XYZ, film or non-string
    value returns '' so the caller keeps its exact
    previous text instead of inventing a gamut (a P3
    source keeps the text _color_primaries_p3_text
    already gives it, an XYZ source keeps the text
    _color_primaries_xyz_text already gives it, and
    a film source keeps the text
    _color_primaries_film_text already gives it).
    """
    if not isinstance(value, str):
        return ''
    if value.strip() == 'smpte170m':
        return 'NTSC'
    return ''


def _color_primaries_pal_text(value):
    """Display text for a source's PAL color primaries.

    media.probe returns 'color_primaries' as the ffprobe
    color_primaries of the video stream ('bt470bg' for a
    source with PAL primaries, 'bt709' for an
    ordinary HD one); _colorimetry_text reads that tag
    only for a BT.2020 gamut or an HDR transfer,
    _color_primaries_p3_text reads it only for P3,
    _color_primaries_xyz_text reads it only for XYZ,
    _color_primaries_film_text reads it only for
    film and _color_primaries_ntsc_text reads it only
    for NTSC, so all of them discard the PAL primaries
    (BT.470 B/G) a European SD PAL/SECAM capture or a
    PAL master carries, and only a PAL tag reads text
    ('PAL'), because BT.709 is the gamut every
    player assumes by default, and a missing, empty,
    BT.709, BT.2020, P3, XYZ, film, NTSC or non-string
    value returns '' so the caller keeps its exact
    previous text instead of inventing a gamut (a P3
    source keeps the text _color_primaries_p3_text
    already gives it, an XYZ source keeps the text
    _color_primaries_xyz_text already gives it, a
    film source keeps the text
    _color_primaries_film_text already gives it, and
    an NTSC source keeps the text
    _color_primaries_ntsc_text already gives it).
    """
    if not isinstance(value, str):
        return ''
    if value.strip() == 'bt470bg':
        return 'PAL'
    return ''


def _color_primaries_bt470m_text(value):
    """Display text for a source's BT.470 M color primaries.

    media.probe returns 'color_primaries' as the ffprobe
    color_primaries of the video stream ('bt470m' for a
    source with BT.470 M primaries, 'bt709' for an
    ordinary HD one); _colorimetry_text reads that tag
    only for a BT.2020 gamut or an HDR transfer,
    _color_primaries_p3_text reads it only for P3,
    _color_primaries_xyz_text reads it only for XYZ,
    _color_primaries_film_text reads it only for
    film, _color_primaries_ntsc_text reads it only
    for NTSC and _color_primaries_pal_text reads it
    only for PAL, so all of them discard the BT.470 M
    primaries (BT.470 System M) an old US analog
    capture or an archived master tagged with that
    label carries, and only a BT.470 M tag reads text
    ('BT.470 M'), because BT.709 is the gamut every
    player assumes by default, and a missing, empty,
    BT.709, BT.2020, P3, XYZ, film, NTSC, PAL or
    non-string value returns '' so the caller keeps
    its exact previous text instead of inventing a
    gamut (a P3 source keeps the text
    _color_primaries_p3_text already gives it, an XYZ
    source keeps the text _color_primaries_xyz_text
    already gives it, a film source keeps the text
    _color_primaries_film_text already gives it, an
    NTSC source keeps the text
    _color_primaries_ntsc_text already gives it, and
    a PAL source keeps the text
    _color_primaries_pal_text already gives it).
    """
    if not isinstance(value, str):
        return ''
    if value.strip() == 'bt470m':
        return 'BT.470 M'
    return ''


def _color_primaries_smpte240m_text(value):
    """Display text for a source's SMPTE 240M color primaries.

    media.probe returns 'color_primaries' as the ffprobe
    color_primaries of the video stream ('smpte240m' for a
    source with SMPTE 240M primaries, 'bt709' for an
    ordinary HD one); _colorimetry_text reads that tag
    only for a BT.2020 gamut or an HDR transfer,
    _color_primaries_p3_text reads it only for P3,
    _color_primaries_xyz_text reads it only for XYZ,
    _color_primaries_film_text reads it only for
    film, _color_primaries_ntsc_text reads it only
    for NTSC, _color_primaries_pal_text reads it
    only for PAL and
    _color_primaries_bt470m_text reads it only for
    BT.470 M, so all of them discard the SMPTE 240M
    primaries (the primaries of the early HDTV
    standard SMPTE 240M, the 1125-line system modern
    HD descends from) an early HD master or an
    archived transfer tagged with that label
    carries, and only a SMPTE 240M tag reads text
    ('SMPTE 240M'), because BT.709 is the gamut every
    player assumes by default, and a missing, empty,
    BT.709, BT.2020, P3, XYZ, film, NTSC, PAL,
    BT.470 M or non-string value returns '' so the
    caller keeps its exact previous text instead of
    inventing a gamut (a P3 source keeps the text
    _color_primaries_p3_text already gives it, an XYZ
    source keeps the text _color_primaries_xyz_text
    already gives it, a film source keeps the text
    _color_primaries_film_text already gives it, an
    NTSC source keeps the text
    _color_primaries_ntsc_text already gives it, a
    PAL source keeps the text
    _color_primaries_pal_text already gives it, and
    a BT.470 M source keeps the text
    _color_primaries_bt470m_text already gives it).
    """
    if not isinstance(value, str):
        return ''
    if value.strip() == 'smpte240m':
        return 'SMPTE 240M'
    return ''


def _color_primaries_ebu3213_text(value):
    """Display text for a source's EBU Tech 3213 color primaries.

    media.probe returns 'color_primaries' as the ffprobe
    color_primaries of the video stream ('ebu3213' for a
    source with EBU Tech 3213 primaries, 'bt709' for an
    ordinary HD one); _colorimetry_text reads that tag
    only for a BT.2020 gamut or an HDR transfer,
    _color_primaries_p3_text reads it only for P3,
    _color_primaries_xyz_text reads it only for XYZ,
    _color_primaries_film_text reads it only for
    film, _color_primaries_ntsc_text reads it only
    for NTSC, _color_primaries_pal_text reads it
    only for PAL,
    _color_primaries_bt470m_text reads it only for
    BT.470 M and
    _color_primaries_smpte240m_text reads it only
    for SMPTE 240M, so all of them discard the EBU
    Tech 3213 primaries (the primaries of the EBU
    Tech 3213 standard, which ffprobe also reports
    under the alias 'jedec-p22', the same numeric
    value) that classic European broadcasts and
    masters and archived transfers tagged with that
    label carry, and only an EBU 3213 tag reads text
    ('EBU 3213'), because BT.709 is the gamut every
    player assumes by default, and a missing, empty,
    BT.709, BT.2020, P3, XYZ, film, NTSC, PAL,
    BT.470 M, SMPTE 240M or non-string value returns ''
    so the caller keeps its exact previous text
    instead of inventing a gamut (a P3 source keeps
    the text _color_primaries_p3_text already gives
    it, an XYZ source keeps the text
    _color_primaries_xyz_text already gives it, a
    film source keeps the text
    _color_primaries_film_text already gives it, an
    NTSC source keeps the text
    _color_primaries_ntsc_text already gives it, a
    PAL source keeps the text
    _color_primaries_pal_text already gives it, a
    BT.470 M source keeps the text
    _color_primaries_bt470m_text already gives it,
    and a SMPTE 240M source keeps the text
    _color_primaries_smpte240m_text already gives
    it).
    """
    if not isinstance(value, str):
        return ''
    if value.strip() == 'ebu3213':
        return 'EBU 3213'
    return ''


def _color_space_text(value):
    """Display text for a source's color space (matrix).

    media.probe returns 'color_space' as the ffprobe
    color_space of the video stream ('bt2020nc' for the
    non-constant-luminance matrix of a BT.2020 source,
    'bt2020c' for its constant-luminance variant, 'unknown'
    when the file carries no tag); only a BT.2020 matrix
    reads text ('BT.2020 NC', 'BT.2020 C'), because BT.709
    is the matrix every player assumes by default, and a
    missing, empty, unknown or non-string value returns ''
    so the caller keeps its exact previous text instead of
    inventing a color space.
    """
    if not isinstance(value, str):
        return ''
    if value.strip() == 'bt2020nc':
        return 'BT.2020 NC'
    if value.strip() == 'bt2020c':
        return 'BT.2020 C'
    return ''


def _color_space_ictcp_text(value):
    """Display text for a source's ICtCp color space (matrix).

    media.probe returns 'color_space' as the ffprobe
    color_space of the video stream ('ictcp' for the
    constant-intensity matrix of a BT.2100 source, 'bt709'
    for an ordinary HD one, 'unknown' when the file carries
    no tag); _color_space_text reads that tag only for a
    BT.2020 matrix, so it discards the ICtCp matrix a
    BT.2100 / Dolby Vision master carries, and only an
    ICtCp tag reads text ('ICtCp'), because BT.709 is the
    matrix every player assumes by default, and a missing,
    empty, BT.709, BT.2020 or non-string value returns ''
    so the caller keeps its exact previous text instead of
    inventing a color space (a BT.2020 source keeps the
    text _color_space_text already gives it).
    """
    if not isinstance(value, str):
        return ''
    if value.strip() == 'ictcp':
        return 'ICtCp'
    return ''


def _color_space_ycgco_text(value):
    """Display text for a source's YCgCo color space (matrix).

    media.probe returns 'color_space' as the ffprobe
    color_space of the video stream ('smpte2085' for a
    source with a YCgCo matrix, 'bt709' for an ordinary
    HD one); _color_space_text reads that tag only for
    a BT.2020 matrix and _color_space_ictcp_text reads
    it only for ICtCp, so both discard the YCgCo matrix
    (the YCgCo color model of SMPTE ST 2085, the one
    lossless and high-bit-depth studio masters and
    screen-content workflows tagged YCgCo carry), and
    only an 'smpte2085' tag reads text ('YCgCo'),
    because BT.709 is the matrix every player assumes
    by default, and a missing, empty, BT.709, BT.2020,
    ICtCp or non-string value returns '' so the caller
    keeps its exact previous text instead of inventing
    a color space (a BT.2020 source keeps the text
    _color_space_text already gives it and an ICtCp
    source keeps the text _color_space_ictcp_text
    already gives it).
    """
    if not isinstance(value, str):
        return ''
    if value.strip() == 'smpte2085':
        return 'YCgCo'
    return ''


def _color_space_bt601_text(value):
    """Display text for a source's BT.601 color space (matrix).

    media.probe returns 'color_space' as the ffprobe
    color_space of the video stream ('smpte170m' for a
    source with a BT.601 matrix, 'bt709' for an ordinary
    HD one); _color_space_text reads that tag only for
    a BT.2020 matrix, _color_space_ictcp_text reads it
    only for ICtCp and _color_space_ycgco_text reads it
    only for YCgCo, so all three discard the BT.601
    matrix (the SMPTE 170M matrix of BT.601 standard-
    definition sources, the one SD captures, DVD-era
    masters and legacy broadcast material tagged
    BT.601 carry), and only an 'smpte170m' tag reads
    text ('BT.601'), because BT.709 is the matrix every
    player assumes by default, and a missing, empty,
    BT.709, BT.2020, ICtCp, YCgCo or non-string value
    returns '' so the caller keeps its exact previous
    text instead of inventing a color space (a BT.2020
    source keeps the text _color_space_text already
    gives it, an ICtCp source keeps the text
    _color_space_ictcp_text already gives it and a
    YCgCo source keeps the text
    _color_space_ycgco_text already gives it).
    """
    if not isinstance(value, str):
        return ''
    if value.strip() == 'smpte170m':
        return 'BT.601'
    return ''


def _color_space_smpte240m_text(value):
    """Display text for a source's SMPTE 240M color space (matrix).

    media.probe returns 'color_space' as the ffprobe
    color_space of the video stream ('smpte240m' for a
    source with a SMPTE 240M matrix, 'bt709' for an
    ordinary HD one); _color_space_text reads that tag
    only for a BT.2020 matrix, _color_space_ictcp_text
    reads it only for ICtCp, _color_space_ycgco_text
    reads it only for YCgCo and
    _color_space_bt601_text reads it only for BT.601,
    so all four discard the SMPTE 240M matrix (the
    matrix coefficients of SMPTE ST 240M, the early
    HDTV standard, the 1125-line system modern HD
    descends from, that early HD masters and archived
    transfers tagged with that label carry), and only
    a 'smpte240m' tag reads text ('SMPTE 240M'),
    because BT.709 is the matrix every player assumes
    by default, and a missing, empty, BT.709, BT.2020,
    ICtCp, YCgCo, BT.601 or non-string value returns ''
    so the caller keeps its exact previous text instead
    of inventing a color space (a BT.2020 source keeps
    the text _color_space_text already gives it, an
    ICtCp source keeps the text
    _color_space_ictcp_text already gives it, a YCgCo
    source keeps the text _color_space_ycgco_text
    already gives it and a BT.601 source keeps the
    text _color_space_bt601_text already gives it).
    This helper reads the matrix tag only: the SMPTE
    240M primaries are a separate tag with their own
    helper (_color_primaries_smpte240m_text).
    """
    if not isinstance(value, str):
        return ''
    if value.strip() == 'smpte240m':
        return 'SMPTE 240M'
    return ''


def _color_space_fcc_text(value):
    """Display text for a source's FCC color space (matrix).

    media.probe returns 'color_space' as the ffprobe
    color_space of the video stream ('fcc' for a
    source with an FCC matrix, 'bt709' for an
    ordinary HD one); _color_space_text reads that tag
    only for a BT.2020 matrix, _color_space_ictcp_text
    reads it only for ICtCp, _color_space_ycgco_text
    reads it only for YCgCo, _color_space_bt601_text
    reads it only for BT.601 and
    _color_space_smpte240m_text reads it only for
    SMPTE 240M, so all five discard the FCC matrix
    (the matrix coefficients of the FCC 73.682
    primaries, the 1953 NTSC broadcast standard of
    the United States Federal Communications
    Commission, that early color television masters
    and archived broadcast transfers tagged with
    that label carry), and only an 'fcc' tag reads
    text ('FCC'), because BT.709 is the matrix every
    player assumes by default, and a missing, empty,
    BT.709, BT.2020, ICtCp, YCgCo, BT.601, SMPTE 240M
    or non-string value returns '' so the caller
    keeps its exact previous text instead of
    inventing a color space (a BT.2020 source keeps
    the text _color_space_text already gives it, an
    ICtCp source keeps the text
    _color_space_ictcp_text already gives it, a YCgCo
    source keeps the text _color_space_ycgco_text
    already gives it, a BT.601 source keeps the
    text _color_space_bt601_text already gives it
    and a SMPTE 240M source keeps the text
    _color_space_smpte240m_text already gives it).
    """
    if not isinstance(value, str):
        return ''
    if value.strip() == 'fcc':
        return 'FCC'
    return ''


def _color_space_bt470bg_text(value):
    """Display text for a source's BT.470 BG color space (matrix).

    media.probe returns 'color_space' as the ffprobe
    color_space of the video stream ('bt470bg' for a
    source with a BT.470 BG matrix, 'bt709' for an
    ordinary HD one); _color_space_text reads that tag
    only for a BT.2020 matrix, _color_space_ictcp_text
    reads it only for ICtCp, _color_space_ycgco_text
    reads it only for YCgCo, _color_space_bt601_text
    reads it only for BT.601,
    _color_space_smpte240m_text reads it only for
    SMPTE 240M and _color_space_fcc_text reads it only
    for FCC, so all six discard the BT.470 BG matrix
    (the matrix coefficients of BT.470 System B/G, the
    PAL/SECAM standard-definition broadcast system,
    that PAL/SECAM SD masters, European broadcast
    archives and legacy transfers tagged with that
    label carry), and only a 'bt470bg' tag reads text
    ('BT.470 BG'), because BT.709 is the matrix every
    player assumes by default, and a missing, empty,
    BT.709, BT.2020, ICtCp, YCgCo, BT.601, SMPTE 240M,
    FCC or non-string value returns '' so the caller
    keeps its exact previous text instead of inventing
    a color space (a BT.2020 source keeps the text
    _color_space_text already gives it, an ICtCp source
    keeps the text _color_space_ictcp_text already
    gives it, a YCgCo source keeps the text
    _color_space_ycgco_text already gives it, a BT.601
    source keeps the text _color_space_bt601_text
    already gives it, a SMPTE 240M source keeps the
    text _color_space_smpte240m_text already gives it
    and an FCC source keeps the text
    _color_space_fcc_text already gives it).
    """
    if not isinstance(value, str):
        return ''
    if value.strip() == 'bt470bg':
        return 'BT.470 BG'
    return ''


def _color_space_chroma_derived_nc_text(value):
    """Display text for a source's chroma-derived NC color space.

    media.probe returns 'color_space' as the ffprobe
    color_space of the video stream ('chroma-derived-nc'
    for a source whose matrix was derived from its own
    chroma primaries with non-constant luminance,
    'bt709' for an ordinary HD one); _color_space_text
    reads that tag only for a BT.2020 matrix,
    _color_space_ictcp_text reads it only for ICtCp,
    _color_space_ycgco_text reads it only for YCgCo,
    _color_space_bt601_text reads it only for BT.601,
    _color_space_smpte240m_text reads it only for
    SMPTE 240M, _color_space_fcc_text reads it only
    for FCC and _color_space_bt470bg_text reads it
    only for BT.470 BG, so all seven discard the
    chroma-derived NC matrix (the matrix an encoder
    derives from the source's tagged RGB primaries
    instead of a named standard matrix, that files
    re-encoded from RGB masters without a standard
    matrix tag carry), and only a 'chroma-derived-nc'
    tag reads text ('Chroma-Derived NC'), because
    BT.709 is the matrix every player assumes by
    default, and a missing, empty, BT.709, BT.2020,
    ICtCp, YCgCo, BT.601, SMPTE 240M, FCC, BT.470 BG
    or non-string value returns '' so the caller
    keeps its exact previous text instead of
    inventing a color space (a BT.2020 source keeps
    the text _color_space_text already gives it, an
    ICtCp source keeps the text
    _color_space_ictcp_text already gives it, a
    YCgCo source keeps the text
    _color_space_ycgco_text already gives it, a
    BT.601 source keeps the text
    _color_space_bt601_text already gives it, a
    SMPTE 240M source keeps the text
    _color_space_smpte240m_text already gives it, an
    FCC source keeps the text _color_space_fcc_text
    already gives it and a BT.470 BG source keeps
    the text _color_space_bt470bg_text already
    gives it).
    """
    if not isinstance(value, str):
        return ''
    if value.strip() == 'chroma-derived-nc':
        return 'Chroma-Derived NC'
    return ''


def _color_space_chroma_derived_c_text(value):
    """Display text for a source's chroma-derived C color space.

    media.probe returns 'color_space' as the ffprobe
    color_space of the video stream ('chroma-derived-c'
    for a source whose matrix was derived from its own
    chroma primaries with constant luminance, 'bt709'
    for an ordinary HD one); _color_space_text reads
    that tag only for a BT.2020 matrix,
    _color_space_ictcp_text reads it only for ICtCp,
    _color_space_ycgco_text reads it only for YCgCo,
    _color_space_bt601_text reads it only for BT.601,
    _color_space_smpte240m_text reads it only for
    SMPTE 240M, _color_space_fcc_text reads it only
    for FCC, _color_space_bt470bg_text reads it only
    for BT.470 BG and
    _color_space_chroma_derived_nc_text reads it only
    for the chroma-derived NC matrix, so all eight
    discard the chroma-derived C matrix (the matrix
    an encoder derives from the source's tagged RGB
    primaries with constant luminance instead of a
    named standard matrix), and only a
    'chroma-derived-c' tag reads text
    ('Chroma-Derived C'), because BT.709 is the matrix
    every player assumes by default, and a missing,
    empty, BT.709, BT.2020, ICtCp, YCgCo, BT.601,
    SMPTE 240M, FCC, BT.470 BG, chroma-derived NC or
    non-string value returns '' so the caller keeps
    its exact previous text instead of inventing a
    color space (a BT.2020 source keeps the text
    _color_space_text already gives it, an ICtCp
    source keeps the text _color_space_ictcp_text
    already gives it, a YCgCo source keeps the text
    _color_space_ycgco_text already gives it, a
    BT.601 source keeps the text
    _color_space_bt601_text already gives it, a
    SMPTE 240M source keeps the text
    _color_space_smpte240m_text already gives it, an
    FCC source keeps the text _color_space_fcc_text
    already gives it, a BT.470 BG source keeps the
    text _color_space_bt470bg_text already gives it
    and a chroma-derived NC source keeps the text
    _color_space_chroma_derived_nc_text already
    gives it).
    """
    if not isinstance(value, str):
        return ''
    if value.strip() == 'chroma-derived-c':
        return 'Chroma-Derived C'
    return ''


def _color_space_gbr_text(value):
    """Display text for a source's GBR color space (matrix).

    media.probe returns 'color_space' as the ffprobe
    color_space of the video stream ('gbr' for a source
    whose samples are stored in green-blue-red order
    under the identity matrix -- the tag ffprobe reports
    for the 'rgb' color space an encoder is asked for --,
    'bt709' for an ordinary HD one); _color_space_text
    reads that tag only for a BT.2020 matrix,
    _color_space_ictcp_text reads it only for ICtCp,
    _color_space_ycgco_text reads it only for YCgCo,
    _color_space_bt601_text reads it only for BT.601,
    _color_space_smpte240m_text reads it only for
    SMPTE 240M, _color_space_fcc_text reads it only
    for FCC, _color_space_bt470bg_text reads it only
    for BT.470 BG, _color_space_chroma_derived_nc_text
    reads it only for the chroma-derived NC matrix and
    _color_space_chroma_derived_c_text reads it only
    for the chroma-derived C matrix, so all nine discard
    the GBR matrix (no YUV conversion at all: the coded
    samples are the RGB components themselves, carried
    in GBR order), and only a 'gbr' tag reads text
    ('GBR'), because BT.709 is the matrix every player
    assumes by default, and a missing, empty, BT.709,
    BT.2020, ICtCp, YCgCo, BT.601, SMPTE 240M, FCC,
    BT.470 BG, chroma-derived NC, chroma-derived C or
    non-string value returns '' so the caller keeps
    its exact previous text instead of inventing a
    color space (a BT.2020 source keeps the text
    _color_space_text already gives it, an ICtCp
    source keeps the text _color_space_ictcp_text
    already gives it, a YCgCo source keeps the text
    _color_space_ycgco_text already gives it, a
    BT.601 source keeps the text
    _color_space_bt601_text already gives it, a
    SMPTE 240M source keeps the text
    _color_space_smpte240m_text already gives it, an
    FCC source keeps the text _color_space_fcc_text
    already gives it, a BT.470 BG source keeps the
    text _color_space_bt470bg_text already gives it,
    a chroma-derived NC source keeps the text
    _color_space_chroma_derived_nc_text already
    gives it and a chroma-derived C source keeps the
    text _color_space_chroma_derived_c_text already
    gives it).
    """
    if not isinstance(value, str):
        return ''
    if value.strip() == 'gbr':
        return 'GBR'
    return ''


def _pix_fmt_text(value):
    """Display text for a source's pixel format bit depth.

    media.probe returns 'pix_fmt' as the ffprobe pix_fmt of
    the video stream ('yuv420p10le' for a 10-bit source,
    'yuv420p' for an 8-bit one); only a depth over 8 bits
    per component reads text ('10 bits', '12 bits',
    '16 bits'), because 8 bits is the depth every player
    assumes by default, and a missing, empty, 8-bit or
    non-string value returns '' so the caller keeps its
    exact previous text instead of inventing a depth. The
    depth is read from the format name itself: a 'pNN'
    planar tag ('yuv420p10le') or an 'NNle' / 'NNbe'
    packed tag ('gray10le', 'p010le').
    """
    if not isinstance(value, str):
        return ''
    fmt = value.strip()
    for depth in (16, 14, 12, 10, 9):
        if (f'p{depth}' in fmt or f'{depth}le' in fmt
                or f'{depth}be' in fmt):
            return f'{depth} bits'
    return ''


def _field_order_text(value):
    """Display text for a source's field order (scan type).

    media.probe returns 'field_order' as the ffprobe
    field_order of the video stream ('tb' for a
    top-field-first interlaced source, 'progressive' for a
    progressive one, 'unknown' when the file carries no
    tag); only an interlaced order reads text
    ('entrelazado'), because progressive is the scan every
    player assumes by default, and a missing, empty,
    progressive, unknown or non-string value returns ''
    so the caller keeps its exact previous text instead
    of inventing a scan type. The interlaced orders are
    the four field-coded values ffprobe reports: 'tt'
    (top coded first, top displayed first), 'tb' (top
    coded first, bottom displayed first), 'bt' and 'bb'.
    """
    if not isinstance(value, str):
        return ''
    if value.strip() in ('tt', 'tb', 'bt', 'bb'):
        return 'entrelazado'
    return ''


def _field_order_bottom_text(value):
    """Display text for a source's bottom-field-first scan.

    media.probe returns 'field_order' as the ffprobe
    field_order of the video stream ('bt' for a
    top-coded-first / bottom-displayed-first source,
    'tb' for a top-field-first one, 'progressive' for
    a progressive one); _field_order_text reads that
    tag only for an interlaced scan and names every
    interlaced order the same ('entrelazado'), so it
    discards which field is displayed first, and only
    a bottom-field-first order reads text
    ('campo inferior primero'), because field
    dominance decides how a deinterlacer must weave
    the fields (the wrong dominance swaps the fields
    and the motion judders), top-field-first is the
    dominance broadcast interlaced footage normally
    carries, and a missing, empty, progressive,
    unknown, top-first or non-string value returns ''
    so the caller keeps its exact previous text
    instead of inventing a dominance. The
    bottom-displayed-first orders are the two
    field-coded values ffprobe reports for it: 'bt'
    (top coded first, bottom displayed first) and
    'bb' (bottom coded first, bottom displayed
    first).
    """
    if not isinstance(value, str):
        return ''
    if value.strip() in ('bt', 'bb'):
        return 'campo inferior primero'
    return ''


def _pix_fmt_alpha_text(value):
    """Display text for a source's pixel format alpha plane.

    media.probe returns 'pix_fmt' as the ffprobe pix_fmt of
    the video stream ('yuva420p' for a source whose coded
    frames carry an alpha plane, 'yuv420p' for an opaque
    one); _pix_fmt_text reads only the depth out of that
    name and discards the alpha component, so only an
    alpha-carrying format reads text ('con alfa'), because
    opaque is the transparency every player assumes by
    default, and a missing, empty, opaque or non-string
    value returns '' so the caller keeps its exact
    previous text instead of inventing transparency. The
    alpha formats are the names whose alpha plane is part
    of the format name itself: the 'yuva' planar family,
    the 'ya' gray-plus-alpha family, the 'gbrap' planar
    family, 'ayuv', and the packed 'rgba' / 'bgra' /
    'argb' / 'abgr' family in 8 or 16 bits per component.
    """
    if not isinstance(value, str):
        return ''
    fmt = value.strip().lower()
    if (fmt.startswith(('yuva', 'gbrap', 'ayuv', 'ya'))
            or fmt in ('rgba', 'bgra', 'argb', 'abgr',
                       'rgba64le', 'rgba64be',
                       'bgra64le', 'bgra64be')):
        return 'con alfa'
    return ''


def _pix_fmt_chroma_text(value):
    """Display text for a source's pixel format chroma subsampling.

    media.probe returns 'pix_fmt' as the ffprobe pix_fmt of
    the video stream ('yuv422p' for a 4:2:2 source, 'yuv444p'
    for a 4:4:4 one, 'yuv420p' for a 4:2:0 one);
    _pix_fmt_text reads only the depth out of that name and
    _pix_fmt_alpha_text only its alpha component, so both
    discard the chroma subsampling the middle digits carry,
    and only a subsampling richer than 4:2:0 reads text
    ('4:2:2', '4:4:4'), because 4:2:0 is the subsampling
    every player assumes by default, and a missing, empty,
    4:2:0 or non-string value returns '' so the caller keeps
    its exact previous text instead of inventing a
    subsampling. The subsampling is read from the format
    name itself: the '422' / '444' infix of the 'yuv',
    'yuvj' (full-range) and 'yuva' (alpha-carrying) planar
    families.
    """
    if not isinstance(value, str):
        return ''
    fmt = value.strip().lower()
    if fmt.startswith(('yuv444', 'yuvj444', 'yuva444')):
        return '4:4:4'
    if fmt.startswith(('yuv422', 'yuvj422', 'yuva422')):
        return '4:2:2'
    return ''


def _pix_fmt_chroma411_text(value):
    """Display text for a source's 4:1:1 chroma subsampling.

    media.probe returns 'pix_fmt' as the ffprobe pix_fmt of
    the video stream ('yuv411p' for a 4:1:1 source, 'yuv420p'
    for a 4:2:0 one); _pix_fmt_chroma_text reads only a
    subsampling richer than 4:2:0 out of that name and
    discards the 4:1:1 subsampling the middle digits carry,
    so only a 4:1:1 format reads text ('4:1:1'), because
    4:1:1 (the DV NTSC sampling, with a quarter of the
    horizontal chroma resolution of 4:2:0) is not the
    subsampling every player assumes by default, and a
    missing, empty, 4:2:0, richer or non-string value
    returns '' so the caller keeps its exact previous text
    instead of inventing a subsampling. The subsampling is
    read from the format name itself: the '411' infix of
    the 'yuv', 'yuvj' (full-range) and 'yuva'
    (alpha-carrying) planar families.
    """
    if not isinstance(value, str):
        return ''
    fmt = value.strip().lower()
    if fmt.startswith(('yuv411', 'yuvj411', 'yuva411')):
        return '4:1:1'
    return ''


def _pix_fmt_chroma440_text(value):
    """Display text for a source's 4:4:0 chroma subsampling.

    media.probe returns 'pix_fmt' as the ffprobe pix_fmt of
    the video stream ('yuv440p' for a 4:4:0 source, 'yuv420p'
    for a 4:2:0 one); _pix_fmt_chroma_text reads only a
    subsampling richer than 4:2:0 out of that name in both
    axes at once and discards the 4:4:0 subsampling the
    middle digits carry (full horizontal chroma resolution
    with the vertical chroma resolution halved), so only a
    4:4:0 format reads text ('4:4:0'), because 4:4:0 (the
    sampling of JPEG-style still sequences and some
    intermediate codecs) is not the subsampling every
    player assumes by default, and a missing, empty, 4:2:0,
    richer or non-string value returns '' so the caller
    keeps its exact previous text instead of inventing a
    subsampling. The subsampling is read from the format
    name itself: the '440' infix of the 'yuv' and 'yuvj'
    (full-range) planar families (FFmpeg defines no
    'yuva440' alpha family).
    """
    if not isinstance(value, str):
        return ''
    fmt = value.strip().lower()
    if fmt.startswith(('yuv440', 'yuvj440')):
        return '4:4:0'
    return ''


def _pix_fmt_chroma410_text(value):
    """Display text for a source's 4:1:0 chroma subsampling.

    media.probe returns 'pix_fmt' as the ffprobe pix_fmt of
    the video stream ('yuv410p' for a 4:1:0 source, 'yuv420p'
    for a 4:2:0 one); _pix_fmt_chroma_text reads only a
    subsampling richer than 4:2:0 out of that name and the
    4:1:1 and 4:4:0 helpers read only their own infix, so
    all of them discard the 4:1:0 subsampling the middle
    digits carry (a quarter of the chroma resolution of
    4:2:0 in each axis), so only a 4:1:0 format reads text
    ('4:1:0'), because 4:1:0 is not the subsampling every
    player assumes by default, and a missing, empty, 4:2:0,
    richer or non-string value returns '' so the caller
    keeps its exact previous text instead of inventing a
    subsampling. The subsampling is read from the format
    name itself: the '410' infix of the 'yuv' planar
    family (FFmpeg defines no 'yuvj410' or 'yuva410'
    family).
    """
    if not isinstance(value, str):
        return ''
    fmt = value.strip().lower()
    if fmt.startswith('yuv410'):
        return '4:1:0'
    return ''


def _pix_fmt_gray_text(value):
    """Display text for a source's monochrome (gray) format.

    media.probe returns 'pix_fmt' as the ffprobe pix_fmt of
    the video stream ('gray' for a monochrome source,
    'yuv420p' for a color one); _pix_fmt_text reads only
    the depth out of that name, _pix_fmt_alpha_text only
    its alpha component and the chroma helpers only the
    subsampling digits, so all of them discard that a
    gray format carries no chroma plane at all, and only
    a monochrome format reads text ('monocromo'), because
    color is what every player assumes by default, and a
    missing, empty, color or non-string value returns ''
    so the caller keeps its exact previous text instead
    of inventing a color claim. The family is read from
    the format name itself: the 'gray' family (gray,
    gray9/10/12/14/16 in either endianness, grayf32) and
    the 1-bit 'monow' / 'monob' formats. The gray-plus-
    alpha 'ya' family is not included: its alpha plane is
    already named by _pix_fmt_alpha_text.
    """
    if not isinstance(value, str):
        return ''
    fmt = value.strip().lower()
    if fmt.startswith('gray') or fmt in ('monow', 'monob'):
        return 'monocromo'
    return ''


def _pix_fmt_rgb_text(value):
    """Display text for a source's RGB pixel format.

    media.probe returns 'pix_fmt' as the ffprobe pix_fmt of
    the video stream ('rgb24' for an RGB source, 'yuv420p'
    for a YUV one); _pix_fmt_text reads only the depth out
    of that name, _pix_fmt_alpha_text only its alpha
    component, the chroma helpers only the subsampling
    digits of a YUV name and _pix_fmt_gray_text only the
    gray family, so all of them discard that an RGB format
    stores its components as red, green and blue samples
    with no YUV conversion or chroma subsampling at all,
    and only an RGB format reads text ('RGB'), because
    YUV is the component model every player assumes by
    default, and a missing, empty, YUV, gray or non-string
    value returns '' so the caller keeps its exact
    previous text instead of inventing a component model.
    The family is read from the format name itself: the
    packed 'rgb' / 'bgr' families (rgb24, bgr0, rgb48,
    rgba and bgra among them, whose alpha plane is still
    named by _pix_fmt_alpha_text), the planar 'gbr'
    families (gbrp and gbrap in every depth), the packed
    'argb' / 'abgr' formats and the 'x2rgb10' family.
    """
    if not isinstance(value, str):
        return ''
    fmt = value.strip().lower()
    if (fmt.startswith(('rgb', 'bgr', 'gbr'))
            or fmt in ('argb', 'abgr')
            or fmt.startswith('x2rgb10')):
        return 'RGB'
    return ''


def _composition_text(value):
    """Display text for a project's output framing (composition).

    project.json 'composition' selects the engine's fit_filter mode:
    'fit' (the default, also when the key is absent) scales down and
    pads with black bars, 'crop' scales up and crops to fill the
    frame. Only 'crop' -- the non-default framing -- reads text
    ('recorte'); 'fit' and any other value return '' so the caller
    keeps its exact previous text (an unknown value is still
    rejected later by the engine's own plan validation, as before).
    """
    if value == 'crop':
        return 'recorte'
    return ''


def _watermark_text(value):
    """Display text for a project's watermark file presence.

    project.json 'watermark_file' already flows through save() and
    the plan into export_plan, which overlays the image at the
    top-right of every rendered frame (scaled to 12% of the frame
    height). A non-empty path string reads 'marca de agua'; an
    absent key, None, an empty string or a non-string value returns
    '' so the caller keeps its exact previous text instead of
    inventing a watermark (an incompatible file is still rejected
    later by the engine's own export validation, as before).
    """
    if isinstance(value, str) and value.strip():
        return 'marca de agua'
    return ''


def _narration_text(value):
    """Display text for a project's narration file presence.

    project.json 'narration_file' already flows through save() and
    the plan into export_plan, which mixes the voice at volume 1.0
    over the source audio lowered to 0.40. A non-empty path string
    reads 'narración'; an absent key, None, an empty string or a
    non-string value returns '' so the caller keeps its exact
    previous text instead of inventing a narration (an incompatible
    file is still rejected later by the engine's own export
    validation, as before).
    """
    if isinstance(value, str) and value.strip():
        return 'narración'
    return ''


def _subtitles_text(value):
    """Display text for a project's subtitle file presence.

    project.json 'subtitle_file' already flows through save() into
    the timeline and the phase-2 plan, whose mapped subtitles
    export_plan burns into every rendered frame. A non-empty path
    string reads 'subtítulos'; an absent key, None, an empty string
    or a non-string value returns '' so the caller keeps its exact
    previous text instead of inventing subtitles (a missing file
    still yields no subtitles in the plan, as before).
    """
    if isinstance(value, str) and value.strip():
        return 'subtítulos'
    return ''


def _caption_style_text(value):
    """Display text for a document's animated caption style.

    StudioDocument.caption_style already flows through save()
    into the timeline and the phase-2 plan, and export_plan burns
    a non-classic style as an animated ASS (karaoke word timing /
    punch scale-in) instead of a plain SRT. 'karaoke' and 'punch'
    read as themselves; 'classic' (the default), an unknown or a
    non-string value returns '' so the caller keeps its exact
    previous text instead of inventing a style.
    """
    if isinstance(value, str) and value in ('karaoke', 'punch'):
        return value
    return ''


def _cut_style_text(value):
    """Display text for a document's cut style (transition).

    StudioDocument.cut_style already flows through save() into
    the timeline and the phase-2 plan, and export_plan renders
    it for real: 'crossfade' blends each join over
    transition_seconds (and shortens the total by that much per
    join, only with more than one clip) and 'fade' fades every
    clip in and out. 'crossfade' and 'fade' read as themselves;
    'hard' (the default), an unknown or a non-string value
    returns '' so the caller keeps its exact previous text
    instead of inventing a transition.
    """
    if isinstance(value, str) and value in ('crossfade', 'fade'):
        return value
    return ''


def _effects_text(values):
    """Display text for a document's uniform clip effect.

    Each clip's effect already flows through save() into the
    timeline and the phase-2 plan as clip_effects, and
    export_plan renders every clip with its own EFFECTS filter
    (falling back to the project effect only when a plan carries
    no per-clip list, which a saved timeline always does). Only
    a uniform non-default effect describes the whole render: a
    non-empty list whose clips all share one effect that is a
    real EFFECTS key other than 'clean' (the default) reads as
    that effect; a mixed list, an all-'clean' list, an unknown
    or non-string effect, an empty list or a non-iterable value
    returns '' so the caller keeps its exact previous text
    instead of inventing one effect for the whole render (the
    clip info already names each clip's own effect).
    """
    try:
        effects = list(values)
    except TypeError:
        return ''
    if not effects:
        return ''
    first = effects[0]
    if not isinstance(first, str) or first == 'clean':
        return ''
    if first not in EFFECTS:
        return ''
    if any(effect != first for effect in effects):
        return ''
    return first


def _zoom_text(values):
    """Display text for a document's uniform clip zoom.

    Each clip's zoom already flows through save() into the
    timeline and the phase-2 plan as clip_zooms, and export_plan
    crops and rescales every clip whose zoom is over 1.001 (the
    same threshold the clip info uses to name a zoom). Only a
    uniform zoom over that threshold describes the whole render:
    a non-empty list whose clips all share one finite, numeric
    (non-bool) zoom in the validated range (1.001, 1.6] reads as
    that zoom with two decimals; a mixed list, an all-1.0 list, a
    zoom at or under the render threshold, an out-of-range,
    non-finite or non-numeric zoom, an empty list or a
    non-iterable value returns '' so the caller keeps its exact
    previous text instead of inventing one zoom for the whole
    render (the clip info already names each clip's own zoom).
    """
    try:
        zooms = list(values)
    except TypeError:
        return ''
    if not zooms:
        return ''
    first = zooms[0]
    if isinstance(first, bool) or not isinstance(first, (int, float)):
        return ''
    import math
    if not math.isfinite(first) or not 1.001 < float(first) <= 1.6:
        return ''
    if any(zoom != first for zoom in zooms):
        return ''
    return f'{float(first):.2f}'


def _layers_text(layers):
    """Display text for a document's composition layers (V2/A3).

    StudioDocument.layers already flows through save() into the
    timeline and the phase-2 plan, validate_layers gates it in
    both, and export_plan composes it for real (compose_layers:
    each V2 image is overlaid on the frames in its span and each
    A3 music track is mixed into the audio). Only layers that
    are really there describe the render: a dict whose 'images'
    list is non-empty reads 'V2: n' and whose 'audio' list is
    non-empty reads 'A3: m', joined when both are present; a
    non-dict value, a missing key or a non-list entry counts as
    no layers of that kind, and no layers at all returns '' so
    the caller keeps its exact previous text instead of
    inventing layers (the layer list already names each layer).
    """
    if not isinstance(layers, dict):
        return ''
    parts = []
    images = layers.get('images')
    if isinstance(images, (list, tuple)) and images:
        parts.append(f'V2: {len(images)}')
    audio = layers.get('audio')
    if isinstance(audio, (list, tuple)) and audio:
        parts.append(f'A3: {len(audio)}')
    return ' · '.join(parts)


def _envelope(source, limit_seconds=240, buckets=1100):
    """Actual audio peaks decoded through FFmpeg (bounded memory and CPU)."""
    try:
        return audio_peaks(source, duration=limit_seconds, buckets=buckets)
    except Exception:
        return []


class WaveformWorker(QThread):
    finished_wave = Signal(object)

    def __init__(self, source):
        super().__init__()
        self.source = source

    def run(self):
        try:
            data = _envelope(self.source)
        except Exception:
            data = []
        self.finished_wave.emit(data)


class LayerWaveformWorker(QThread):
    finished_layer = Signal(int, object)

    def __init__(self, index, layer):
        super().__init__()
        self.index = int(index)
        self.layer = dict(layer)

    def run(self):
        try:
            data = peaks_for_layer_stereo(self.layer)
        except Exception:
            data = []
        self.finished_layer.emit(self.index, data)


class LayerMeterWorker(QThread):
    finished_meter = Signal(int, object)

    def __init__(self, index, layer):
        super().__init__()
        self.index = int(index)
        self.layer = dict(layer)

    def run(self):
        try:
            data = levels_for_layer(self.layer)
        except Exception:
            data = []
        self.finished_meter.emit(self.index, data)


class ExportWorker(QThread):
    completed = Signal(str)
    failed = Signal(str)

    def __init__(self, folder, overwrite=False):
        super().__init__()
        self.folder = folder
        self.overwrite = overwrite

    def run(self):
        try:
            apply_timeline(self.folder, overwrite=True)
            output = export_plan(self.folder, overwrite=self.overwrite)
            self.completed.emit(str(output))
        except Exception as exc:
            self.failed.emit(str(exc))


class MotionWorker(QThread):
    completed = Signal(str)
    failed = Signal(str)

    def __init__(self, specification, output, overwrite=False):
        super().__init__()
        self.specification = specification
        self.output = output
        self.overwrite = overwrite

    def run(self):
        try:
            path=render_motion(self.specification,self.output,overwrite=self.overwrite)
            self.completed.emit(str(path))
        except Exception as exc:
            self.failed.emit(str(exc))


class TimelineCanvas(QGraphicsView):
    clip_picked = Signal(int)
    layer_picked = Signal(str,int)
    seek_requested = Signal(float)

    HEAD = 138
    RULER = 35
    ROW = 57

    def __init__(self, parent=None):
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setStyleSheet('QGraphicsView { background: #101725; border: 1px solid #293448; }')
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.pixels_per_second = 48.0
        self.document = None
        self.waveform = []
        self.layer_waveforms = {}
        self.layer_meters = {}
        self.thumbnail = None
        self.selected_index = -1
        self.playhead = 0.0
        self.track_names = ['V3  Efectos (pendiente)', 'V2  Imágenes reales',
                            'V1  Montaje', 'A1  Audio original', 'A2  Voz (pendiente)',
                            'A3  Música real']
        self.redraw()

    def set_document(self, document):
        self.document = document
        self.selected_index = 0
        self.playhead = 0
        self.waveform = []
        self.layer_waveforms = {}
        self.layer_meters = {}
        self.redraw()

    def set_waveform(self, data):
        self.waveform = data
        self.redraw()

    def set_layer_waveform(self, index, data):
        self.layer_waveforms[int(index)] = list(data or [])
        self.redraw()

    def drop_layer_waveform(self, index):
        shifted = {}
        for key, value in self.layer_waveforms.items():
            if key < index:
                shifted[key] = value
            elif key > index:
                shifted[key - 1] = value
        self.layer_waveforms = shifted
        self.redraw()

    def set_layer_meter(self, index, data):
        self.layer_meters[int(index)] = list(data or [])
        self.redraw()

    def drop_layer_meter(self, index):
        shifted = {}
        for key, value in self.layer_meters.items():
            if key < index:
                shifted[key] = value
            elif key > index:
                shifted[key - 1] = value
        self.layer_meters = shifted
        self.redraw()

    def set_scale(self, value):
        self.pixels_per_second = max(10, min(180, float(value)))
        self.redraw()

    def set_playhead(self, seconds):
        self.playhead = max(0.0, float(seconds))
        if self._playline:
            self._playline.setLine(self.HEAD + self.playhead * self.pixels_per_second,
                                   0, self.HEAD + self.playhead * self.pixels_per_second,
                                   self.RULER + self.ROW * len(self.track_names))

    def _t(self, text, x, y, color='#CBD7EA', size=10, bold=False):
        item = QGraphicsSimpleTextItem(text)
        font = QFont('Segoe UI', size)
        font.setBold(bold)
        item.setFont(font)
        item.setBrush(QBrush(QColor(color)))
        item.setPos(x, y)
        self._scene.addItem(item)
        return item

    def redraw(self):
        scene = self._scene
        scene.clear()
        self._playline = None
        length = self.document.output_duration if self.document else 50
        width = max(1250.0, self.HEAD + (length + 4) * self.pixels_per_second)
        height = self.RULER + self.ROW * len(self.track_names)
        scene.setSceneRect(0, 0, width, height)
        scene.addRect(0, 0, width, self.RULER, QPen(Qt.PenStyle.NoPen), QBrush(QColor('#151F30')))
        step = 1 if self.pixels_per_second >= 100 else (5 if self.pixels_per_second > 25 else 10)
        for t in range(0, int(length)+int(5*step), step):
            x = self.HEAD + t*self.pixels_per_second
            scene.addLine(x, 18, x, height, QPen(QColor('#263449'), 1, Qt.PenStyle.DotLine))
            self._t(f'{t//60:02}:{t%60:02}', x+3, 3, '#96A8C2', 9)
        for i, name in enumerate(self.track_names):
            y = self.RULER + i*self.ROW
            tint = '#141E2C' if i%2 == 0 else '#101825'
            scene.addRect(0, y, width, self.ROW, QPen(QColor('#283449'), 1), QBrush(QColor(tint)))
            scene.addRect(0, y, self.HEAD, self.ROW, QPen(QColor('#283449')), QBrush(QColor('#1A2636')))
            active = i in (1,2,3,5)
            self._t(name, 12, y+16, '#E7EFFC' if active else '#64758E', 9, active)
        if self.document:
            current = 0.0
            for index, clip in enumerate(self.document.clips):
                duration = clip.duration
                x = self.HEAD + current * self.pixels_per_second
                w = max(2.0, duration * self.pixels_per_second - 2)
                y = self.RULER + 2 * self.ROW + 6
                selected = index == self.selected_index
                fill = QColor('#236C8C' if not selected else '#2BB7BB')
                box = QGraphicsRectItem(0, 0, w, self.ROW-13)
                box.setPos(x, y)
                box.setFlag(QGraphicsRectItem.GraphicsItemFlag.ItemClipsChildrenToShape, True)
                box.setBrush(QBrush(fill))
                box.setPen(QPen(QColor('#8EEFE2' if selected else '#4FA6D3'), 2 if selected else 1))
                box.setFlag(QGraphicsRectItem.GraphicsItemFlag.ItemIsSelectable, True)
                box.setData(0, index)
                zoom_value = float(getattr(clip, 'zoom', 1.0) or 1.0)
                zoom_tip = (f'\nZoom: {zoom_value:.2f}\u00d7'
                            if zoom_value > 1.001 else '')
                zoom_label = (f'  \u00b7  zoom {zoom_value:.2f}\u00d7'
                              if zoom_value > 1.001 else '')
                # Incoming transition of this clip
                # (fusion-v1-timeline-transition-label): only a
                # crossfade joins clips with transition_seconds --
                # engine.py subtracts it once per join, shortening
                # the render; 'fade' fades each clip in/out with its
                # own min(.20, duration/4), never transition_seconds,
                # so it is not labelled with that value. The first
                # clip has no incoming join; hard keeps the old paint.
                cut_style = str(getattr(self.document, 'cut_style', 'hard') or 'hard')
                transition_value = float(getattr(self.document, 'transition_seconds', 0.25) or 0.25)
                incoming = (index > 0 and cut_style == 'crossfade')
                transition_tip = (f'\nTransición: crossfade {transition_value:.2f}s'
                                  if incoming else '')
                transition_label = (f'  \u00b7  crossfade {transition_value:.2f}s'
                                    if incoming else '')
                # Fade style (fusion-v1-timeline-fade-label): unlike
                # crossfade, 'fade' is not a join and never uses
                # transition_seconds -- engine.py fades EVERY clip in
                # and out with d=min(.20, duration/4), so every block
                # (the first one included) labels its own per-clip
                # value, and hard keeps the exact previous paint.
                fade_value = (min(.20, duration / 4)
                              if cut_style == 'fade' else 0.0)
                fade_tip = (f'\nTransici\u00f3n: fundido {fade_value:.2f}s (entrada y salida)'
                            if cut_style == 'fade' else '')
                fade_label = (f'  \u00b7  fade {fade_value:.2f}s'
                              if cut_style == 'fade' else '')
                box.setToolTip(f'{clip.label}\nFuente {format_time(clip.start)} a {format_time(clip.end)}\nEfecto: {clip.effect}' + zoom_tip + transition_tip + fade_tip)
                scene.addItem(box)
                if self.thumbnail is not None and not self.thumbnail.isNull() and w >= 45:
                    pic = self.thumbnail.scaled(
                        QSize(int(w), self.ROW-13),
                        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                        Qt.TransformationMode.SmoothTransformation)
                    visual = QGraphicsPixmapItem(pic, box)
                    visual.setOpacity(.34)
                title = QGraphicsSimpleTextItem('▣  ' + clip.label[:25], box)
                title.setBrush(QBrush(QColor('#FFFFFF')))
                title.setFont(QFont('Segoe UI', 10, QFont.Weight.DemiBold))
                title.setPos(9, 5)
                stamp = QGraphicsSimpleTextItem(f'{duration:.1f}s  ·  {clip.effect}' + zoom_label + transition_label + fade_label, box)
                stamp.setBrush(QBrush(QColor('#D2F9FF')))
                stamp.setFont(QFont('Segoe UI', 9))
                stamp.setPos(9, 24)
                # Source audio follows the visual edit in V1.
                ay = self.RULER + 3*self.ROW + 6
                sound = scene.addRect(x, ay, w, self.ROW-12,
                                      QPen(QColor('#1F9884')), QBrush(QColor('#135D59')))
                sound.setToolTip('Audio de la grabación original, sincronizado con V1')
                if self.waveform:
                    duration_src = min(240.0, self.document.media_info['duration'])
                    n = len(self.waveform)
                    span = max(0, round(w/3))
                    if span:
                        for k in range(span):
                            source_t = clip.start + (k+.5)/span * duration
                            pos = int(source_t / duration_src * n)
                            if 0 <= pos < n:
                                amp = self.waveform[pos]
                                wx = x+(k+.5)/span*w
                                center = ay+((self.ROW-12)/2)
                                amplitude = max(1.0, amp * 19)
                                scene.addLine(wx, center-amplitude, wx, center+amplitude,
                                              QPen(QColor('#3DF5CC'), 1.6))
                current += duration
        if self.document:
            for layer_index,image in enumerate(self.document.layers['images']):
                x=self.HEAD+image['start']*self.pixels_per_second
                w=max(2,(image['end']-image['start'])*self.pixels_per_second)
                y=self.RULER+self.ROW+6
                node=scene.addRect(x,y,w,self.ROW-12,
                    QPen(QColor('#D1A4FF')),QBrush(QColor('#7549A8')))
                opacity_low,opacity_high=layer_opacity_range(image)
                if image.get('opacity_envelope'):
                    opacity_tip=f' · opacidad env {opacity_low:.2f}–{opacity_high:.2f}'
                    opacity_label=f'  op env {opacity_low:.0%}–{opacity_high:.0%}'
                    # Envelope + fades
                    # (fusion-v2-timeline-envelope-fade-side-label):
                    # the fades multiply the enveloped opacity too
                    # (layer_opacity_at composes envelope x fade),
                    # and the env range already includes them, but
                    # neither side nor duration was named here: an
                    # enveloped layer with a 2 s fade-in and one
                    # with a 3 s fade-out painted byte-identical
                    # labels/tooltips while their real opacity at
                    # the edges is 2-3x apart (measured probe). Name
                    # them with the fade branch's own wording; with
                    # no effective fade the paint is byte-identical.
                    env_fade_in=float(image.get('fade_in') or 0)
                    env_fade_out=float(image.get('fade_out') or 0)
                    if env_fade_in and env_fade_out:
                        opacity_label+=(f'  ent {env_fade_in:.1f}s '
                                        f'sal {env_fade_out:.1f}s')
                        opacity_tip+=(f' (fades de entrada {env_fade_in:.2f} s'
                                      f' y salida {env_fade_out:.2f} s)')
                    elif env_fade_in:
                        opacity_label+=f'  ent {env_fade_in:.1f}s'
                        opacity_tip+=f' (fade de entrada {env_fade_in:.2f} s)'
                    elif env_fade_out:
                        opacity_label+=f'  sal {env_fade_out:.1f}s'
                        opacity_tip+=f' (fade de salida {env_fade_out:.2f} s)'
                elif opacity_low!=opacity_high and ((image.get('fade_in') or 0) or (image.get('fade_out') or 0)):
                    fade_in_s=float(image.get('fade_in') or 0)
                    fade_out_s=float(image.get('fade_out') or 0)
                    if fade_in_s and fade_out_s:
                        fade_side_label=f'  ent {fade_in_s:.1f}s sal {fade_out_s:.1f}s'
                        fade_side_tip=f'fades de entrada {fade_in_s:.2f} s y salida {fade_out_s:.2f} s'
                    elif fade_in_s:
                        fade_side_label=f'  ent {fade_in_s:.1f}s'
                        fade_side_tip=f'fade de entrada {fade_in_s:.2f} s'
                    else:
                        fade_side_label=f'  sal {fade_out_s:.1f}s'
                        fade_side_tip=f'fade de salida {fade_out_s:.2f} s'
                    opacity_tip=f' · opacidad fade {opacity_low:.2f}–{opacity_high:.2f} ({fade_side_tip})'
                    opacity_label=f'  op fade {opacity_low:.0%}–{opacity_high:.0%}'+fade_side_label
                elif opacity_low!=opacity_high:
                    opacity_tip=f' · opacidad {opacity_low:.2f}–{opacity_high:.2f}'
                    opacity_label=f'  op {opacity_low:.0%}–{opacity_high:.0%}'
                elif opacity_low!=1:
                    opacity_tip=f' · opacidad {opacity_low:.2f}'
                    opacity_label=f'  op {opacity_low:.0%}'
                else:
                    opacity_tip=''
                    opacity_label=''
                flip_modes=layer_flip_modes(image)
                flip_shorts='→'.join(_FLIP_SHORT[m] for m in flip_modes if m!='none')
                flip_longs='→'.join(_FLIP_LONG[m] for m in flip_modes)
                if image.get('flip_envelope') and len(flip_modes)>1:
                    flip_tip=f' · volteo env {flip_longs}'
                    flip_label=f'  flip env {flip_shorts}'
                elif image.get('flip_envelope') and flip_modes!=('none',):
                    flip_tip=f' · volteo env {flip_longs}'
                    flip_label=f'  flip env {flip_shorts}'
                elif flip_modes!=('none',):
                    flip_tip=f' · volteo {flip_longs}'
                    flip_label=f'  flip {flip_shorts}'
                else:
                    flip_tip=''
                    flip_label=''
                rotation_low,rotation_high=layer_rotation_range(image)
                if image.get('rotation_envelope') and (rotation_low or rotation_high):
                    rotation_tip=f' · rotación env {rotation_low:+.2f}°–{rotation_high:+.2f}°'
                    rotation_label=f'  rot env {rotation_low:+.0f}°–{rotation_high:+.0f}°'
                elif rotation_low!=rotation_high:
                    rotation_tip=f' · rotación {rotation_low:+.2f}°–{rotation_high:+.2f}°'
                    rotation_label=f'  rot {rotation_low:+.0f}°–{rotation_high:+.0f}°'
                elif rotation_low:
                    rotation_tip=f' · rotación {rotation_low:+.2f}°'
                    rotation_label=f'  rot {rotation_low:+.0f}°'
                else:
                    rotation_tip=''
                    rotation_label=''
                (pos_x_low,pos_x_high),(pos_y_low,pos_y_high)=layer_position_range(image)
                if image.get('position_envelope') and (pos_x_low!=pos_x_high or pos_y_low!=pos_y_high or (pos_x_low,pos_y_low)!=(0.5,0.8)):
                    position_tip=f' · posición env x {pos_x_low:.2f}–{pos_x_high:.2f} y {pos_y_low:.2f}–{pos_y_high:.2f}'
                    position_label=f'  pos env {pos_x_low:.2f}–{pos_x_high:.2f},{pos_y_low:.2f}–{pos_y_high:.2f}'
                elif (pos_x_low,pos_y_low)!=(0.5,0.8):
                    position_tip=f' · posición x {pos_x_low:.2f} y {pos_y_low:.2f}'
                    position_label=f'  pos {pos_x_low:.2f},{pos_y_low:.2f}'
                else:
                    position_tip=''
                    position_label=''
                size_low,size_high=layer_width_range(image)
                if image.get('size_envelope') and (size_low!=0.24 or size_high!=0.24):
                    size_tip=f' · tamaño env {size_low:.2f}–{size_high:.2f}'
                    size_label=f'  tam env {size_low:.0%}–{size_high:.0%}'
                elif size_low!=size_high:
                    size_tip=f' · tamaño {size_low:.2f}–{size_high:.2f}'
                    size_label=f'  tam {size_low:.0%}–{size_high:.0%}'
                elif size_low!=0.24:
                    size_tip=f' · tamaño {size_low:.2f}'
                    size_label=f'  tam {size_low:.0%}'
                else:
                    size_tip=''
                    size_label=''
                v2_env_curves=layer_v2_envelope_curves(image)
                if v2_env_curves:
                    v2_env_shorts='/'.join(dict.fromkeys(
                        _FADE_CURVE_SHORT[c] for _,c in v2_env_curves))
                    v2_envcurve_label=f'  envcurva {v2_env_shorts}'
                    _V2_ENV_LONG={'opacity':'opacidad','position':'posición',
                                  'rotation':'rotación','size':'tamaño'}
                    if len(v2_env_curves)==1:
                        kind,curve=v2_env_curves[0]
                        v2_envcurve_tip=(f' · curva de envolvente de '
                            f'{_V2_ENV_LONG[kind]} {_FADE_CURVE_LONG[curve]}')
                    else:
                        v2_envcurve_tip=' · curvas de envolvente '+', '.join(
                            f'{_V2_ENV_LONG[kind]} {_FADE_CURVE_LONG[curve]}'
                            for kind,curve in v2_env_curves)
                else:
                    v2_envcurve_label=''
                    v2_envcurve_tip=''
                v2_fade_curves=layer_fade_curves(image)
                if v2_fade_curves:
                    v2_fade_shorts='/'.join(dict.fromkeys(
                        _FADE_CURVE_SHORT[c] for _,c in v2_fade_curves))
                    v2_fadecurve_label=f'  curva {v2_fade_shorts}'
                    if len(v2_fade_curves)==1:
                        side,curve=v2_fade_curves[0]
                        v2_fadecurve_tip=(f' \u00b7 curva de fade de '
                            f'{"entrada" if side=="in" else "salida"} '
                            f'{_FADE_CURVE_LONG[curve]}')
                    else:
                        v2_fadecurve_tip=' \u00b7 curvas de fade '+', '.join(
                            f'{"entrada" if side=="in" else "salida"} '
                            f'{_FADE_CURVE_LONG[curve]}'
                            for side,curve in v2_fade_curves)
                else:
                    v2_fadecurve_label=''
                    v2_fadecurve_tip=''
                node.setToolTip('Overlay exportable: '+Path(image['path']).name+opacity_tip+flip_tip+rotation_tip+position_tip+size_tip+v2_envcurve_tip+v2_fadecurve_tip)
                node.setData(1,('images',layer_index))
                label_item=self._t('▧  '+Path(image['path']).name[:23]+opacity_label+flip_label+rotation_label+position_label+size_label+v2_envcurve_label+v2_fadecurve_label,x+6,y+7,'#FFFFFF',9,True)
                label_item.setData(1,('images',layer_index))
            for layer_index,music in enumerate(self.document.layers['audio']):
                x=self.HEAD+music['start']*self.pixels_per_second
                w=max(2,music['duration']*self.pixels_per_second)
                y=self.RULER+5*self.ROW+6
                node=scene.addRect(x,y,w,self.ROW-12,
                    QPen(QColor('#3DEFC8')),QBrush(QColor('#17675C')))
                gain_low,gain_high=layer_gain_range(music)
                if music.get('gain_envelope'):
                    gain_tip=f' · volumen env {gain_low:.2f}–{gain_high:.2f}'
                    gain_label=f'  env {gain_low:.0%}–{gain_high:.0%}'
                    # Envelope + fades
                    # (fusion-a3-timeline-envelope-fade-side-label):
                    # the fades multiply the enveloped gain too
                    # (layer_gain_at and _volume_filter compose
                    # envelope x fade), and the env range already
                    # includes them, but neither side nor duration
                    # was named here: an enveloped track with a 2 s
                    # fade-in and one with a 3 s fade-out painted
                    # byte-identical labels/tooltips while sounding
                    # 2-3x apart at the edges (measured probe). Name
                    # them with the fade branch's own wording; with
                    # no effective fade the paint is byte-identical.
                    env_fade_in=float(music.get('fade_in') or 0)
                    env_fade_out=float(music.get('fade_out') or 0)
                    if env_fade_in and env_fade_out:
                        gain_label+=(f'  ent {env_fade_in:.1f}s '
                                     f'sal {env_fade_out:.1f}s')
                        gain_tip+=(f' (fades de entrada {env_fade_in:.2f} s'
                                   f' y salida {env_fade_out:.2f} s)')
                    elif env_fade_in:
                        gain_label+=f'  ent {env_fade_in:.1f}s'
                        gain_tip+=f' (fade de entrada {env_fade_in:.2f} s)'
                    elif env_fade_out:
                        gain_label+=f'  sal {env_fade_out:.1f}s'
                        gain_tip+=f' (fade de salida {env_fade_out:.2f} s)'
                elif ((music.get('fade_in') or 0) or (music.get('fade_out') or 0)) and gain_low!=gain_high:
                    fade_in_s=float(music.get('fade_in') or 0)
                    fade_out_s=float(music.get('fade_out') or 0)
                    if fade_in_s and fade_out_s:
                        fade_side_label=f'  ent {fade_in_s:.1f}s sal {fade_out_s:.1f}s'
                        fade_side_tip=f'fades de entrada {fade_in_s:.2f} s y salida {fade_out_s:.2f} s'
                    elif fade_in_s:
                        fade_side_label=f'  ent {fade_in_s:.1f}s'
                        fade_side_tip=f'fade de entrada {fade_in_s:.2f} s'
                    else:
                        fade_side_label=f'  sal {fade_out_s:.1f}s'
                        fade_side_tip=f'fade de salida {fade_out_s:.2f} s'
                    gain_tip=f' · volumen fade {gain_low:.2f}–{gain_high:.2f} ({fade_side_tip})'
                    gain_label=f'  fade {gain_low:.0%}–{gain_high:.0%}'+fade_side_label
                else:
                    gain_tip=f' · volumen {music["gain"]:.2f}'
                    gain_label=f'  {music["gain"]:.0%}'
                fade_curves=layer_fade_curves(music)
                if fade_curves:
                    curve_shorts='/'.join(dict.fromkeys(
                        _FADE_CURVE_SHORT[c] for _,c in fade_curves))
                    curve_label=f'  curva {curve_shorts}'
                    if len(fade_curves)==1:
                        side,curve=fade_curves[0]
                        curve_tip=(f' · curva de fade de '
                            f'{"entrada" if side=="in" else "salida"} '
                            f'{_FADE_CURVE_LONG[curve]}')
                    else:
                        curve_tip=' · curvas de fade '+', '.join(
                            f'{"entrada" if side=="in" else "salida"} '
                            f'{_FADE_CURVE_LONG[curve]}'
                            for side,curve in fade_curves)
                else:
                    curve_label=''
                    curve_tip=''
                envelope_curves=layer_envelope_curves(music)
                if envelope_curves:
                    env_shorts='/'.join(dict.fromkeys(
                        _FADE_CURVE_SHORT[c] for _,c in envelope_curves))
                    envcurve_label=f'  envcurva {env_shorts}'
                    if len(envelope_curves)==1:
                        kind,curve=envelope_curves[0]
                        envcurve_tip=(f' · curva de envolvente de '
                            f'{"ganancia" if kind=="gain" else "panorámica"} '
                            f'{_FADE_CURVE_LONG[curve]}')
                    else:
                        envcurve_tip=' · curvas de envolvente '+', '.join(
                            f'{"ganancia" if kind=="gain" else "panorámica"} '
                            f'{_FADE_CURVE_LONG[curve]}'
                            for kind,curve in envelope_curves)
                else:
                    envcurve_label=''
                    envcurve_tip=''
                pan_low,pan_high=layer_pan_range(music)
                pan_tip=(f' · pan env {pan_low:+.2f}–{pan_high:+.2f}'
                         if music.get('pan_envelope')
                         else f' · pan {pan_low:+.2f}'
                         if pan_low or pan_high else '')
                pan_label=(f'  pan env {pan_low:+.2f}–{pan_high:+.2f}'
                           if music.get('pan_envelope')
                           else f'  pan {pan_low:+.2f}'
                           if pan_low or pan_high else '')
                source_start=music.get('source_start') or 0
                if source_start:
                    source_tip=f' · inicio en el archivo {source_start:.2f} s'
                    source_label=f'  desde {source_start:.1f}s'
                else:
                    source_tip=''
                    source_label=''
                node.setToolTip('Música exportable: '+Path(music['path']).name+
                    gain_tip+curve_tip+envcurve_tip+pan_tip+source_tip)
                node.setData(1,('audio',layer_index))
                label_item=self._t('♫  '+Path(music['path']).name[:22]+
                    gain_label+curve_label+envcurve_label+pan_label+source_label,
                    x+6,y+8,'#EDFFFA',9,True)
                label_item.setData(1,('audio',layer_index))
                wave=self.layer_waveforms.get(layer_index)
                if wave:
                    n=len(wave)
                    span=max(0,round(w/3))
                    if span:
                        # Stereo wave (fusion-a3-qt-stereo-waveform): the
                        # worker now delivers per-channel peaks already
                        # scaled by the pan (peaks_for_layer_stereo), so the
                        # left channel paints on its own upper lane and the
                        # right on the lower lane; a hard pan leaves the
                        # silenced lane flat, exactly as the render sounds.
                        # Plain-number entries (older data) keep the mono
                        # painting on the upper lane only.
                        lanes=((y+(self.ROW-12)-21,'#3DF5CC','left'),
                               (y+(self.ROW-12)-10,'#7FB2FF','right'))
                        for k in range(span):
                            pos=int((k+.5)/span*n)
                            if 0 <= pos < n:
                                rel=(k+.5)/span*music['duration']
                                effective=layer_gain_at(music,rel)
                                entry=wave[pos]
                                wx=x+(k+.5)/span*w
                                for center,color,key in lanes:
                                    if isinstance(entry,dict):
                                        amp=float(entry.get(key,0.0) or 0.0)*min(1.0,effective)
                                    elif key=='left':
                                        amp=float(entry)*min(1.0,effective)
                                    else:
                                        continue
                                    amplitude=max(1.0,amp*5.5)
                                    scene.addLine(wx,center-amplitude,wx,center+amplitude,
                                                  QPen(QColor(color),1.6))
                meter=self.layer_meters.get(layer_index)
                if meter:
                    summary=summarize_levels(meter)
                    stereo=summarize_levels_stereo(meter)
                    bar_y=y+(self.ROW-12)-5
                    zone_colors={'red':'#FF5A5A','yellow':'#FFCE72','green':'#2ECC71','silence':'#64758E'}
                    if stereo:
                        # Stereo meter (fusion-a3-qt-stereo-meters): two
                        # thin bars under the wave, left over right, each
                        # from the per-channel peak levels_for_layer already
                        # measures after the pan — a hard pan leaves the
                        # silenced channel's bar empty, as the render
                        # sounds. Each bar takes its own zone colour and
                        # turns red when its own channel clips.
                        for side, lane_y in (('left', bar_y-2), ('right', bar_y+1)):
                            peak_db=stereo[f'{side}_peak_db']
                            scene.addRect(x,lane_y,max(2.0,w),2,QPen(Qt.PenStyle.NoPen),QBrush(QColor('#263449')))
                            frac=db_to_fraction(peak_db)
                            if frac>0:
                                color=zone_colors[classify_db(peak_db)]
                                if stereo[f'{side}_clipped']:
                                    color='#FF5A5A'
                                scene.addRect(x,lane_y,max(2.0,w*frac),2,QPen(Qt.PenStyle.NoPen),QBrush(QColor(color)))
                    else:
                        # Older mono-only meter data keeps the single bar.
                        frac=db_to_fraction(summary['peak_db'])
                        scene.addRect(x,bar_y,max(2.0,w),3,QPen(Qt.PenStyle.NoPen),QBrush(QColor('#263449')))
                        if frac>0:
                            color=zone_colors[classify_db(summary['peak_db'])]
                            if summary['clipped']:
                                color='#FF5A5A'
                            scene.addRect(x,bar_y,max(2.0,w*frac),3,QPen(Qt.PenStyle.NoPen),QBrush(QColor(color)))
        self._playline = scene.addLine(self.HEAD + self.playhead*self.pixels_per_second, 0,
                                       self.HEAD + self.playhead*self.pixels_per_second, height,
                                       QPen(QColor('#FFCE72'), 2))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            item = self.itemAt(event.pos())
            cursor = item
            while cursor is not None:
                layer=cursor.data(1)
                if layer is not None:
                    self.layer_picked.emit(layer[0],layer[1])
                    return
                index = cursor.data(0)
                if index is not None:
                    self.selected_index = int(index)
                    self.clip_picked.emit(int(index))
                    self.redraw()
                    return
                cursor = cursor.parentItem()
            else:
                pos = self.mapToScene(event.pos())
                if pos.y() < self.RULER:
                    self.seek_requested.emit(max(0.0, (pos.x()-self.HEAD)/self.pixels_per_second))
                    self.set_playhead((pos.x()-self.HEAD)/self.pixels_per_second)
        super().mousePressEvent(event)


class ProfilePickerDialog(QDialog):
    # Elige perfil y pide su contrasena si tiene bloqueo.
    # Sin la contrasena correcta no hay entrada.
    def __init__(self, manager, parent=None):
        super().__init__(parent)
        self.manager = manager
        self.selected_profile = None
        self.setWindowTitle('DEXTER FUSION STUDIO  —  Elige tu perfil')
        self.setMinimumWidth(380)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel('Perfil:'))
        self.list = QListWidget()
        self.list.itemSelectionChanged.connect(self._refresh_password_field)
        layout.addWidget(self.list)
        self.password_label = QLabel('Contraseña:')
        layout.addWidget(self.password_label)
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.password.returnPressed.connect(self._try_unlock)
        layout.addWidget(self.password)
        self._load_profiles()
        buttons = QDialogButtonBox()
        enter = buttons.addButton('Entrar', QDialogButtonBox.ButtonRole.ActionRole)
        enter.clicked.connect(self._try_unlock)
        new = buttons.addButton('Nuevo perfil…', QDialogButtonBox.ButtonRole.ActionRole)
        new.clicked.connect(self._new_profile)
        buttons.addButton(QDialogButtonBox.StandardButton.Cancel)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._refresh_password_field()

    def _load_profiles(self):
        self._profiles = self.manager.list_profiles()
        active = self.manager.get_active_slug()
        self.list.clear()
        for profile in self._profiles:
            item = QListWidgetItem(profile.name + ('  \U0001f512' if profile.has_password else ''))
            item.setData(Qt.ItemDataRole.UserRole, profile.slug)
            self.list.addItem(item)
            if profile.slug == active:
                self.list.setCurrentItem(item)
        if self.list.count() and self.list.currentItem() is None:
            self.list.setCurrentRow(0)

    def _current(self):
        item = self.list.currentItem()
        if item is None:
            return None
        return self.manager.get_profile(item.data(Qt.ItemDataRole.UserRole))

    def _refresh_password_field(self):
        profile = self._current()
        locked = bool(profile and profile.has_password)
        self.password_label.setVisible(locked)
        self.password.setVisible(locked)

    def _try_unlock(self):
        profile = self._current()
        if profile is None:
            QMessageBox.warning(self, 'Perfil', 'Elige un perfil.')
            return
        try:
            unlocked = self.manager.unlock(
                profile.slug, self.password.text() if profile.has_password else None)
        except ValueError:
            QMessageBox.warning(self, 'Contraseña incorrecta',
                                'Esa contraseña no abre este perfil.')
            self.password.clear()
            return
        self.selected_profile = unlocked
        self.manager.set_active_slug(unlocked.slug)
        self.accept()

    def _new_profile(self):
        dialog = NewProfileDialog(self.manager, self)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.created_profile is not None:
            self._load_profiles()
            for row in range(self.list.count()):
                if self.list.item(row).data(Qt.ItemDataRole.UserRole) == dialog.created_profile.slug:
                    self.list.setCurrentRow(row)
                    break


class NewProfileDialog(QDialog):
    # Crea un perfil local. La contrasena es opcional; si se pone, queda
    # guardada solo como hash (ver fusion/profiles.py).
    def __init__(self, manager, parent=None):
        super().__init__(parent)
        self.manager = manager
        self.created_profile = None
        self.setWindowTitle('Nuevo perfil local')
        self.setMinimumWidth(340)
        form = QFormLayout(self)
        self.name_field = QLineEdit()
        self.name_field.setPlaceholderText('Nombre del perfil')
        form.addRow('Nombre:', self.name_field)
        self.password_field = QLineEdit()
        self.password_field.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_field.setPlaceholderText('Opcional, mínimo 4 caracteres')
        form.addRow('Contraseña:', self.password_field)
        self.confirm_field = QLineEdit()
        self.confirm_field.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow('Repite la contraseña:', self.confirm_field)
        buttons = QDialogButtonBox()
        create = buttons.addButton('Crear perfil', QDialogButtonBox.ButtonRole.ActionRole)
        create.clicked.connect(self._create)
        buttons.addButton(QDialogButtonBox.StandardButton.Cancel)
        buttons.rejected.connect(self.reject)
        form.addWidget(buttons)

    def _create(self):
        name = self.name_field.text().strip()
        password = self.password_field.text()
        if password != self.confirm_field.text():
            QMessageBox.warning(self, 'Nuevo perfil', 'Las contraseñas no coinciden.')
            return
        try:
            self.created_profile = self.manager.create_profile(name, password or None)
        except ValueError as exc:
            QMessageBox.warning(self, 'Nuevo perfil', str(exc))
            return
        self.accept()


class ChangePasswordDialog(QDialog):
    # Cambia o quita la contrasena de un perfil (pide la actual si la hay).
    def __init__(self, manager, profile, parent=None):
        super().__init__(parent)
        self.manager = manager
        self.profile = profile
        self.setWindowTitle('Contraseña del perfil ' + profile.name)
        self.setMinimumWidth(340)
        form = QFormLayout(self)
        form.addRow(QLabel('Deja la contraseña nueva vacía para quitar el bloqueo.'))
        self.current_field = QLineEdit()
        self.current_field.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow('Contraseña actual:', self.current_field)
        self.new_field = QLineEdit()
        self.new_field.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow('Contraseña nueva:', self.new_field)
        self.confirm_field = QLineEdit()
        self.confirm_field.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow('Repite la nueva:', self.confirm_field)
        buttons = QDialogButtonBox()
        apply = buttons.addButton('Guardar', QDialogButtonBox.ButtonRole.ActionRole)
        apply.clicked.connect(self._apply)
        buttons.addButton(QDialogButtonBox.StandardButton.Cancel)
        buttons.rejected.connect(self.reject)
        form.addWidget(buttons)

    def _apply(self):
        new = self.new_field.text()
        if new != self.confirm_field.text():
            QMessageBox.warning(self, 'Contraseña', 'Las contraseñas nuevas no coinciden.')
            return
        try:
            self.manager.change_password(
                self.profile.slug, self.current_field.text() or None, new or None)
        except ValueError as exc:
            QMessageBox.warning(self, 'Contraseña', str(exc))
            return
        self.accept()


class StudioWindow(QMainWindow):
    def __init__(self, project_folder=None, profile=None, profile_manager=None):
        super().__init__()
        self.profile_manager = profile_manager
        if profile is None and profile_manager is not None:
            profile = profile_manager.get_profile(profile_manager.get_active_slug())
        self.profile = profile
        if profile_manager is not None and profile is not None:
            self.profile_workspace = profile_manager.workspace(profile.slug)
        else:
            self.profile_workspace = Path.home() / 'Documents' / 'DexterFusionStudio'
        title = 'DEXTER FUSION STUDIO  —  Workspace Pro'
        if profile is not None:
            title += '  ·  Perfil: ' + profile.name
        self.setWindowTitle(title)
        self.resize(1510, 920)
        self.setMinimumSize(1080, 700)
        self.setStyleSheet(STYLE)
        self.document = None
        self._render = None
        self._motion = None
        self._wave_worker = None
        self._layer_wave_workers = []
        self._layer_meter_workers = []
        self._loading = False
        self._preview_rendered = False
        self._render_output = None
        self.audio = QAudioOutput(self)
        self.player = QMediaPlayer(self)
        self.player.setAudioOutput(self.audio)
        self.audio.setVolume(.55)
        self._make_ui()
        if project_folder:
            self.open_project(project_folder)

    def _make_ui(self):
        self._build_menus()
        tool = QToolBar('Acciones')
        tool.setMovable(False)
        self.addToolBar(tool)
        brand = label('◈  DEXTER FUSION STUDIO','Brand')
        tool.addWidget(brand)
        spacer = QWidget()
        spacer.setFixedWidth(24)
        tool.addWidget(spacer)
        for text, callback in [('＋  Importar video', self.import_video),
                                ('⌁  Abrir proyecto', self.browse_project),
                                ('↶  Deshacer', self.undo), ('↷  Rehacer', self.redo),
                                ('✂  Dividir', self.split_at_player), ('▣  Guardar', self.save_project)]:
            action = QAction(text, self)
            action.triggered.connect(callback)
            tool.addAction(action)
        tool.addSeparator()
        self.export_action = QAction('EXPORTAR MP4  ↗', self)
        self.export_action.triggered.connect(self.export)
        tool.addAction(self.export_action)
        tool.addSeparator()
        image_action=QAction('＋  Imagen V2',self)
        image_action.triggered.connect(self.add_image_layer)
        tool.addAction(image_action)
        audio_action=QAction('＋  Música A3',self)
        audio_action.triggered.connect(self.add_audio_layer)
        tool.addAction(audio_action)
        director_action=QAction('✦  Director creativo',self)
        director_action.triggered.connect(self.create_motion)
        tool.addAction(director_action)

        main = QWidget()
        self.setCentralWidget(main)
        root = QVBoxLayout(main)
        root.setContentsMargins(9, 8, 9, 8)
        root.setSpacing(7)
        split_v = QSplitter(Qt.Orientation.Vertical)
        split_h = QSplitter(Qt.Orientation.Horizontal)
        split_v.addWidget(split_h)
        split_v.setChildrenCollapsible(False)
        split_h.setChildrenCollapsible(False)
        split_h.addWidget(self._make_bin())
        split_h.addWidget(self._make_preview())
        split_h.addWidget(self._make_inspector())
        split_h.setStretchFactor(0, 2)
        split_h.setStretchFactor(1, 5)
        split_h.setStretchFactor(2, 2)
        split_h.setSizes([275, 760, 300])
        split_v.addWidget(self._make_timeline())
        split_v.setStretchFactor(0, 5)
        split_v.setStretchFactor(1, 4)
        split_v.setSizes([420, 465])
        root.addWidget(split_v)
        self.statusBar().showMessage('Listo · Motor FFmpeg local · Crea o abre un proyecto para comenzar')
        self._refresh()

    def _build_menus(self):
        bar = self.menuBar()
        file_menu = bar.addMenu('Archivo')
        for title, callback, shortcut in [
            ('Importar video', self.import_video, 'Ctrl+O'),
            ('Abrir proyecto', self.browse_project, 'Ctrl+Shift+O'),
            ('Guardar', self.save_project, 'Ctrl+S'),
            ('Exportar MP4', self.export, 'Ctrl+E')
        ]:
            a = file_menu.addAction(title)
            a.triggered.connect(callback)
            a.setShortcut(QKeySequence(shortcut))
        edit_menu = bar.addMenu('Edición')
        for title, callback, shortcut in [
            ('Deshacer', self.undo, 'Ctrl+Z'),
            ('Rehacer', self.redo, 'Ctrl+Shift+Z'),
            ('Dividir clip', self.split_at_player, 'Ctrl+B'),
            ('Eliminar clip', self.remove_clip, 'Delete')
        ]:
            a = edit_menu.addAction(title)
            a.triggered.connect(callback)
            a.setShortcut(QKeySequence(shortcut))
        profile_menu = bar.addMenu('Perfil')
        for title, callback in [
            ('Cambiar perfil…', self.switch_profile),
            ('Nuevo perfil…', self.create_profile_dialog),
            ('Cambiar contraseña…', self.change_password_dialog),
            ('Eliminar perfil…', self.delete_profile_dialog),
        ]:
            a = profile_menu.addAction(title)
            a.triggered.connect(callback)
        help_menu = bar.addMenu('Ayuda')
        help_menu.addAction('Acerca del Studio', self.about)

    def _make_bin(self):
        panel = QFrame()
        panel.setObjectName('Surface')
        box = QVBoxLayout(panel)
        box.addWidget(label('BIBLIOTECA DE MEDIOS', 'Section'))
        box.addWidget(label('Fuentes importadas y accesos rápidos'))
        self.media_list = QListWidget()
        self.media_list.setMinimumHeight(90)
        self.media_list.setMaximumHeight(170)
        box.addWidget(self.media_list, 2)
        btn = QPushButton('＋  Añadir grabación')
        btn.clicked.connect(self.import_video)
        box.addWidget(btn)
        box.addWidget(label('EFECTOS DISPONIBLES', 'Section'))
        self.effects_list = QListWidget()
        self.effects_list.setMinimumHeight(100)
        self.effects_list.setMaximumHeight(225)
        for key, config in EFFECTS.items():
            item = QListWidgetItem('✧  '+config['label'])
            item.setData(Qt.ItemDataRole.UserRole, key)
            self.effects_list.addItem(item)
        self.effects_list.itemDoubleClicked.connect(self.effect_picked)
        box.addWidget(self.effects_list, 1)
        box.addWidget(label('Los efectos son filtros FFmpeg reales.'))
        return panel

    def _make_preview(self):
        panel = QFrame()
        panel.setObjectName('Surface')
        box = QVBoxLayout(panel)
        top = QHBoxLayout()
        self.preview_heading=label('VISOR DE FUENTE', 'Section')
        top.addWidget(self.preview_heading)
        top.addStretch(1)
        top.addWidget(label('Vista previa del archivo original'))
        box.addLayout(top)
        black = QFrame()
        black.setStyleSheet('background:#050910;border:1px solid #283449;border-radius:7px;')
        playerbox = QVBoxLayout(black)
        playerbox.setContentsMargins(4,4,4,4)
        self.video = QVideoWidget()
        self.video.setMinimumHeight(120)
        self.player.setVideoOutput(self.video)
        self.preview_stack=QStackedWidget()
        self.poster=QLabel('IMPORTA UNA GRABACIÓN PARA PREVISUALIZAR')
        self.poster.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.poster.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.poster.setMinimumHeight(0)
        self.poster.setStyleSheet('background:#060B14;color:#7788A2;font-weight:700;font-size:14px;')
        self.preview_stack.addWidget(self.poster)
        self.preview_stack.addWidget(self.video)
        self.preview_stack.setCurrentWidget(self.poster)
        playerbox.addWidget(self.preview_stack)
        box.addWidget(black, 1)
        self.scrub = QSlider(Qt.Orientation.Horizontal)
        self.scrub.setRange(0,0)
        self.scrub.sliderMoved.connect(self.player.setPosition)
        box.addWidget(self.scrub)
        transport = QHBoxLayout()
        self.time_display = label('00:00:00:00   /   00:00:00:00','ProjectTitle')
        transport.addWidget(self.time_display)
        transport.addStretch()
        for text, callback in [('⏮', self.back_5), ('▶  /  ❚❚', self.toggle_play),
                               ('⏭', self.forward_5)]:
            btn = QPushButton(text)
            btn.clicked.connect(callback)
            transport.addWidget(btn)
        box.addLayout(transport)
        self.player.positionChanged.connect(self._player_position)
        self.player.durationChanged.connect(self._player_duration)
        self.player.errorOccurred.connect(lambda *args: self.statusBar().showMessage('Reproductor: revisa compatibilidad del archivo',6000))
        controls=QHBoxLayout()
        self.original_btn=QPushButton('Ver original')
        self.original_btn.clicked.connect(self.show_source)
        controls.addWidget(self.original_btn)
        self.final_btn=QPushButton('▶ Ver resultado MP4')
        self.final_btn.clicked.connect(self.show_final_video)
        self.final_btn.setEnabled(False)
        controls.addWidget(self.final_btn)
        box.addLayout(controls)
        box.addWidget(label('La composición se puede ver después de exportar; no hay vista multipista en vivo.'))
        return panel

    def _make_inspector(self):
        panel = QFrame()
        panel.setObjectName('Surface')
        box = QVBoxLayout(panel)
        box.addWidget(label('INSPECTOR DE PROPIEDADES', 'Section'))
        self.clip_info = label('Selecciona un clip de la línea de tiempo.')
        self.clip_info.setWordWrap(True)
        box.addWidget(self.clip_info)
        group = QGroupBox('Transformación y estilo')
        gv = QVBoxLayout(group)
        gv.addWidget(label('Efecto de color'))
        self.effect_combo = QComboBox()
        for key, val in EFFECTS.items():
            self.effect_combo.addItem(val['label'], key)
        gv.addWidget(self.effect_combo)
        gv.addWidget(label('Escala / zoom'))
        self.zoom_spin = QDoubleSpinBox()
        self.zoom_spin.setRange(1.0,1.6)
        self.zoom_spin.setDecimals(2)
        self.zoom_spin.setSingleStep(.05)
        gv.addWidget(self.zoom_spin)
        apply = QPushButton('Aplicar al clip seleccionado')
        apply.clicked.connect(self.apply_properties)
        gv.addWidget(apply)
        box.addWidget(group)
        captions=QGroupBox('Subtítulos animados')
        cv=QVBoxLayout(captions)
        self.caption_combo=QComboBox()
        for style in CAPTION_STYLES:
            self.caption_combo.addItem(style.title(),style)
        cv.addWidget(self.caption_combo)
        cv.addWidget(label('Karaoke/Punch requieren un SRT; la duración por palabra es estimada.'))
        box.addWidget(captions)
        transition_box=QGroupBox('Transición entre clips')
        tv=QVBoxLayout(transition_box)
        tv.addWidget(label('Estilo de transición'))
        self.transition_combo=QComboBox()
        for text_option,key in [('Corte seco','hard'),('Fundido','fade'),('Fundido cruzado','crossfade')]:
            self.transition_combo.addItem(text_option,key)
        tv.addWidget(self.transition_combo)
        tv.addWidget(label('Duración de la transición (s)'))
        self.transition_spin=QDoubleSpinBox()
        self.transition_spin.setRange(0.05,1.5)
        self.transition_spin.setDecimals(2)
        self.transition_spin.setSingleStep(.05)
        tv.addWidget(self.transition_spin)
        apply_transition_btn=QPushButton('Aplicar transición')
        apply_transition_btn.clicked.connect(self.apply_transition)
        tv.addWidget(apply_transition_btn)
        box.addWidget(transition_box)
        layers_panel=QGroupBox('Pistas reales V2 · A3')
        lv=QVBoxLayout(layers_panel)
        self.layer_list=QListWidget()
        self.layer_list.setMinimumHeight(70)
        self.layer_list.setMaximumHeight(145)
        self.layer_list.itemDoubleClicked.connect(self.edit_selected_layer)
        lv.addWidget(self.layer_list)
        lr=QHBoxLayout()
        for title,callback in [('＋ Imagen',self.add_image_layer),('＋ Música',self.add_audio_layer),
                               ('Editar',self.edit_selected_layer),('Quitar',self.remove_selected_layer)]:
            button=QPushButton(title)
            button.clicked.connect(callback)
            lr.addWidget(button)
        lv.addLayout(lr)
        lv.addWidget(label('Imágenes y música aparecen en el MP4 exportado.'))
        box.addWidget(layers_panel)
        edit_group = QGroupBox('Montaje de segmentos')
        ev = QVBoxLayout(edit_group)
        for text, fn in [
            ('✂  Dividir en el cabezal', self.split_at_player),
            ('⌫  Eliminar segmento', self.remove_clip),
            ('←  Mover antes', lambda: self.move_clip(-1)),
            ('Mover después  →', lambda: self.move_clip(1)),
            ('Editar entrada y salida', self.trim_clip),
        ]:
            btn=QPushButton(text);btn.clicked.connect(fn);ev.addWidget(btn)
        box.addWidget(edit_group)
        export_box = QGroupBox('Renderización')
        ex = QVBoxLayout(export_box)
        self.output_label = label('H.264 · MP4 · FFmpeg')
        ex.addWidget(self.output_label)
        self.export_progress = QProgressBar()
        self.export_progress.setRange(0, 100)
        self.export_progress.setValue(0)
        ex.addWidget(self.export_progress)
        self.export_button = QPushButton('Exportar montaje MP4')
        self.export_button.setObjectName('Primary')
        self.export_button.clicked.connect(self.export)
        ex.addWidget(self.export_button)
        box.addWidget(export_box)
        box.addStretch(1)
        scroll=QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(panel)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setMinimumHeight(225)
        scroll.setMinimumWidth(250)
        return scroll

    def _make_timeline(self):
        panel=QFrame()
        panel.setObjectName('Surface')
        box=QVBoxLayout(panel)
        row=QHBoxLayout()
        row.addWidget(label('LÍNEA DE TIEMPO  ·  EDICIÓN NO DESTRUCTIVA','Section'))
        row.addStretch(1)
        row.addWidget(label('Zoom de tiempo'))
        self.timeline_zoom=QSlider(Qt.Orientation.Horizontal)
        self.timeline_zoom.setMinimumWidth(110)
        self.timeline_zoom.setMaximumWidth(175)
        self.timeline_zoom.setRange(10, 160)
        self.timeline_zoom.setValue(48)
        row.addWidget(self.timeline_zoom)
        self.total_label=label('00:00:00:00')
        row.addWidget(self.total_label)
        box.addLayout(row)
        self.timeline=TimelineCanvas()
        self.timeline.setMinimumHeight(355)
        self.timeline_zoom.valueChanged.connect(self.timeline.set_scale)
        self.timeline.clip_picked.connect(self.select_clip)
        self.timeline.layer_picked.connect(self.select_layer)
        self.timeline.seek_requested.connect(self.seek_timeline)
        box.addWidget(self.timeline)
        footer=QHBoxLayout()
        footer.addWidget(label('V1 / A1: montaje · V2: imágenes · A3: música · V3 / A2: pendiente'))
        footer.addStretch(1)
        footer.addWidget(label('30 fps · Proyecto local'))
        box.addLayout(footer)
        return panel

    def _need_manager(self):
        if self.profile_manager is None:
            QMessageBox.information(self, 'Perfiles',
                'Los perfiles locales no están disponibles en esta sesión.')
            return None
        return self.profile_manager

    def _apply_profile(self, profile):
        self.profile = profile
        self.profile_workspace = self.profile_manager.workspace(profile.slug)
        self.setWindowTitle('DEXTER FUSION STUDIO  —  Workspace Pro  ·  Perfil: ' + profile.name)

    def _close_document(self):
        if self._wave_worker and self._wave_worker.isRunning():
            self._wave_worker.wait(1500)
        try:
            self.player.stop()
        except Exception:
            pass
        self.document = None
        self.timeline.set_document(None)
        self.media_list.clear()
        self._preview_rendered = False
        self._render_output = None
        self._refresh()

    def switch_profile(self):
        manager = self._need_manager()
        if manager is None:
            return
        dialog = ProfilePickerDialog(manager, self)
        if dialog.exec() != QDialog.DialogCode.Accepted or dialog.selected_profile is None:
            return
        if self.document is not None:
            answer = QMessageBox.question(self, 'Cambiar perfil',
                'Se cerrará el proyecto abierto. ¿Cambiar de perfil?',
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                return
            self._close_document()
        self._apply_profile(dialog.selected_profile)
        self.statusBar().showMessage('Perfil activo: ' + dialog.selected_profile.name, 5000)

    def create_profile_dialog(self):
        manager = self._need_manager()
        if manager is None:
            return
        dialog = NewProfileDialog(manager, self)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.created_profile is not None:
            QMessageBox.information(self, 'Perfil creado',
                'Perfil "' + dialog.created_profile.name + '" creado. '
                'Cámbialo desde el menú Perfil cuando quieras usarlo.')

    def change_password_dialog(self):
        manager = self._need_manager()
        if manager is None or self.profile is None:
            return
        dialog = ChangePasswordDialog(manager, self.profile, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.profile = manager.get_profile(self.profile.slug)
            QMessageBox.information(self, 'Contraseña', 'Contraseña actualizada.')

    def delete_profile_dialog(self):
        manager = self._need_manager()
        if manager is None or self.profile is None:
            return
        if self.profile.slug == GUEST_SLUG:
            QMessageBox.information(self, 'Eliminar perfil',
                'El perfil Invitado no se puede eliminar: es el perfil sin '
                'contraseña que siempre está disponible.')
            return
        password = None
        if self.profile.has_password:
            text, ok = QInputDialog.getText(self, 'Eliminar perfil',
                'Contraseña del perfil para confirmar:',
                QLineEdit.EchoMode.Password)
            if not ok:
                return
            password = text
        answer = QMessageBox.question(self, 'Eliminar perfil',
            'Se eliminará el perfil "' + self.profile.name + '" y TODOS sus proyectos. ¿Seguro?',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            manager.delete_profile(self.profile.slug, password)
        except ValueError as exc:
            QMessageBox.warning(self, 'No se pudo eliminar', str(exc))
            return
        if self.document is not None:
            self._close_document()
        self._apply_profile(manager.get_profile(GUEST_SLUG))
        self.statusBar().showMessage('Perfil eliminado. Perfil activo: Invitado', 5000)

    def import_video(self):
        path, _ = QFileDialog.getOpenFileName(self,'Importar video original',str(Path.home()),
            'Videos (*.mp4 *.mov *.mkv *.webm *.avi)')
        if not path:
            return
        try:
            base = self.profile_workspace
            folder, _ = create_project(base, Path(path).stem, path, profile='freefire_short')
            self.open_project(folder)
        except Exception as exc:
            QMessageBox.critical(self,'Error al importar',str(exc))

    def browse_project(self):
        folder = QFileDialog.getExistingDirectory(self,'Abrir proyecto Dexter Fusion Studio',str(Path.home()/'Documents'))
        if folder:
            self.open_project(folder)

    def open_project(self, folder):
        try:
            if self._wave_worker and self._wave_worker.isRunning():
                self._wave_worker.wait(1500)
            self.document = StudioDocument(folder)
            self._preview_rendered=False
            self._render_output=None
            self.preview_heading.setText('VISOR DE FUENTE')
            self.final_btn.setEnabled(False)
            self.player.setSource(QUrl.fromLocalFile(str(self.document.source)))
            poster_image = self._source_poster()
            self.media_list.clear()
            info=self.document.media_info
            item=QListWidgetItem('▣  '+self.document.source.name)
            item.setToolTip(str(self.document.source))
            if poster_image is not None and not poster_image.isNull():
                item.setIcon(QIcon(poster_image))
                self.timeline.thumbnail = poster_image
            else:
                self.timeline.thumbnail = None
            self.media_list.addItem(item)
            # Source frame rate (fusion-media-info-fps-label):
            # probe() already returns the source's avg_frame_rate,
            # but this info line named only size and duration, so
            # two sources of the same size and duration at 24 and
            # 60 fps read byte-identical here (measured probe:
            # probe fps '24/1' vs '60/1', SAME_MEDIA=True) although
            # the composition treats their frame cadence
            # differently (NEXT_TASK: verify clips of different
            # FPS). Name the rate from _fps_text; an unknown rate
            # (missing/zero/unparseable) keeps the exact old line.
            # The footer's '30 fps' is the OUTPUT rate (engine
            # renders -r 30) and is not touched by this piece.
            fps_text = _fps_text(info.get('fps'))
            fps_suffix = f' · {fps_text}' if fps_text else ''
            # Source audio presence (fusion-media-info-audio-label):
            # probe() already returns whether the source carries an
            # audio stream, and open_project already branches on it
            # below (the source waveform worker only starts when
            # there is audio), but this info line named only size,
            # duration and rate, so a silent source and one with
            # audio of the same size, duration and rate read
            # byte-identical here (measured probe: probe audio
            # False vs True, SAME_MEDIA=True). Name the presence
            # from _audio_text; a missing or non-bool value keeps
            # the exact old line instead of inventing one.
            audio_text = _audio_text(info.get('audio'))
            audio_suffix = f' · {audio_text}' if audio_text else ''
            # Source video codec (fusion-media-info-codec-label):
            # probe() already asked ffprobe for the video stream's
            # codec_name but dropped it, and this info line named
            # only size, duration, rate and audio presence, so two
            # sources of the same size, duration and rate encoded
            # as MPEG-4 part 2 and as H.264 read byte-identical
            # here (measured probe: ffprobe codec_name 'mpeg4' vs
            # 'h264', probe dicts byte-identical with no codec
            # key, SAME_MEDIA=True). Name the codec from
            # _codec_text; a missing, empty or non-string value
            # keeps the exact old line instead of inventing one.
            # The suffix goes after the audio one, so a source
            # with audio and a named codec reads both.
            codec_text = _codec_text(info.get('codec'))
            codec_suffix = f' · {codec_text}' if codec_text else ''
            # Source audio codec (fusion-media-info-audio-codec-label):
            # probe() already asked ffprobe for the codec_name of
            # every stream but kept only the video stream's, and
            # this info line named only the audio presence, so two
            # sources of the same size, duration, rate and video
            # codec with AAC audio and with MP3 audio read
            # byte-identical here (measured probe: ffprobe audio
            # codec_name 'aac' vs 'mp3', probe dicts byte-identical
            # with no audio_codec key, SAME_MEDIA=True). Name the
            # audio codec from _audio_codec_text, read as
            # 'audio <name>' so it never merges with the video
            # codec named just before it; a missing, empty or
            # non-string value (including a silent source) keeps
            # the exact old line instead of inventing one.
            audio_codec_text = _audio_codec_text(info.get('audio_codec'))
            audio_codec_suffix = f' · audio {audio_codec_text}' if audio_codec_text else ''
            # Source audio channels (fusion-media-info-audio-channels-label):
            # probe() did not ask ffprobe for the audio stream's
            # channel count, and this info line named only the
            # audio presence and codec, so two sources of the same
            # size, duration, rate and codecs, one with mono audio
            # and one with stereo audio, read byte-identical here
            # (measured probe: ffprobe channels 1 vs 2, probe
            # dicts byte-identical with no audio_channels key,
            # SAME_MEDIA=True). Name the count from
            # _audio_channels_text ('mono' / 'estéreo' /
            # 'N canales'); a missing, zero or non-integer value
            # (including a silent source) keeps the exact old
            # line instead of inventing a layout.
            audio_channels_text = _audio_channels_text(info.get('audio_channels'))
            audio_channels_suffix = f' · {audio_channels_text}' if audio_channels_text else ''
            # Source audio sample rate (fusion-media-info-audio-sample-rate-label):
            # probe() did not ask ffprobe for the audio stream's
            # sample rate, and this info line named only the audio
            # presence, codec and channel count, so two sources of
            # the same size, duration, rate, codecs and channels,
            # one with 44100 Hz audio and one with 48000 Hz audio,
            # read byte-identical here (measured probe: ffprobe
            # sample_rate 44100 vs 48000, probe dicts byte-identical
            # with no audio_sample_rate key, SAME_MEDIA=True). Name
            # the rate from _audio_sample_rate_text ('N Hz'); a
            # missing, zero or non-integer value (including a silent
            # source) keeps the exact old line instead of inventing
            # a sample rate.
            audio_sample_rate_text = _audio_sample_rate_text(info.get('audio_sample_rate'))
            audio_sample_rate_suffix = f' · {audio_sample_rate_text}' if audio_sample_rate_text else ''
            # Source audio bit rate (fusion-media-info-audio-bitrate-label):
            # probe() did not ask ffprobe for the audio stream's
            # bit rate, and this info line named only the audio
            # presence, codec, channel count and sample rate, so
            # two sources of the same size, duration, rate, codecs,
            # channels and sample rate, one with 64k audio and one
            # with 192k audio, read byte-identical here (measured
            # probe: ffprobe audio bit_rate 64914 vs 130160, probe
            # dicts byte-identical with no audio_bit_rate key,
            # SAME_MEDIA=True). Name the rate from
            # _audio_bit_rate_text, in whole kbps ('65 kbps'); a
            # missing, zero or non-integer value (including a
            # silent source) keeps the exact old line instead of
            # inventing a bit rate.
            audio_bit_rate_text = _audio_bit_rate_text(info.get('audio_bit_rate'))
            audio_bit_rate_suffix = f' · {audio_bit_rate_text}' if audio_bit_rate_text else ''
            # Source video bit rate (fusion-media-info-video-bitrate-label):
            # probe() already asked ffprobe for the bit rate of
            # every stream (audio-bitrate piece) but kept only
            # the audio stream's, and this info line named only
            # the size, duration, rate, audio presence, codecs,
            # channels, sample rate and audio bit rate, so two
            # silent sources of the same size, duration, rate and
            # codec, one with 400k video and one with 2000k video,
            # read byte-identical here (measured probe: ffprobe
            # video bit_rate 698340 vs 1325704, probe dicts
            # byte-identical with no video_bit_rate key,
            # SAME_MEDIA=True). Name the rate from
            # _video_bit_rate_text, in whole kbps, read as
            # 'video N kbps' after the audio suffixes so it never
            # merges with the audio bit rate; a missing, zero or
            # non-integer value keeps the exact old line instead
            # of inventing a bit rate.
            video_bit_rate_text = _video_bit_rate_text(info.get('video_bit_rate'))
            video_bit_rate_suffix = f' · video {video_bit_rate_text}' if video_bit_rate_text else ''
            # Source display rotation
            # (fusion-media-info-rotation-label): probe() did
            # not ask ffprobe for the video stream's display
            # matrix, and this info line named only the size,
            # duration, rate, audio presence, codecs, channels,
            # sample rate and bit rates, so a source stored
            # upright and the same source stored sideways (a
            # phone recording whose tkhd display matrix ffprobe
            # reports as rotation -90) read byte-identical here
            # (measured probe: stream-copy twins differing only
            # in the tkhd matrix, probe dicts byte-identical
            # with no rotation key, SAME_MEDIA=True) although
            # every player turns one of them on its side. Name
            # the rotation from _rotation_text, after the video
            # bit rate suffix; a missing or zero rotation (an
            # upright source) keeps the exact old line instead
            # of inventing one.
            rotation_text = _rotation_text(info.get('rotation'))
            rotation_suffix = f' · {rotation_text}' if rotation_text else ''
            # Source display aspect ratio
            # (fusion-media-info-aspect-label): probe() did
            # not ask ffprobe for the video stream's aspect
            # ratios, and this info line named only the coded
            # size, duration, rate, audio presence, codecs,
            # channels, sample rate, bit rates and rotation,
            # so a square-pixel source and the same source
            # stored anamorphic (SAR 3:4, so every player
            # displays its 320x180 frame at 4:3, not at the
            # 16:9 its coded size suggests) read byte-identical
            # here (measured probe: stream-copy twins differing
            # only in the aspect metadata, ffprobe SAR/DAR
            # 1:1/16:9 vs 3:4/4:3, probe dicts byte-identical
            # with no display_aspect key, SAME_MEDIA=True).
            # Name the display aspect from _aspect_text, after
            # the rotation suffix; a square-pixel source (probe
            # keeps no display aspect for it) keeps the exact
            # old line instead of inventing one.
            aspect_text = _aspect_text(info.get('display_aspect'))
            aspect_suffix = f' · {aspect_text}' if aspect_text else ''
            # Source color range
            # (fusion-media-info-color-label): probe() did
            # not ask ffprobe for the video stream's color
            # range, and this info line named only the coded
            # size, duration, rate, audio presence, codecs,
            # channels, sample rate, bit rates, rotation and
            # display aspect, so an untagged (limited-range)
            # source and the same source tagged full-range
            # ('pc', so every player expands its levels to
            # the full 0-255 span) read byte-identical here
            # (measured probe: stream-copy twins differing
            # only in the color range tag, ffprobe color_range
            # unknown vs pc, probe dicts byte-identical with
            # no color_range key, SAME_MEDIA=True). Name a
            # full range from _color_range_text, after the
            # aspect suffix; a limited or untagged source
            # keeps the exact old line instead of inventing
            # a range.
            color_range_text = _color_range_text(info.get('color_range'))
            color_range_suffix = f' · {color_range_text}' if color_range_text else ''
            # Source colorimetry
            # (fusion-media-info-colorimetry-label): probe()
            # did not ask ffprobe for the video stream's
            # color primaries or transfer, and this info line
            # named only the coded size, duration, rate, audio
            # presence, codecs, channels, sample rate, bit
            # rates, rotation, display aspect and color range,
            # so an untagged (BT.709 SDR) source and the same
            # source tagged BT.2020 with a PQ transfer (an HDR
            # source every player tone-maps and expands to the
            # wide gamut) read byte-identical here (measured
            # probe: stream-copy twins differing only in the
            # colorimetry tags, ffprobe primaries/transfer
            # unknown vs bt2020/smpte2084, probe dicts
            # with no color_primaries or color_transfer
            # key at all, SAME_MEDIA=True). Name a
            # wide gamut or HDR transfer from
            # _colorimetry_text, after the color range suffix;
            # a BT.709 or untagged source keeps the exact old
            # line instead of inventing a colorimetry.
            colorimetry_text = _colorimetry_text(info.get('color_primaries'), info.get('color_transfer'))
            colorimetry_suffix = f' · {colorimetry_text}' if colorimetry_text else ''
            # Source linear transfer
            # (fusion-media-info-linear-label): probe()
            # already kept the video stream's color
            # transfer and _colorimetry_text reads it
            # only for an HDR transfer (PQ/HLG), so a
            # BT.709 source and the same content tagged
            # with a linear transfer ('linear', the
            # linear-light transfer compositing/VFX
            # masters and linear color-correction
            # workflows carry) read byte-identical here
            # (measured probe: Matroska twins of the
            # same content differing only in the color
            # transfer tag, with the range, primaries
            # and matrix forced equal on both, ffprobe
            # color_transfer bt709 vs linear under the
            # same FFV1 codec, SAME_MEDIA_LINEAR=True;
            # Matroska carries no per-stream bit rate,
            # so no line names one). Name a linear
            # transfer from _color_transfer_linear_text,
            # after the colorimetry suffix; any other
            # source keeps the exact old line instead of
            # inventing a transfer (an HDR source keeps
            # the HDR text _colorimetry_text already
            # gives it).
            linear_text = _color_transfer_linear_text(info.get('color_transfer'))
            linear_suffix = f' · {linear_text}' if linear_text else ''
            # Source sRGB transfer
            # (fusion-media-info-srgb-label): probe()
            # already kept the video stream's color
            # transfer and _colorimetry_text reads it
            # only for an HDR transfer (PQ/HLG) and
            # _color_transfer_linear_text reads it
            # only for a linear one, so a BT.709
            # source and the same content tagged with
            # an sRGB transfer ('iec61966-2-1', the
            # IEC 61966-2-1 transfer function that
            # screen recordings, graphics and
            # computer-generated content tagged sRGB
            # carry) read byte-identical here
            # (measured probe: Matroska twins of the
            # same content differing only in the color
            # transfer tag, with the range, primaries
            # and matrix forced equal on both, ffprobe
            # color_transfer bt709 vs iec61966-2-1
            # under the same FFV1 codec,
            # SAME_MEDIA_SRGB=True; Matroska carries
            # no per-stream bit rate, so no line names
            # one). Name an sRGB transfer from
            # _color_transfer_srgb_text, after the
            # linear suffix; any other source keeps
            # the exact old line instead of inventing
            # a transfer (an HDR source keeps the HDR
            # text _colorimetry_text already gives
            # it, and a linear source keeps the text
            # _color_transfer_linear_text already
            # gives it).
            srgb_text = _color_transfer_srgb_text(info.get('color_transfer'))
            srgb_suffix = f' · {srgb_text}' if srgb_text else ''
            # Source logarithmic transfer
            # (fusion-media-info-log-transfer-label):
            # probe() already kept the video stream's
            # color transfer and _colorimetry_text
            # reads it only for a wide gamut or an HDR
            # transfer (PQ/HLG),
            # _color_transfer_linear_text reads it
            # only for a linear one and
            # _color_transfer_srgb_text reads it only
            # for an sRGB one, so a BT.709 source and
            # the same content tagged with a
            # logarithmic transfer ('log100', the tag
            # ffprobe reports for the 'log' transfer
            # an encoder is asked for: the log curve
            # color-grading masters and camera/VFX
            # log workflows carry) read byte-identical
            # here (measured probe: Matroska twins of
            # the same content differing only in the
            # color transfer tag, with the range,
            # primaries and matrix forced equal on
            # both, ffprobe color_transfer bt709 vs
            # log100 under the same FFV1 codec,
            # SAME_MEDIA_LOG_TRANSFER=True; Matroska
            # carries no per-stream bit rate, so no
            # line names one). Name a logarithmic
            # transfer from _color_transfer_log_text,
            # after the sRGB suffix; any other source
            # keeps the exact old line instead of
            # inventing a transfer (an HDR source
            # keeps the HDR text _colorimetry_text
            # already gives it, a linear source keeps
            # the text _color_transfer_linear_text
            # already gives it and an sRGB source
            # keeps the text _color_transfer_srgb_text
            # already gives it).
            log_text = _color_transfer_log_text(info.get('color_transfer'))
            log_suffix = f' · {log_text}' if log_text else ''
            # Source log-sqrt transfer
            # (fusion-media-info-logsqrt-transfer-label):
            # probe() already kept the video stream's
            # color transfer and _colorimetry_text
            # reads it only for a wide gamut or an HDR
            # transfer (PQ/HLG),
            # _color_transfer_linear_text reads it
            # only for a linear one,
            # _color_transfer_srgb_text reads it only
            # for an sRGB one and
            # _color_transfer_log_text reads it only
            # for a logarithmic one ('log100'), so a
            # BT.709 source and the same content
            # tagged with a log-sqrt transfer
            # ('log316', the tag ffprobe reports for
            # the 'log_sqrt' transfer an encoder is
            # asked for: the square-root log curve of
            # the log family) read byte-identical
            # here (measured probe: Matroska twins of
            # the same content differing only in the
            # color transfer tag, with the range,
            # primaries and matrix forced equal on
            # both, ffprobe color_transfer bt709 vs
            # log316 under the same FFV1 codec,
            # SAME_MEDIA_LOG_SQRT_TRANSFER=True;
            # Matroska carries no per-stream bit rate,
            # so no line names one). Name a log-sqrt
            # transfer from
            # _color_transfer_logsqrt_text, after the
            # logarithmic suffix; any other source
            # keeps the exact old line instead of
            # inventing a transfer (an HDR source
            # keeps the HDR text _colorimetry_text
            # already gives it, a linear source keeps
            # the text _color_transfer_linear_text
            # already gives it, an sRGB source keeps
            # the text _color_transfer_srgb_text
            # already gives it and a logarithmic
            # source keeps the text
            # _color_transfer_log_text already
            # gives it).
            logsqrt_text = _color_transfer_logsqrt_text(info.get('color_transfer'))
            logsqrt_suffix = f' · {logsqrt_text}' if logsqrt_text else ''
            # Source xvYCC transfer
            # (fusion-media-info-xvycc-transfer-label):
            # probe() already kept the video stream's
            # color transfer and _colorimetry_text
            # reads it only for a wide gamut or an HDR
            # transfer (PQ/HLG),
            # _color_transfer_linear_text reads it
            # only for a linear one,
            # _color_transfer_srgb_text reads it only
            # for an sRGB one,
            # _color_transfer_log_text reads it only
            # for a logarithmic one ('log100') and
            # _color_transfer_logsqrt_text reads it
            # only for a log-sqrt one ('log316'), so a
            # BT.709 source and the same content
            # tagged with an xvYCC transfer
            # ('iec61966-2-4', the extended-gamut YCC
            # transfer of IEC 61966-2-4 that HDMI
            # xvYCC camcorders and AVCHD content
            # carry) read byte-identical here
            # (measured probe: Matroska twins of the
            # same content differing only in the
            # color transfer tag, with the range,
            # primaries and matrix forced equal on
            # both, ffprobe color_transfer bt709 vs
            # iec61966-2-4 under the same FFV1 codec,
            # SAME_MEDIA_XVYCC_TRANSFER=True;
            # Matroska carries no per-stream bit rate,
            # so no line names one). Name an xvYCC
            # transfer from _color_transfer_xvycc_text,
            # after the log-sqrt suffix; any other
            # source keeps the exact old line instead
            # of inventing a transfer (an HDR source
            # keeps the HDR text _colorimetry_text
            # already gives it, a linear source keeps
            # the text _color_transfer_linear_text
            # already gives it, an sRGB source keeps
            # the text _color_transfer_srgb_text
            # already gives it, a logarithmic source
            # keeps the text _color_transfer_log_text
            # already gives it and a log-sqrt source
            # keeps the text
            # _color_transfer_logsqrt_text already
            # gives it).
            xvycc_text = _color_transfer_xvycc_text(info.get('color_transfer'))
            xvycc_suffix = f' · {xvycc_text}' if xvycc_text else ''
            # Source BT.2020 10-bit transfer
            # (fusion-media-info-bt2020-10-transfer-label):
            # probe() already kept the video stream's
            # color transfer and _colorimetry_text
            # reads it only for a wide gamut or an HDR
            # transfer (PQ/HLG),
            # _color_transfer_linear_text reads it
            # only for a linear one,
            # _color_transfer_srgb_text reads it only
            # for an sRGB one,
            # _color_transfer_log_text reads it only
            # for a logarithmic one ('log100'),
            # _color_transfer_logsqrt_text reads it
            # only for a log-sqrt one ('log316') and
            # _color_transfer_xvycc_text reads it
            # only for an xvYCC one
            # ('iec61966-2-4'), so a BT.709 source and
            # the same content tagged with a BT.2020
            # 10-bit transfer ('bt2020-10', the
            # transfer function ITU-R BT.2020 defines
            # for 10-bit sources, which 10-bit SDR
            # BT.2020 masters and broadcasts carry)
            # read byte-identical here (measured
            # probe: Matroska twins of the same
            # content differing only in the color
            # transfer tag, with the range, primaries
            # and matrix forced equal on both,
            # ffprobe color_transfer bt709 vs
            # bt2020-10 under the same FFV1 codec,
            # SAME_MEDIA_BT2020_10_TRANSFER=True;
            # Matroska carries no per-stream bit rate,
            # so no line names one). Name a BT.2020
            # 10-bit transfer from
            # _color_transfer_bt2020_10_text, after
            # the xvYCC suffix; any other source keeps
            # the exact old line instead of inventing
            # a transfer (an HDR source keeps the HDR
            # text _colorimetry_text already gives
            # it, a linear source keeps the text
            # _color_transfer_linear_text already
            # gives it, an sRGB source keeps the text
            # _color_transfer_srgb_text already gives
            # it, a logarithmic source keeps the text
            # _color_transfer_log_text already gives
            # it, a log-sqrt source keeps the text
            # _color_transfer_logsqrt_text already
            # gives it and an xvYCC source keeps the
            # text _color_transfer_xvycc_text already
            # gives it).
            bt202010_text = _color_transfer_bt2020_10_text(info.get('color_transfer'))
            bt202010_suffix = f' · {bt202010_text}' if bt202010_text else ''
            # Source BT.2020 12-bit transfer
            # (fusion-media-info-bt2020-12-transfer-label):
            # probe() already kept the video stream's
            # color transfer and _colorimetry_text
            # reads it only for a wide gamut or an HDR
            # transfer (PQ/HLG),
            # _color_transfer_linear_text reads it
            # only for a linear one,
            # _color_transfer_srgb_text reads it only
            # for an sRGB one,
            # _color_transfer_log_text reads it only
            # for a logarithmic one ('log100'),
            # _color_transfer_logsqrt_text reads it
            # only for a log-sqrt one ('log316'),
            # _color_transfer_xvycc_text reads it
            # only for an xvYCC one
            # ('iec61966-2-4') and
            # _color_transfer_bt2020_10_text reads
            # it only for a BT.2020 10-bit one
            # ('bt2020-10'), so a BT.709 source and
            # the same content tagged with a BT.2020
            # 12-bit transfer ('bt2020-12', the
            # transfer function ITU-R BT.2020 defines
            # for 12-bit sources, which 12-bit SDR
            # BT.2020 masters carry) read
            # byte-identical here (measured probe:
            # Matroska twins of the same content
            # differing only in the color transfer
            # tag, with the range, primaries and
            # matrix forced equal on both, ffprobe
            # color_transfer bt709 vs bt2020-12 under
            # the same FFV1 codec,
            # SAME_MEDIA_BT2020_12_TRANSFER=True;
            # Matroska carries no per-stream bit rate,
            # so no line names one). Name a BT.2020
            # 12-bit transfer from
            # _color_transfer_bt2020_12_text, after
            # the BT.2020 10-bit suffix; any other
            # source keeps the exact old line instead
            # of inventing a transfer (an HDR source
            # keeps the HDR text _colorimetry_text
            # already gives it, a linear source keeps
            # the text _color_transfer_linear_text
            # already gives it, an sRGB source keeps
            # the text _color_transfer_srgb_text
            # already gives it, a logarithmic source
            # keeps the text _color_transfer_log_text
            # already gives it, a log-sqrt source
            # keeps the text
            # _color_transfer_logsqrt_text already
            # gives it, an xvYCC source keeps the
            # text _color_transfer_xvycc_text already
            # gives it and a BT.2020 10-bit source
            # keeps the text
            # _color_transfer_bt2020_10_text already
            # gives it).
            bt202012_text = _color_transfer_bt2020_12_text(info.get('color_transfer'))
            bt202012_suffix = f' · {bt202012_text}' if bt202012_text else ''
            # Source BT.470 M transfer
            # (fusion-media-info-bt470m-transfer-label):
            # probe() already kept the video stream's
            # color transfer and _colorimetry_text
            # reads it only for a wide gamut or an HDR
            # transfer (PQ/HLG),
            # _color_transfer_linear_text reads it
            # only for a linear one,
            # _color_transfer_srgb_text reads it only
            # for an sRGB one,
            # _color_transfer_log_text reads it only
            # for a logarithmic one ('log100'),
            # _color_transfer_logsqrt_text reads it
            # only for a log-sqrt one ('log316'),
            # _color_transfer_xvycc_text reads it
            # only for an xvYCC one
            # ('iec61966-2-4'),
            # _color_transfer_bt2020_10_text reads
            # it only for a BT.2020 10-bit one
            # ('bt2020-10') and
            # _color_transfer_bt2020_12_text reads
            # it only for a BT.2020 12-bit one
            # ('bt2020-12'), so a BT.709 source and
            # the same content tagged with a BT.470 M
            # transfer ('bt470m', the gamma 2.2
            # transfer function of ITU-R BT.470
            # System M, which legacy NTSC/M broadcast
            # masters carry; written with the ffmpeg
            # input alias 'gamma22', ffprobe returns
            # the canonical enum-4 name 'bt470m')
            # read byte-identical here (measured
            # probe: Matroska twins of the same
            # content differing only in the color
            # transfer tag, with the range, primaries
            # and matrix forced equal on both, ffprobe
            # color_transfer bt709 vs bt470m under
            # the same FFV1 codec,
            # SAME_MEDIA_BT470M_TRANSFER=True;
            # Matroska carries no per-stream bit rate,
            # so no line names one). Name a BT.470 M
            # transfer from
            # _color_transfer_bt470m_text, after
            # the BT.2020 12-bit suffix; any other
            # source keeps the exact old line instead
            # of inventing a transfer (an HDR source
            # keeps the HDR text _colorimetry_text
            # already gives it, a linear source keeps
            # the text _color_transfer_linear_text
            # already gives it, an sRGB source keeps
            # the text _color_transfer_srgb_text
            # already gives it, a logarithmic source
            # keeps the text _color_transfer_log_text
            # already gives it, a log-sqrt source
            # keeps the text
            # _color_transfer_logsqrt_text already
            # gives it, an xvYCC source keeps the
            # text _color_transfer_xvycc_text already
            # gives it, a BT.2020 10-bit source
            # keeps the text
            # _color_transfer_bt2020_10_text already
            # gives it and a BT.2020 12-bit source
            # keeps the text
            # _color_transfer_bt2020_12_text already
            # gives it). The suffix variables are
            # named bt470m_transfer_text /
            # bt470m_transfer_suffix because
            # bt470m_text / bt470m_suffix already
            # belong to the BT.470 M primaries block
            # below (_color_primaries_bt470m_text).
            bt470m_transfer_text = _color_transfer_bt470m_text(info.get('color_transfer'))
            bt470m_transfer_suffix = f' · {bt470m_transfer_text}' if bt470m_transfer_text else ''
            # Source BT.470 BG transfer
            # (fusion-media-info-bt470bg-transfer-label):
            # probe() already kept the video stream's
            # color transfer and _colorimetry_text
            # reads it only for a wide gamut or an HDR
            # transfer (PQ/HLG),
            # _color_transfer_linear_text reads it
            # only for a linear one,
            # _color_transfer_srgb_text reads it only
            # for an sRGB one,
            # _color_transfer_log_text reads it only
            # for a logarithmic one ('log100'),
            # _color_transfer_logsqrt_text reads it
            # only for a log-sqrt one ('log316'),
            # _color_transfer_xvycc_text reads it
            # only for an xvYCC one
            # ('iec61966-2-4'),
            # _color_transfer_bt2020_10_text reads
            # it only for a BT.2020 10-bit one
            # ('bt2020-10'),
            # _color_transfer_bt2020_12_text reads
            # it only for a BT.2020 12-bit one
            # ('bt2020-12') and
            # _color_transfer_bt470m_text reads it
            # only for a BT.470 M one ('bt470m'), so
            # a BT.709 source and the same content
            # tagged with a BT.470 BG transfer
            # ('bt470bg', the gamma 2.8 transfer
            # function of ITU-R BT.470 System B/G,
            # which legacy PAL/SECAM broadcast
            # masters carry; written with the ffmpeg
            # input alias 'gamma28', ffprobe returns
            # the canonical enum-5 name 'bt470bg')
            # read byte-identical here (measured
            # probe: Matroska twins of the same
            # content differing only in the color
            # transfer tag, with the range, primaries
            # and matrix forced equal on both, ffprobe
            # color_transfer bt709 vs bt470bg under
            # the same FFV1 codec,
            # SAME_MEDIA_BT470BG_TRANSFER=True;
            # Matroska carries no per-stream bit rate,
            # so no line names one). Name a BT.470 BG
            # transfer from
            # _color_transfer_bt470bg_text, after
            # the BT.470 M transfer suffix; any other
            # source keeps the exact old line instead
            # of inventing a transfer (an HDR source
            # keeps the HDR text _colorimetry_text
            # already gives it, a linear source keeps
            # the text _color_transfer_linear_text
            # already gives it, an sRGB source keeps
            # the text _color_transfer_srgb_text
            # already gives it, a logarithmic source
            # keeps the text _color_transfer_log_text
            # already gives it, a log-sqrt source
            # keeps the text
            # _color_transfer_logsqrt_text already
            # gives it, an xvYCC source keeps the
            # text _color_transfer_xvycc_text already
            # gives it, a BT.2020 10-bit source
            # keeps the text
            # _color_transfer_bt2020_10_text already
            # gives it, a BT.2020 12-bit source
            # keeps the text
            # _color_transfer_bt2020_12_text already
            # gives it and a BT.470 M source keeps
            # the text _color_transfer_bt470m_text
            # already gives it). The suffix variables
            # are named bt470bg_transfer_text /
            # bt470bg_transfer_suffix because
            # cs_bt470bg_text / cs_bt470bg_suffix
            # already belong to the BT.470 BG matrix
            # block below
            # (_color_space_bt470bg_text) and the
            # PAL primaries read the same tag in
            # color_primaries.
            bt470bg_transfer_text = _color_transfer_bt470bg_text(info.get('color_transfer'))
            bt470bg_transfer_suffix = f' · {bt470bg_transfer_text}' if bt470bg_transfer_text else ''
            # Source SMPTE 170M transfer
            # (fusion-media-info-smpte170m-transfer-label):
            # probe() already kept the video stream's
            # color transfer and _colorimetry_text
            # reads it only for a wide gamut or an HDR
            # transfer (PQ/HLG),
            # _color_transfer_linear_text reads it
            # only for a linear one,
            # _color_transfer_srgb_text reads it only
            # for an sRGB one,
            # _color_transfer_log_text reads it only
            # for a logarithmic one ('log100'),
            # _color_transfer_logsqrt_text reads it
            # only for a log-sqrt one ('log316'),
            # _color_transfer_xvycc_text reads it
            # only for an xvYCC one
            # ('iec61966-2-4'),
            # _color_transfer_bt2020_10_text reads
            # it only for a BT.2020 10-bit one
            # ('bt2020-10'),
            # _color_transfer_bt2020_12_text reads
            # it only for a BT.2020 12-bit one
            # ('bt2020-12'),
            # _color_transfer_bt470m_text reads it
            # only for a BT.470 M one ('bt470m') and
            # _color_transfer_bt470bg_text reads it
            # only for a BT.470 BG one ('bt470bg'),
            # so a BT.709 source and the same content
            # tagged with an SMPTE 170M transfer
            # ('smpte170m', the transfer
            # characteristic of SMPTE 170M, which
            # BT.601-era SD broadcast masters carry;
            # ffmpeg accepts the name on input and
            # ffprobe returns the canonical enum-6
            # name 'smpte170m') read byte-identical
            # here (measured probe: Matroska twins of
            # the same content differing only in the
            # color transfer tag, with the range,
            # primaries and matrix forced equal on
            # both, ffprobe color_transfer bt709 vs
            # smpte170m under the same FFV1 codec,
            # SAME_MEDIA_SMPTE170M_TRANSFER=True;
            # Matroska carries no per-stream bit rate,
            # so no line names one). Name an SMPTE
            # 170M transfer from
            # _color_transfer_smpte170m_text, after
            # the BT.470 BG transfer suffix; any other
            # source keeps the exact old line instead
            # of inventing a transfer (an HDR source
            # keeps the HDR text _colorimetry_text
            # already gives it, a linear source keeps
            # the text _color_transfer_linear_text
            # already gives it, an sRGB source keeps
            # the text _color_transfer_srgb_text
            # already gives it, a logarithmic source
            # keeps the text _color_transfer_log_text
            # already gives it, a log-sqrt source
            # keeps the text
            # _color_transfer_logsqrt_text already
            # gives it, an xvYCC source keeps the
            # text _color_transfer_xvycc_text already
            # gives it, a BT.2020 10-bit source
            # keeps the text
            # _color_transfer_bt2020_10_text already
            # gives it, a BT.2020 12-bit source
            # keeps the text
            # _color_transfer_bt2020_12_text already
            # gives it, a BT.470 M source keeps the
            # text _color_transfer_bt470m_text
            # already gives it and a BT.470 BG source
            # keeps the text
            # _color_transfer_bt470bg_text already
            # gives it). The suffix variables are
            # named smpte170m_transfer_text /
            # smpte170m_transfer_suffix to stay
            # unique in the file.
            smpte170m_transfer_text = _color_transfer_smpte170m_text(info.get('color_transfer'))
            smpte170m_transfer_suffix = f' · {smpte170m_transfer_text}' if smpte170m_transfer_text else ''
            # Source SMPTE 240M transfer
            # (fusion-media-info-smpte240m-transfer-label):
            # probe() already kept the video stream's
            # color transfer and _colorimetry_text
            # reads it only for a wide gamut or an HDR
            # transfer (PQ/HLG),
            # _color_transfer_linear_text reads it
            # only for a linear one,
            # _color_transfer_srgb_text reads it only
            # for an sRGB one,
            # _color_transfer_log_text reads it only
            # for a logarithmic one ('log100'),
            # _color_transfer_logsqrt_text reads it
            # only for a log-sqrt one ('log316'),
            # _color_transfer_xvycc_text reads it
            # only for an xvYCC one
            # ('iec61966-2-4'),
            # _color_transfer_bt2020_10_text reads
            # it only for a BT.2020 10-bit one
            # ('bt2020-10'),
            # _color_transfer_bt2020_12_text reads
            # it only for a BT.2020 12-bit one
            # ('bt2020-12'),
            # _color_transfer_bt470m_text reads it
            # only for a BT.470 M one ('bt470m') and
            # _color_transfer_bt470bg_text reads it
            # only for a BT.470 BG one ('bt470bg'),
            # _color_transfer_smpte170m_text reads
            # it only for an SMPTE 170M one
            # ('smpte170m'),
            # so a BT.709 source and the same content
            # tagged with an SMPTE 240M transfer
            # ('smpte240m', the transfer
            # characteristic of SMPTE 240M, the early
            # HDTV studio / film-transfer standard;
            # ffmpeg accepts the name on input and
            # ffprobe returns the canonical enum-7
            # name 'smpte240m') read byte-identical
            # here (measured probe: Matroska twins of
            # the same content differing only in the
            # color transfer tag, with the range,
            # primaries and matrix forced equal on
            # both, ffprobe color_transfer bt709 vs
            # smpte240m under the same FFV1 codec,
            # SAME_MEDIA_SMPTE240M_TRANSFER=True;
            # Matroska carries no per-stream bit rate,
            # so no line names one). Name an SMPTE
            # 170M transfer from
            # _color_transfer_smpte240m_text, after
            # the SMPTE 170M transfer suffix; any other
            # source keeps the exact old line instead
            # of inventing a transfer (an HDR source
            # keeps the HDR text _colorimetry_text
            # already gives it, a linear source keeps
            # the text _color_transfer_linear_text
            # already gives it, an sRGB source keeps
            # the text _color_transfer_srgb_text
            # already gives it, a logarithmic source
            # keeps the text _color_transfer_log_text
            # already gives it, a log-sqrt source
            # keeps the text
            # _color_transfer_logsqrt_text already
            # gives it, an xvYCC source keeps the
            # text _color_transfer_xvycc_text already
            # gives it, a BT.2020 10-bit source
            # keeps the text
            # _color_transfer_bt2020_10_text already
            # gives it, a BT.2020 12-bit source
            # keeps the text
            # _color_transfer_bt2020_12_text already
            # gives it, a BT.470 M source keeps the
            # text _color_transfer_bt470m_text
            # already gives it and a BT.470 BG source
            # keeps the text
            # _color_transfer_bt470bg_text already
            # gives it). The suffix variables are
            # named smpte240m_transfer_text /
            # smpte240m_transfer_suffix to stay
            # unique in the file.
            smpte240m_transfer_text = _color_transfer_smpte240m_text(info.get('color_transfer'))
            smpte240m_transfer_suffix = f' · {smpte240m_transfer_text}' if smpte240m_transfer_text else ''
            # Source BT.1361 E transfer
            # (fusion-media-info-bt1361e-transfer-label):
            # probe() already kept the video stream's
            # color transfer and the twelve earlier
            # transfer helpers read it only for their
            # own tags, so a BT.709 source and the same
            # content tagged with a BT.1361 extended
            # transfer ('bt1361e', the extended colour
            # gamut transfer characteristic of ITU-R
            # BT.1361; ffmpeg accepts the name on input
            # and ffprobe returns the canonical enum-12
            # name 'bt1361e') read byte-identical here
            # (measured probe: Matroska twins of the
            # same content differing only in the color
            # transfer tag, with the range, primaries
            # and matrix forced equal on both, ffprobe
            # color_transfer bt709 vs bt1361e under the
            # same FFV1 codec,
            # SAME_MEDIA_BT1361E_TRANSFER=True;
            # Matroska carries no per-stream bit rate,
            # so no line names one). Name a BT.1361 E
            # transfer from
            # _color_transfer_bt1361e_text, after the
            # SMPTE 240M transfer suffix; any other
            # source keeps the exact old line instead
            # of inventing a transfer. The suffix
            # variables are named
            # bt1361e_transfer_text /
            # bt1361e_transfer_suffix to stay unique
            # in the file.
            bt1361e_transfer_text = _color_transfer_bt1361e_text(info.get('color_transfer'))
            bt1361e_transfer_suffix = f' · {bt1361e_transfer_text}' if bt1361e_transfer_text else ''
            # Source SMPTE 428-1 transfer
            # (fusion-media-info-smpte428-transfer-label):
            # probe() already kept the video stream's
            # color transfer and the thirteen earlier
            # transfer helpers read it only for their
            # own tags, so a BT.709 source and the same
            # content tagged with an SMPTE ST 428-1
            # transfer ('smpte428', the X'Y'Z' encoding
            # of SMPTE ST 428-1 that digital cinema
            # masters (DCDM) carry; ffmpeg accepts the
            # name on input and ffprobe returns the
            # canonical enum-17 name 'smpte428') read
            # byte-identical here (measured probe:
            # Matroska twins of the same content
            # differing only in the color transfer
            # tag, with the range, primaries and matrix
            # forced equal on both, ffprobe
            # color_transfer bt709 vs smpte428 under
            # the same FFV1 codec,
            # SAME_MEDIA_SMPTE428_TRANSFER=True;
            # Matroska carries no per-stream bit rate,
            # so no line names one). Name an SMPTE
            # 428-1 transfer from
            # _color_transfer_smpte428_text, after the
            # BT.1361 E transfer suffix; any other
            # source keeps the exact old line instead
            # of inventing a transfer. The suffix
            # variables are named
            # smpte428_transfer_text /
            # smpte428_transfer_suffix to stay unique
            # in the file (the primaries helper reads
            # the same tag string in color_primaries
            # under other names).
            smpte428_transfer_text = _color_transfer_smpte428_text(info.get('color_transfer'))
            smpte428_transfer_suffix = f' · {smpte428_transfer_text}' if smpte428_transfer_text else ''
            # Source P3 primaries
            # (fusion-media-info-p3-label): probe()
            # already kept the video stream's color
            # primaries and _colorimetry_text reads
            # them only for a BT.2020 gamut or an HDR
            # transfer, so a BT.709 source and the same
            # content tagged with P3 primaries (the
            # gamut cinema masters and phone screens
            # carry) read byte-identical here (measured
            # probe: Matroska twins of the same content
            # differing only in the color primaries
            # tag, with the range, transfer and matrix
            # forced equal on both, ffprobe
            # color_primaries bt709 vs smpte432 and
            # smpte431 under the same FFV1 codec,
            # SAME_MEDIA_P3=True and SAME_MEDIA_DCI=True;
            # Matroska carries no per-stream bit rate,
            # so no line names one). Name a P3 gamut
            # from _color_primaries_p3_text, after the
            # colorimetry suffix; any other source
            # keeps the exact old line instead of
            # inventing a gamut.
            p3_text = _color_primaries_p3_text(info.get('color_primaries'))
            p3_suffix = f' · {p3_text}' if p3_text else ''
            # Source XYZ primaries
            # (fusion-media-info-xyz-label): probe()
            # already kept the video stream's color
            # primaries and _colorimetry_text reads
            # them only for a BT.2020 gamut or an HDR
            # transfer and _color_primaries_p3_text
            # reads them only for P3, so a BT.709
            # source and the same content tagged with
            # XYZ primaries ('smpte428', the X'Y'Z'
            # primaries of SMPTE ST 428-1, the ones
            # digital cinema masters (DCDM) carry)
            # read byte-identical here (measured
            # probe: Matroska twins of the same content
            # differing only in the color primaries
            # tag, with the range, transfer and matrix
            # forced equal on both, ffprobe
            # color_primaries bt709 vs smpte428 under
            # the same FFV1 codec, SAME_MEDIA_XYZ=True;
            # Matroska carries no per-stream bit rate,
            # so no line names one). Name an XYZ gamut
            # from _color_primaries_xyz_text, after the
            # P3 suffix; any other source keeps the
            # exact old line instead of inventing a
            # gamut.
            xyz_text = _color_primaries_xyz_text(info.get('color_primaries'))
            xyz_suffix = f' · {xyz_text}' if xyz_text else ''
            # Source film primaries
            # (fusion-media-info-film-label): probe()
            # already kept the video stream's color
            # primaries and _colorimetry_text reads
            # them only for a BT.2020 gamut or an HDR
            # transfer, _color_primaries_p3_text reads
            # them only for P3 and
            # _color_primaries_xyz_text reads them
            # only for XYZ, so a BT.709 source and
            # the same content tagged with generic
            # film primaries ('film', the generic film
            # primaries film scan masters carry) read
            # byte-identical here (measured probe:
            # Matroska twins of the same content
            # differing only in the color primaries
            # tag, with the range, transfer and matrix
            # forced equal on both, ffprobe
            # color_primaries bt709 vs film under the
            # same FFV1 codec, SAME_MEDIA_FILM=True;
            # Matroska carries no per-stream bit rate,
            # so no line names one). Name a film gamut
            # from _color_primaries_film_text, after
            # the XYZ suffix; any other source keeps
            # the exact old line instead of inventing
            # a gamut.
            film_text = _color_primaries_film_text(info.get('color_primaries'))
            film_suffix = f' · {film_text}' if film_text else ''
            # Source NTSC primaries
            # (fusion-media-info-ntsc-label): probe()
            # already kept the video stream's color
            # primaries and _colorimetry_text reads
            # them only for a BT.2020 gamut or an HDR
            # transfer, _color_primaries_p3_text reads
            # them only for P3,
            # _color_primaries_xyz_text reads them
            # only for XYZ and
            # _color_primaries_film_text reads them
            # only for film, so a BT.709 source and
            # the same content tagged with NTSC
            # primaries ('smpte170m', the SMPTE 170M /
            # NTSC primaries analog SD captures and
            # NTSC masters carry) read byte-identical
            # here (measured probe: Matroska twins of
            # the same content differing only in the
            # color primaries tag, with the range,
            # transfer and matrix forced equal on
            # both, ffprobe color_primaries bt709 vs
            # smpte170m under the same FFV1 codec,
            # SAME_MEDIA_NTSC=True; Matroska carries
            # no per-stream bit rate, so no line names
            # one). Name an NTSC gamut from
            # _color_primaries_ntsc_text, after the
            # film suffix; any other source keeps the
            # exact old line instead of inventing a
            # gamut.
            ntsc_text = _color_primaries_ntsc_text(info.get('color_primaries'))
            ntsc_suffix = f' · {ntsc_text}' if ntsc_text else ''
            # Source PAL primaries
            # (fusion-media-info-pal-label): probe()
            # already kept the video stream's color
            # primaries and _colorimetry_text reads
            # them only for a BT.2020 gamut or an HDR
            # transfer, _color_primaries_p3_text reads
            # them only for P3,
            # _color_primaries_xyz_text reads them
            # only for XYZ,
            # _color_primaries_film_text reads them
            # only for film and
            # _color_primaries_ntsc_text reads them
            # only for NTSC, so a BT.709 source and
            # the same content tagged with PAL
            # primaries ('bt470bg', the BT.470 B/G
            # primaries European SD PAL/SECAM captures
            # and PAL masters carry) read byte-identical
            # here (measured probe: Matroska twins of
            # the same content differing only in the
            # color primaries tag, with the range,
            # transfer and matrix forced equal on
            # both, ffprobe color_primaries bt709 vs
            # bt470bg under the same FFV1 codec,
            # SAME_MEDIA_PAL=True; Matroska carries
            # no per-stream bit rate, so no line names
            # one). Name a PAL gamut from
            # _color_primaries_pal_text, after the
            # NTSC suffix; any other source keeps the
            # exact old line instead of inventing a
            # gamut.
            pal_text = _color_primaries_pal_text(info.get('color_primaries'))
            pal_suffix = f' · {pal_text}' if pal_text else ''
            # Source BT.470 M primaries
            # (fusion-media-info-bt470m-label): probe()
            # already kept the video stream's color
            # primaries and _colorimetry_text reads
            # them only for a BT.2020 gamut or an HDR
            # transfer, _color_primaries_p3_text reads
            # them only for P3,
            # _color_primaries_xyz_text reads them
            # only for XYZ,
            # _color_primaries_film_text reads them
            # only for film,
            # _color_primaries_ntsc_text reads them
            # only for NTSC and
            # _color_primaries_pal_text reads them
            # only for PAL, so a BT.709 source and
            # the same content tagged with BT.470 M
            # primaries ('bt470m', the BT.470 System M
            # primaries old US analog captures and
            # archived masters tagged with that label
            # carry) read byte-identical here (measured
            # probe: Matroska twins of the same content
            # differing only in the color primaries
            # tag, with the range, transfer and matrix
            # forced equal on both, ffprobe
            # color_primaries bt709 vs bt470m under
            # the same FFV1 codec,
            # SAME_MEDIA_BT470M=True; Matroska carries
            # no per-stream bit rate, so no line names
            # one). Name a BT.470 M gamut from
            # _color_primaries_bt470m_text, after the
            # PAL suffix; any other source keeps the
            # exact old line instead of inventing a
            # gamut.
            bt470m_text = _color_primaries_bt470m_text(info.get('color_primaries'))
            bt470m_suffix = f' · {bt470m_text}' if bt470m_text else ''
            # Source SMPTE 240M primaries
            # (fusion-media-info-smpte240m-label): probe()
            # already kept the video stream's color
            # primaries and _colorimetry_text reads
            # them only for a BT.2020 gamut or an HDR
            # transfer, _color_primaries_p3_text reads
            # them only for P3,
            # _color_primaries_xyz_text reads them
            # only for XYZ,
            # _color_primaries_film_text reads them
            # only for film,
            # _color_primaries_ntsc_text reads them
            # only for NTSC,
            # _color_primaries_pal_text reads them
            # only for PAL and
            # _color_primaries_bt470m_text reads them
            # only for BT.470 M, so a BT.709 source and
            # the same content tagged with SMPTE 240M
            # primaries ('smpte240m', the primaries of
            # the early HDTV standard SMPTE 240M, the
            # 1125-line system modern HD descends
            # from, that early HD masters and archived
            # transfers tagged with that label carry)
            # read byte-identical here (measured
            # probe: Matroska twins of the same content
            # differing only in the color primaries
            # tag, with the range, transfer and matrix
            # forced equal on both, ffprobe
            # color_primaries bt709 vs smpte240m under
            # the same FFV1 codec,
            # SAME_MEDIA_SMPTE240M=True; Matroska carries
            # no per-stream bit rate, so no line names
            # one). Name a SMPTE 240M gamut from
            # _color_primaries_smpte240m_text, after the
            # BT.470 M suffix; any other source keeps
            # the exact old line instead of inventing a
            # gamut.
            smpte240m_text = _color_primaries_smpte240m_text(info.get('color_primaries'))
            smpte240m_suffix = f' · {smpte240m_text}' if smpte240m_text else ''
            # Source EBU Tech 3213 primaries
            # (fusion-media-info-ebu3213-label): probe()
            # already kept the video stream's color
            # primaries and _colorimetry_text reads
            # them only for a BT.2020 gamut or an HDR
            # transfer, _color_primaries_p3_text reads
            # them only for P3,
            # _color_primaries_xyz_text reads them
            # only for XYZ,
            # _color_primaries_film_text reads them
            # only for film,
            # _color_primaries_ntsc_text reads them
            # only for NTSC,
            # _color_primaries_pal_text reads them
            # only for PAL,
            # _color_primaries_bt470m_text reads them
            # only for BT.470 M and
            # _color_primaries_smpte240m_text reads
            # them only for SMPTE 240M, so a BT.709
            # source and the same content tagged with
            # EBU Tech 3213 primaries ('ebu3213', the
            # primaries of the EBU Tech 3213 standard
            # that classic European broadcasts and
            # masters and archived transfers tagged
            # with that label carry) read
            # byte-identical here (measured probe:
            # Matroska twins of the same content
            # differing only in the color primaries
            # tag, with the range, transfer and matrix
            # forced equal on both, ffprobe
            # color_primaries bt709 vs ebu3213 under
            # the same FFV1 codec,
            # SAME_MEDIA_EBU3213=True; Matroska carries
            # no per-stream bit rate, so no line names
            # one). Name an EBU Tech 3213 gamut from
            # _color_primaries_ebu3213_text, after the
            # SMPTE 240M suffix; any other source keeps
            # the exact old line instead of inventing a
            # gamut.
            ebu3213_text = _color_primaries_ebu3213_text(info.get('color_primaries'))
            ebu3213_suffix = f' · {ebu3213_text}' if ebu3213_text else ''
            # Source color space
            # (fusion-media-info-colorspace-label): probe()
            # did not ask ffprobe for the video stream's
            # color space (its matrix coefficients), and
            # this info line named only the coded size,
            # duration, rate, audio presence, codecs,
            # channels, sample rate, bit rates, rotation,
            # display aspect, color range and colorimetry,
            # so an untagged (BT.709) source and the same
            # source tagged with a BT.2020 matrix
            # ('bt2020nc', the non-constant-luminance
            # matrix every player uses to decode a BT.2020
            # source's components) read byte-identical here
            # (measured probe: stream-copy twins differing
            # only in the color space tag, ffprobe
            # color_space unknown vs bt2020nc, probe dicts
            # with no color_space key at all,
            # SAME_MEDIA=True). Name a BT.2020 matrix from
            # _color_space_text, after the colorimetry
            # suffix; a BT.709 or untagged source keeps the
            # exact old line instead of inventing a space.
            color_space_text = _color_space_text(info.get('color_space'))
            color_space_suffix = f' · {color_space_text}' if color_space_text else ''
            # Source ICtCp color space
            # (fusion-media-info-ictcp-label): probe()
            # already kept the video stream's color
            # space and _color_space_text reads it
            # only for a BT.2020 matrix, so an untagged
            # source and the same source tagged with
            # the ICtCp matrix ('ictcp', the
            # constant-intensity matrix of BT.2100,
            # the one Dolby Vision masters carry) read
            # byte-identical here (measured probe:
            # stream-copy twins differing only in the
            # color space tag, ffprobe color_space
            # empty vs ictcp, SAME_MEDIA_ICTCP=True).
            # Name an ICtCp matrix from
            # _color_space_ictcp_text, after the color
            # space suffix; any other source keeps the
            # exact old line instead of inventing a
            # color space.
            ictcp_text = _color_space_ictcp_text(info.get('color_space'))
            ictcp_suffix = f' · {ictcp_text}' if ictcp_text else ''
            # Source YCgCo color space
            # (fusion-media-info-ycgco-label): probe()
            # already kept the video stream's color
            # space and _color_space_text reads it
            # only for a BT.2020 matrix and
            # _color_space_ictcp_text reads it only
            # for ICtCp, so a BT.709 source and the
            # same content tagged with the YCgCo
            # matrix ('smpte2085', the YCgCo color
            # model of SMPTE ST 2085, the one lossless
            # and high-bit-depth studio masters and
            # screen-content workflows tagged YCgCo
            # carry) read byte-identical here
            # (measured probe: Matroska twins of the
            # same content differing only in the color
            # space tag, with the range, primaries and
            # transfer forced equal on both, ffprobe
            # color_space bt709 vs smpte2085 under the
            # same FFV1 codec, SAME_MEDIA_YCGCO=True;
            # Matroska carries no per-stream bit rate,
            # so no line names one). Name a YCgCo matrix
            # from _color_space_ycgco_text, after the
            # ICtCp suffix; any other source keeps the
            # exact old line instead of inventing a
            # color space (a BT.2020 source keeps the
            # text _color_space_text already gives it,
            # and an ICtCp source keeps the text
            # _color_space_ictcp_text already gives
            # it).
            ycgco_text = _color_space_ycgco_text(info.get('color_space'))
            ycgco_suffix = f' · {ycgco_text}' if ycgco_text else ''
            # Source BT.601 color space
            # (fusion-media-info-bt601-label): probe()
            # already kept the video stream's color
            # space and _color_space_text reads it
            # only for a BT.2020 matrix,
            # _color_space_ictcp_text reads it only
            # for ICtCp and _color_space_ycgco_text
            # reads it only for YCgCo, so a BT.709
            # source and the same content tagged with
            # the BT.601 matrix ('smpte170m', the
            # SMPTE 170M matrix of BT.601 standard-
            # definition sources, the one SD captures,
            # DVD-era masters and legacy broadcast
            # material tagged BT.601 carry) read
            # byte-identical here (measured probe:
            # Matroska twins of the same content
            # differing only in the color space tag,
            # with the range, primaries and transfer
            # forced equal on both, ffprobe
            # color_space bt709 vs smpte170m under
            # the same FFV1 codec, SAME_MEDIA_BT601=True;
            # Matroska carries no per-stream bit rate,
            # so no line names one). Name a BT.601
            # matrix from _color_space_bt601_text,
            # after the YCgCo suffix; any other source
            # keeps the exact old line instead of
            # inventing a color space (a BT.2020
            # source keeps the text _color_space_text
            # already gives it, an ICtCp source keeps
            # the text _color_space_ictcp_text already
            # gives it, and a YCgCo source keeps the
            # text _color_space_ycgco_text already
            # gives it).
            bt601_text = _color_space_bt601_text(info.get('color_space'))
            bt601_suffix = f' · {bt601_text}' if bt601_text else ''
            # Source SMPTE 240M color space
            # (fusion-media-info-smpte240m-matrix-label):
            # probe() already kept the video stream's
            # color space and _color_space_text reads
            # it only for a BT.2020 matrix,
            # _color_space_ictcp_text reads it only
            # for ICtCp, _color_space_ycgco_text reads
            # it only for YCgCo and
            # _color_space_bt601_text reads it only
            # for BT.601, so a BT.709 source and the
            # same content tagged with the SMPTE 240M
            # matrix ('smpte240m', the matrix
            # coefficients of SMPTE ST 240M, the early
            # HDTV standard, the 1125-line system
            # modern HD descends from, that early HD
            # masters and archived transfers tagged
            # with that label carry) read
            # byte-identical here (measured probe:
            # Matroska twins of the same content
            # differing only in the color space tag,
            # with the range, primaries and transfer
            # forced equal on both, ffprobe
            # color_space bt709 vs smpte240m under
            # the same FFV1 codec,
            # SAME_MEDIA_SMPTE240M_MATRIX=True;
            # Matroska carries no per-stream bit rate,
            # so no line names one). Name a SMPTE 240M
            # matrix from
            # _color_space_smpte240m_text, after the
            # BT.601 suffix; any other source keeps
            # the exact old line instead of inventing
            # a color space (a BT.2020 source keeps
            # the text _color_space_text already gives
            # it, an ICtCp source keeps the text
            # _color_space_ictcp_text already gives
            # it, a YCgCo source keeps the text
            # _color_space_ycgco_text already gives
            # it, and a BT.601 source keeps the text
            # _color_space_bt601_text already gives
            # it). The SMPTE 240M primaries are a
            # separate tag, already named by their
            # own suffix earlier in this line.
            cs_smpte240m_text = _color_space_smpte240m_text(info.get('color_space'))
            cs_smpte240m_suffix = f' · {cs_smpte240m_text}' if cs_smpte240m_text else ''
            # Source FCC color space
            # (fusion-media-info-fcc-matrix-label):
            # probe() already kept the video stream's
            # color space and _color_space_text reads
            # it only for a BT.2020 matrix,
            # _color_space_ictcp_text reads it only
            # for ICtCp, _color_space_ycgco_text reads
            # it only for YCgCo,
            # _color_space_bt601_text reads it only
            # for BT.601 and
            # _color_space_smpte240m_text reads it
            # only for SMPTE 240M, so a BT.709 source
            # and the same content tagged with the FCC
            # matrix ('fcc', the matrix coefficients
            # of the FCC 73.682 primaries, the 1953
            # NTSC broadcast standard of the United
            # States Federal Communications Commission,
            # that early color television masters and
            # archived broadcast transfers tagged with
            # that label carry) read byte-identical
            # here (measured probe: Matroska twins of
            # the same content differing only in the
            # color space tag, with the range,
            # primaries and transfer forced equal on
            # both, ffprobe color_space bt709 vs fcc
            # under the same FFV1 codec,
            # SAME_MEDIA_FCC_MATRIX=True; Matroska
            # carries no per-stream bit rate, so no
            # line names one). Name an FCC matrix from
            # _color_space_fcc_text, after the SMPTE
            # 240M matrix suffix; any other source
            # keeps the exact old line instead of
            # inventing a color space (a BT.2020 source
            # keeps the text _color_space_text already
            # gives it, an ICtCp source keeps the text
            # _color_space_ictcp_text already gives it,
            # a YCgCo source keeps the text
            # _color_space_ycgco_text already gives
            # it, a BT.601 source keeps the text
            # _color_space_bt601_text already gives it
            # and a SMPTE 240M source keeps the text
            # _color_space_smpte240m_text already
            # gives it).
            cs_fcc_text = _color_space_fcc_text(info.get('color_space'))
            cs_fcc_suffix = f' · {cs_fcc_text}' if cs_fcc_text else ''
            # Source BT.470 BG color space
            # (fusion-media-info-bt470bg-matrix-label):
            # probe() already kept the video stream's
            # color space and _color_space_text reads
            # it only for a BT.2020 matrix,
            # _color_space_ictcp_text reads it only
            # for ICtCp, _color_space_ycgco_text reads
            # it only for YCgCo,
            # _color_space_bt601_text reads it only
            # for BT.601, _color_space_smpte240m_text
            # reads it only for SMPTE 240M and
            # _color_space_fcc_text reads it only for
            # FCC, so a BT.709 source and the same
            # content tagged with the BT.470 BG matrix
            # ('bt470bg', the matrix coefficients of
            # BT.470 System B/G, the PAL/SECAM
            # standard-definition broadcast system,
            # that PAL/SECAM SD masters, European
            # broadcast archives and legacy transfers
            # tagged with that label carry) read
            # byte-identical here (measured probe:
            # Matroska twins of the same content
            # differing only in the color space tag,
            # with the range, primaries and transfer
            # forced equal on both, ffprobe
            # color_space bt709 vs bt470bg under the
            # same FFV1 codec,
            # SAME_MEDIA_BT470BG_MATRIX=True; Matroska
            # carries no per-stream bit rate, so no
            # line names one). Name a BT.470 BG matrix
            # from _color_space_bt470bg_text, after the
            # FCC matrix suffix; any other source keeps
            # the exact old line instead of inventing a
            # color space (a BT.2020 source keeps the
            # text _color_space_text already gives it,
            # an ICtCp source keeps the text
            # _color_space_ictcp_text already gives it,
            # a YCgCo source keeps the text
            # _color_space_ycgco_text already gives
            # it, a BT.601 source keeps the text
            # _color_space_bt601_text already gives it,
            # a SMPTE 240M source keeps the text
            # _color_space_smpte240m_text already gives
            # it and an FCC source keeps the text
            # _color_space_fcc_text already gives it).
            cs_bt470bg_text = _color_space_bt470bg_text(info.get('color_space'))
            cs_bt470bg_suffix = f' · {cs_bt470bg_text}' if cs_bt470bg_text else ''
            # Source chroma-derived NC color space
            # (fusion-media-info-chroma-derived-nc-matrix-label):
            # probe() already kept the video stream's
            # color space and _color_space_text reads
            # it only for a BT.2020 matrix,
            # _color_space_ictcp_text reads it only
            # for ICtCp, _color_space_ycgco_text reads
            # it only for YCgCo,
            # _color_space_bt601_text reads it only
            # for BT.601, _color_space_smpte240m_text
            # reads it only for SMPTE 240M,
            # _color_space_fcc_text reads it only for
            # FCC and _color_space_bt470bg_text reads
            # it only for BT.470 BG, so a BT.709
            # source and the same content tagged with
            # a chroma-derived NC matrix
            # ('chroma-derived-nc', the matrix an
            # encoder derives from the source's
            # tagged RGB primaries instead of a named
            # standard matrix, that files re-encoded
            # from RGB masters without a standard
            # matrix tag carry) read byte-identical
            # here (measured probe: Matroska twins of
            # the same content differing only in the
            # color space tag, with the range,
            # primaries and transfer forced equal on
            # both, ffprobe color_space bt709 vs
            # chroma-derived-nc under the same FFV1
            # codec, SAME_MEDIA_CHROMA_DERIVED_NC_MATRIX=True;
            # Matroska carries no per-stream bit
            # rate, so no line names one). Name a
            # chroma-derived NC matrix from
            # _color_space_chroma_derived_nc_text,
            # after the BT.470 BG matrix suffix; any
            # other source keeps the exact old line
            # instead of inventing a color space (a
            # BT.2020 source keeps the text
            # _color_space_text already gives it, an
            # ICtCp source keeps the text
            # _color_space_ictcp_text already gives
            # it, a YCgCo source keeps the text
            # _color_space_ycgco_text already gives
            # it, a BT.601 source keeps the text
            # _color_space_bt601_text already gives
            # it, a SMPTE 240M source keeps the text
            # _color_space_smpte240m_text already
            # gives it, an FCC source keeps the text
            # _color_space_fcc_text already gives it
            # and a BT.470 BG source keeps the text
            # _color_space_bt470bg_text already
            # gives it).
            cs_cdn_text = _color_space_chroma_derived_nc_text(info.get('color_space'))
            cs_cdn_suffix = f' · {cs_cdn_text}' if cs_cdn_text else ''
            # Source chroma-derived C color space
            # (fusion-media-info-chroma-derived-c-matrix-label):
            # probe() already kept the video stream's
            # color space and _color_space_text reads
            # it only for a BT.2020 matrix,
            # _color_space_ictcp_text reads it only
            # for ICtCp, _color_space_ycgco_text reads
            # it only for YCgCo,
            # _color_space_bt601_text reads it only
            # for BT.601, _color_space_smpte240m_text
            # reads it only for SMPTE 240M,
            # _color_space_fcc_text reads it only for
            # FCC, _color_space_bt470bg_text reads it
            # only for BT.470 BG and
            # _color_space_chroma_derived_nc_text
            # reads it only for the chroma-derived NC
            # matrix, so a BT.709 source and the same
            # content tagged with a chroma-derived C
            # matrix ('chroma-derived-c', the matrix
            # an encoder derives from the source's
            # tagged RGB primaries with constant
            # luminance instead of a named standard
            # matrix) read byte-identical here
            # (measured probe: Matroska twins of the
            # same content differing only in the
            # color space tag, with the range,
            # primaries and transfer forced equal on
            # both, ffprobe color_space bt709 vs
            # chroma-derived-c under the same FFV1
            # codec, SAME_MEDIA_CHROMA_DERIVED_C_MATRIX=True;
            # Matroska carries no per-stream bit
            # rate, so no line names one). Name a
            # chroma-derived C matrix from
            # _color_space_chroma_derived_c_text,
            # after the chroma-derived NC matrix
            # suffix; any other source keeps the exact
            # old line instead of inventing a color
            # space (a BT.2020 source keeps the text
            # _color_space_text already gives it, an
            # ICtCp source keeps the text
            # _color_space_ictcp_text already gives
            # it, a YCgCo source keeps the text
            # _color_space_ycgco_text already gives
            # it, a BT.601 source keeps the text
            # _color_space_bt601_text already gives
            # it, a SMPTE 240M source keeps the text
            # _color_space_smpte240m_text already
            # gives it, an FCC source keeps the text
            # _color_space_fcc_text already gives it,
            # a BT.470 BG source keeps the text
            # _color_space_bt470bg_text already
            # gives it and a chroma-derived NC source
            # keeps the text
            # _color_space_chroma_derived_nc_text
            # already gives it).
            cs_cd_text = _color_space_chroma_derived_c_text(info.get('color_space'))
            cs_cd_suffix = f' · {cs_cd_text}' if cs_cd_text else ''
            # Source GBR color space
            # (fusion-media-info-gbr-matrix-label):
            # probe() already kept the video stream's
            # color space and _color_space_text reads
            # it only for a BT.2020 matrix,
            # _color_space_ictcp_text reads it only
            # for ICtCp, _color_space_ycgco_text reads
            # it only for YCgCo,
            # _color_space_bt601_text reads it only
            # for BT.601, _color_space_smpte240m_text
            # reads it only for SMPTE 240M,
            # _color_space_fcc_text reads it only for
            # FCC, _color_space_bt470bg_text reads it
            # only for BT.470 BG,
            # _color_space_chroma_derived_nc_text
            # reads it only for the chroma-derived NC
            # matrix and
            # _color_space_chroma_derived_c_text
            # reads it only for the chroma-derived C
            # matrix, so a BT.709 source and the same
            # content tagged with the GBR matrix
            # ('gbr', the identity matrix ffprobe
            # reports for the 'rgb' color space: no
            # YUV conversion at all, the coded samples
            # are the RGB components themselves in
            # GBR order) read byte-identical here
            # (measured probe: Matroska twins of the
            # same content differing only in the
            # color space tag, with the range,
            # primaries and transfer forced equal on
            # both, ffprobe color_space bt709 vs gbr
            # under the same FFV1 codec,
            # SAME_MEDIA_GBR_MATRIX=True; Matroska
            # carries no per-stream bit rate, so no
            # line names one). Name a GBR matrix from
            # _color_space_gbr_text, after the
            # chroma-derived C matrix suffix; any
            # other source keeps the exact old line
            # instead of inventing a color space (a
            # BT.2020 source keeps the text
            # _color_space_text already gives it, an
            # ICtCp source keeps the text
            # _color_space_ictcp_text already gives
            # it, a YCgCo source keeps the text
            # _color_space_ycgco_text already gives
            # it, a BT.601 source keeps the text
            # _color_space_bt601_text already gives
            # it, a SMPTE 240M source keeps the text
            # _color_space_smpte240m_text already
            # gives it, an FCC source keeps the text
            # _color_space_fcc_text already gives it,
            # a BT.470 BG source keeps the text
            # _color_space_bt470bg_text already
            # gives it, a chroma-derived NC source
            # keeps the text
            # _color_space_chroma_derived_nc_text
            # already gives it and a chroma-derived C
            # source keeps the text
            # _color_space_chroma_derived_c_text
            # already gives it).
            cs_gbr_text = _color_space_gbr_text(info.get('color_space'))
            cs_gbr_suffix = f' · {cs_gbr_text}' if cs_gbr_text else ''
            # Source pixel format
            # (fusion-media-info-pixfmt-label): probe()
            # did not ask ffprobe for the video stream's
            # pixel format, and this info line named only
            # the coded size, duration, rate, audio
            # presence, codecs, channels, sample rate, bit
            # rates, rotation, display aspect, color range,
            # colorimetry and color space, so an 8-bit
            # source and the same content at 10 bits per
            # component ('yuv420p10le', the depth HDR and
            # high-quality masters are delivered in, which
            # an 8-bit render truncates) read byte-identical
            # here (measured probe: Matroska twins of the
            # same content differing only in the encoded
            # pixel format, ffprobe pix_fmt yuv420p vs
            # yuv420p10le, probe dicts with no pix_fmt key
            # at all, SAME_MEDIA=True; Matroska carries no
            # per-stream bit rate, so neither line names
            # one). Name a depth over 8 bits from
            # _pix_fmt_text, after the color space suffix;
            # an 8-bit source keeps the exact old line
            # instead of inventing a depth.
            pix_fmt_text = _pix_fmt_text(info.get('pix_fmt'))
            pix_fmt_suffix = f' · {pix_fmt_text}' if pix_fmt_text else ''
            # Source field order
            # (fusion-media-info-field-order-label): probe()
            # did not ask ffprobe for the video stream's
            # field order, and this info line named only
            # the coded size, duration, rate, audio
            # presence, codecs, channels, sample rate, bit
            # rates, rotation, display aspect, color range,
            # colorimetry, color space and pixel format
            # depth, so a progressive source and the same
            # content encoded interlaced (broadcast and
            # archival footage, which a progressive render
            # mishandles without deinterlacing) read
            # byte-identical here (measured probe: Matroska
            # twins of the same content differing only in
            # the encoded field order, ffprobe field_order
            # progressive vs tb, probe dicts with no
            # field_order key at all, SAME_MEDIA=True;
            # Matroska carries no per-stream bit rate, so
            # neither line names one). Name an interlaced
            # scan from _field_order_text, after the pixel
            # format suffix; a progressive source keeps the
            # exact old line instead of inventing a scan.
            field_order_text = _field_order_text(info.get('field_order'))
            field_order_suffix = f' · {field_order_text}' if field_order_text else ''
            # Source bottom-field-first dominance
            # (fusion-media-info-bottom-field-label):
            # probe() already kept the video stream's
            # field order and _field_order_text names
            # every interlaced order the same
            # ('entrelazado'), so a top-field-first
            # source and the same content encoded
            # bottom-field-first (field dominance
            # decides how a deinterlacer must weave
            # the fields; the wrong dominance swaps
            # them and the motion judders) read
            # byte-identical here (measured probe:
            # Matroska twins of the same content
            # differing only in the encoded field
            # order, ffprobe field_order tb vs bt
            # under the same libx264 codec,
            # SAME_MEDIA_BOTTOM_FIELD=True; Matroska
            # carries no per-stream bit rate, so
            # neither line names one). Name a
            # bottom-field-first dominance from
            # _field_order_bottom_text, after the
            # field order suffix; a top-first or
            # progressive source keeps the exact old
            # line instead of inventing a dominance.
            bottom_field_text = _field_order_bottom_text(info.get('field_order'))
            bottom_field_suffix = f' · {bottom_field_text}' if bottom_field_text else ''
            # Source alpha plane
            # (fusion-media-info-alpha-label): probe()
            # already kept the video stream's pix_fmt and
            # this info line named its depth through
            # _pix_fmt_text, but that helper discards the
            # alpha component of the format name, and the
            # line named only the coded size, duration,
            # rate, audio presence, codecs, channels,
            # sample rate, bit rates, rotation, display
            # aspect, color range, colorimetry, color
            # space, pixel format depth and scan, so an
            # opaque source and the same content encoded
            # with an alpha plane (overlays and lower
            # thirds, which a render must composite
            # instead of flattening) read byte-identical
            # here (measured probe: Matroska twins of
            # the same content differing only in the
            # coded pixel format, ffprobe pix_fmt yuv420p
            # vs yuva420p under the same FFV1 codec,
            # SAME_MEDIA=True; Matroska carries no
            # per-stream bit rate, so neither line names
            # one). Name an alpha plane from
            # _pix_fmt_alpha_text, after the field order
            # suffix; an opaque source keeps the exact
            # old line instead of inventing transparency.
            alpha_text = _pix_fmt_alpha_text(info.get('pix_fmt'))
            alpha_suffix = f' · {alpha_text}' if alpha_text else ''
            # Source chroma subsampling
            # (fusion-media-info-chroma-label): probe()
            # already kept the video stream's pix_fmt and
            # this info line named its depth through
            # _pix_fmt_text and its alpha plane through
            # _pix_fmt_alpha_text, but both helpers discard
            # the chroma subsampling the middle digits of
            # the format name carry, and the line named
            # only the coded size, duration, rate, audio
            # presence, codecs, channels, sample rate, bit
            # rates, rotation, display aspect, color range,
            # colorimetry, color space, pixel format depth,
            # scan and alpha plane, so a 4:2:0 source and
            # the same content encoded 4:2:2 or 4:4:4
            # (camera and master formats that keep the
            # chroma resolution a 4:2:0 render throws
            # away) read byte-identical here (measured
            # probe: Matroska twins of the same content
            # differing only in the coded pixel format,
            # ffprobe pix_fmt yuv420p vs yuv422p and
            # yuv444p under the same FFV1 codec,
            # SAME_MEDIA_422=True, SAME_MEDIA_444=True;
            # Matroska carries no per-stream bit rate, so
            # no line names one). Name a subsampling
            # richer than 4:2:0 from _pix_fmt_chroma_text,
            # after the alpha suffix; a 4:2:0 source keeps
            # the exact old line instead of inventing a
            # subsampling.
            chroma_text = _pix_fmt_chroma_text(info.get('pix_fmt'))
            chroma_suffix = f' · {chroma_text}' if chroma_text else ''
            # Source 4:1:1 chroma subsampling
            # (fusion-media-info-chroma411-label): probe()
            # already kept the video stream's pix_fmt and
            # _pix_fmt_chroma_text names only a subsampling
            # richer than 4:2:0 from it, so a 4:1:1 source
            # (the DV NTSC sampling) and a 4:2:0 one read
            # byte-identical here (measured probe: Matroska
            # twins of the same content differing only in
            # the coded pixel format, ffprobe pix_fmt
            # yuv420p vs yuv411p under the same FFV1 codec,
            # SAME_MEDIA_411=True; Matroska carries no
            # per-stream bit rate, so no line names one).
            # Name a 4:1:1 subsampling from
            # _pix_fmt_chroma411_text, after the chroma
            # suffix; any other source keeps the exact old
            # line instead of inventing a subsampling.
            chroma411_text = _pix_fmt_chroma411_text(info.get('pix_fmt'))
            chroma411_suffix = f' · {chroma411_text}' if chroma411_text else ''
            # Source 4:4:0 chroma subsampling
            # (fusion-media-info-chroma440-label): probe()
            # already kept the video stream's pix_fmt and
            # _pix_fmt_chroma_text names only a subsampling
            # richer than 4:2:0 in both axes at once from
            # it, so a 4:4:0 source and a 4:2:0 one read
            # byte-identical here (measured probe: Matroska
            # twins of the same content differing only in
            # the coded pixel format, ffprobe pix_fmt
            # yuv420p vs yuv440p under the same FFV1 codec,
            # SAME_MEDIA_440=True; Matroska carries no
            # per-stream bit rate, so no line names one).
            # Name a 4:4:0 subsampling from
            # _pix_fmt_chroma440_text, after the chroma411
            # suffix; any other source keeps the exact old
            # line instead of inventing a subsampling.
            chroma440_text = _pix_fmt_chroma440_text(info.get('pix_fmt'))
            chroma440_suffix = f' · {chroma440_text}' if chroma440_text else ''
            # Source 4:1:0 chroma subsampling
            # (fusion-media-info-chroma410-label): probe()
            # already kept the video stream's pix_fmt and
            # _pix_fmt_chroma_text names only a subsampling
            # richer than 4:2:0 from it, so a 4:1:0 source
            # and a 4:2:0 one read byte-identical here
            # (measured probe: Matroska twins of the same
            # content differing only in the coded pixel
            # format, ffprobe pix_fmt yuv420p vs yuv410p
            # under the same FFV1 codec, SAME_MEDIA_410=True;
            # Matroska carries no per-stream bit rate, so
            # no line names one). Name a 4:1:0 subsampling
            # from _pix_fmt_chroma410_text, after the
            # chroma440 suffix; any other source keeps the
            # exact old line instead of inventing one.
            chroma410_text = _pix_fmt_chroma410_text(info.get('pix_fmt'))
            chroma410_suffix = f' · {chroma410_text}' if chroma410_text else ''
            # Source monochrome format
            # (fusion-media-info-gray-label): probe()
            # already kept the video stream's pix_fmt and
            # every helper reads only depth, alpha or
            # chroma digits out of it, so a monochrome
            # source and a color one read byte-identical
            # here (measured probe: Matroska twins of the
            # same content differing only in the coded
            # pixel format, with the color range forced
            # equal on both so the range suffix cannot
            # tell them apart, ffprobe pix_fmt yuv420p vs
            # gray under the same FFV1 codec,
            # SAME_MEDIA_GRAY=True; Matroska carries no
            # per-stream bit rate, so no line names one).
            # Name a monochrome source from
            # _pix_fmt_gray_text, after the chroma410
            # suffix; any other source keeps the exact
            # old line instead of inventing one.
            gray_text = _pix_fmt_gray_text(info.get('pix_fmt'))
            gray_suffix = f' · {gray_text}' if gray_text else ''
            # Source RGB format
            # (fusion-media-info-rgb-label): probe()
            # already kept the video stream's pix_fmt and
            # every helper reads only depth, alpha, chroma
            # digits or the gray family out of it, so an
            # RGB source and a YUV one read byte-identical
            # here (measured probe: Matroska twins of the
            # same content differing only in the coded
            # pixel format, with the color range forced
            # equal on both so the range suffix cannot
            # tell them apart, ffprobe pix_fmt yuv420p vs
            # bgr0 -- the pix_fmt FFV1 stores a requested
            # rgb24 or gbrp in -- under the same FFV1
            # codec, SAME_MEDIA_RGB=True; a requested
            # rgb48le stores as gbrp16le and differed only
            # by its depth suffix, and a requested rgba
            # stores as bgra and differed only by its
            # alpha suffix; Matroska carries no per-stream
            # bit rate, so no line names one). Name an RGB
            # source from _pix_fmt_rgb_text, after the
            # gray suffix; any other source keeps the
            # exact old line instead of inventing one.
            rgb_text = _pix_fmt_rgb_text(info.get('pix_fmt'))
            rgb_suffix = f' · {rgb_text}' if rgb_text else ''
            self.media_list.addItem(f"◷  {info['width']}×{info['height']} · {info['duration']:.1f}s" + fps_suffix + audio_suffix + codec_suffix + audio_codec_suffix + audio_channels_suffix + audio_sample_rate_suffix + audio_bit_rate_suffix + video_bit_rate_suffix + rotation_suffix + aspect_suffix + color_range_suffix + colorimetry_suffix + linear_suffix + srgb_suffix + log_suffix + logsqrt_suffix + xvycc_suffix + bt202010_suffix + bt202012_suffix + bt470m_transfer_suffix + bt470bg_transfer_suffix + smpte170m_transfer_suffix + smpte240m_transfer_suffix + bt1361e_transfer_suffix + smpte428_transfer_suffix + p3_suffix + xyz_suffix + film_suffix + ntsc_suffix + pal_suffix + bt470m_suffix + smpte240m_suffix + ebu3213_suffix + color_space_suffix + ictcp_suffix + ycgco_suffix + bt601_suffix + cs_smpte240m_suffix + cs_fcc_suffix + cs_bt470bg_suffix + cs_cdn_suffix + cs_cd_suffix + cs_gbr_suffix + pix_fmt_suffix + field_order_suffix + bottom_field_suffix + alpha_suffix + chroma_suffix + chroma411_suffix + chroma440_suffix + chroma410_suffix + gray_suffix + rgb_suffix)
            self.timeline.set_document(self.document)
            self.setWindowTitle(f'DEXTER FUSION STUDIO  —  {self.document.project.get("name","Proyecto")}')
            self._refresh()
            if info['audio']:
                worker=WaveformWorker(str(self.document.source))
                worker.finished_wave.connect(self.timeline.set_waveform)
                self._wave_worker=worker
                worker.start()
            self._start_layer_waveforms()
            self.statusBar().showMessage('Proyecto cargado · Archivo original protegido',5000)
        except Exception as exc:
            QMessageBox.critical(self,'No se pudo abrir',str(exc))

    def _start_layer_waveform(self, index):
        if not self.document or not (0 <= index < len(self.document.layers['audio'])):
            return
        worker = LayerWaveformWorker(index, self.document.layers['audio'][index])
        worker.finished_layer.connect(self.timeline.set_layer_waveform)
        self._layer_wave_workers.append(worker)
        worker.start()
        meter_worker = LayerMeterWorker(index, self.document.layers['audio'][index])
        meter_worker.finished_meter.connect(self.timeline.set_layer_meter)
        self._layer_meter_workers.append(meter_worker)
        meter_worker.start()

    def _start_layer_waveforms(self):
        if self.document:
            for index in range(len(self.document.layers['audio'])):
                self._start_layer_waveform(index)

    def _source_poster(self):
        """Show an actual frame extracted from this recording, never a fabricated demo."""
        try:
            path=self.document.folder/'previews'/'studio-poster.jpg'
            path.parent.mkdir(parents=True,exist_ok=True)
            if not path.is_file():
                subprocess.run([
                    required('ffmpeg'),'-hide_banner','-loglevel','error',
                    '-nostdin','-y','-ss','0.7','-i',str(self.document.source),
                    '-frames:v','1','-vf','scale=960:-2',str(path)
                ],capture_output=True,check=True,timeout=15)
            pic=QPixmap(str(path))
            if not pic.isNull():
                self.poster.setPixmap(pic.scaled(
                    QSize(730,410),Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation))
                self.preview_stack.setCurrentWidget(self.poster)
                return pic
        except Exception:
            self.poster.setText('Vista previa disponible al reproducir')
        return None

    def show_source(self):
        if not self.document:
            return
        self.player.pause()
        self.player.setSource(QUrl.fromLocalFile(str(self.document.source)))
        self._preview_rendered=False
        self.preview_heading.setText('VISOR DE FUENTE')
        self.preview_stack.setCurrentWidget(self.video)

    def show_final_video(self):
        if not self._render_output or not Path(self._render_output).is_file():
            QMessageBox.information(self,'Render','Primero exporta el montaje.')
            return
        self.player.pause()
        self.player.setSource(QUrl.fromLocalFile(str(self._render_output)))
        self._preview_rendered=True
        self.preview_heading.setText('COMPOSICIÓN EXPORTADA · MP4 REAL')
        self.preview_stack.setCurrentWidget(self.video)
        self.player.play()

    def _refresh(self):
        doc=self.document
        self.total_label.setText(format_time(doc.output_duration) if doc else '00:00:00:00')
        selected=self.timeline.selected_index
        if doc and 0 <= selected < len(doc.clips):
            clip=doc.clips[selected]
            info_parts=[]
            if clip.effect!='clean':
                info_parts.append(f'Efecto: {clip.effect}')
            zoom_value=float(getattr(clip,'zoom',1.0) or 1.0)
            if zoom_value>1.001:
                info_parts.append(f'Zoom: {zoom_value:.2f}×')
            # Transition (fusion-v1-clip-info-transition-label): the
            # timeline blocks already label it, but this inspector
            # summary named only effect and zoom, so hard, crossfade
            # and fade projects read byte-identical here although the
            # render differs (measured probe). Mirror the timeline
            # semantics exactly: crossfade is an incoming join (only
            # a selected clip after the first) with the document's
            # transition_seconds; 'fade' fades EVERY clip in/out with
            # its own min(.20, duration/4), never transition_seconds.
            # Hard keeps the exact previous text.
            cut_style=str(getattr(doc,'cut_style','hard') or 'hard')
            if cut_style=='crossfade' and selected>0:
                transition_value=float(getattr(doc,'transition_seconds',0.25) or 0.25)
                info_parts.append(f'Transición: crossfade {transition_value:.2f}s')
            elif cut_style=='fade':
                fade_value=min(.20, clip.duration/4)
                info_parts.append(f'Transición: fundido {fade_value:.2f}s (entrada y salida)')
            info_extra=(('\n' + ' · '.join(info_parts)) if info_parts else '')
            self.clip_info.setText(f'{clip.label}\n{format_time(clip.start)} → {format_time(clip.end)}\nDuración {clip.duration:.2f}s' + info_extra)
            self.effect_combo.setCurrentIndex(max(0,self.effect_combo.findData(clip.effect)))
            self.zoom_spin.setValue(clip.zoom)
            # Output framing (fusion-output-composition-label): the
            # render box named only container, platform and codec,
            # but project.json 'composition' already selects the
            # engine's framing (fit_filter: 'fit' pads with black
            # bars, 'crop' scales up and crops to fill) and flows
            # through save() and the plan into every rendered clip,
            # so a fit project and a crop project on the same source
            # read byte-identical here although a rendered frame
            # differs (measured probe: corner pixel (0, 0, 0) black
            # bar vs (0, 196, 0) image at 64x64, SAME_OUTPUT=True).
            # Name a crop framing from _composition_text; 'fit'
            # (the default, including an absent key) and any other
            # value keep the exact old label.
            composition_text = _composition_text(doc.project.get('composition', 'fit'))
            composition_suffix = f' · Encuadre: {composition_text}' if composition_text else ''
            # Output watermark (fusion-output-watermark-label): the
            # render box named only container, platform, codec and a
            # crop framing, but project.json 'watermark_file' already
            # flows through save() and the plan into export_plan,
            # which overlays the image at the top-right of every
            # rendered frame, so a project with a watermark and one
            # without read byte-identical here although a rendered
            # frame differs (measured probe: watermark-area pixel
            # (900, 100) of a 1080x1920 export is (0, 0, 0) without
            # a watermark and the watermark magenta (252, 0, 251)
            # with one, SAME_OUTPUT=True). Name it from _watermark_text;
            # an absent, empty or non-string value keeps the exact
            # old label.
            watermark_text = _watermark_text(doc.project.get('watermark_file'))
            watermark_suffix = f' · Marca de agua' if watermark_text else ''
            # Output narration (fusion-output-narration-label): the
            # render box named container, platform, codec, a crop
            # framing and a watermark, but project.json
            # 'narration_file' already flows through save() and the
            # plan into export_plan, which mixes the voice at volume
            # 1.0 over the source audio lowered to 0.40, so a project
            # with a narration and one without read byte-identical
            # here although the exported audio differs (measured
            # probe: mean volume of a 1080x1920 export is -46.2 dB
            # without a narration and -31.0 dB with one,
            # SAME_OUTPUT=True). Name it from _narration_text; an
            # absent, empty or non-string value keeps the exact
            # old label. The suffix goes after the watermark one, so
            # a project with both reads both.
            narration_text = _narration_text(doc.project.get('narration_file'))
            narration_suffix = f' · Narración' if narration_text else ''
            # Output subtitles (fusion-output-subtitles-label): the
            # render box named container, platform, codec, a crop
            # framing, a watermark and a narration, but project.json
            # 'subtitle_file' already flows through save() into the
            # timeline and the phase-2 plan, whose mapped subtitles
            # export_plan burns into the rendered frames, so a
            # project with subtitles and one without read
            # byte-identical here although a rendered frame differs
            # (measured probe: the plan carries 1 mapped subtitle
            # vs 0, and the bottom third of a 1080x1920 frame at
            # 0.5 s holds 20,624 near-white pixels with subtitles
            # vs 0 without, SAME_OUTPUT=True). Name them from
            # _subtitles_text; an absent, empty or non-string value
            # keeps the exact old label. The suffix goes after the
            # narration one, so a project with both reads both.
            subtitles_text = _subtitles_text(doc.project.get('subtitle_file'))
            subtitles_suffix = f' · Subtítulos' if subtitles_text else ''
            # Output caption style
            # (fusion-output-caption-style-label): the render box
            # named the burned subtitles but never their style,
            # but doc.caption_style already flows through save()
            # into the timeline and the phase-2 plan, and
            # export_plan burns a non-classic style as an animated
            # ASS (karaoke word timing, punch scale-in, larger
            # type at different margins) instead of the classic
            # plain SRT, so a subtitled project in classic and one
            # in karaoke read byte-identical here although a
            # rendered frame differs (measured probe: same SRT,
            # bottom band of a 1080x1920 frame at 0.5 s differs in
            # thousands of bytes between the two exports,
            # SAME_OUTPUT=True). Name a non-classic style from
            # _caption_style_text, only alongside the subtitles it
            # styles -- with no subtitles the style never reaches
            # a frame -- after the subtitles suffix; 'classic', an
            # unknown or a non-string value keeps the exact old
            # label.
            caption_style_text = _caption_style_text(
                getattr(doc, 'caption_style', 'classic'))
            caption_style_suffix = (
                f' · estilo {caption_style_text}'
                if caption_style_text and subtitles_text else '')
            # Output cut style (fusion-output-cut-style-label):
            # the render box named the framing, watermark,
            # narration, subtitles and their style, but never the
            # cut style, but doc.cut_style already flows through
            # save() into the timeline and the phase-2 plan, and
            # export_plan renders it for real, so a hard project
            # and a crossfade one read byte-identical here
            # although the exports differ (measured probe: two
            # 2 s clips render 4.0 s in hard and ~3.6 s in
            # crossfade at 0.40 s, and a fade frame at 0.1 s
            # differs from hard in thousands of bytes,
            # SAME_OUTPUT=True). Mirror the clip-info semantics
            # exactly, from _cut_style_text: crossfade is an
            # incoming join, so it is named with the document's
            # transition_seconds only when there is more than
            # one clip to join; 'fade' is named without a
            # duration, because each clip fades with its own
            # min(.20, duration/4), never transition_seconds.
            # 'hard', an unknown or a non-string value keeps the
            # exact old label. The suffix goes last, after the
            # caption-style one.
            cut_style_text = _cut_style_text(
                getattr(doc, 'cut_style', 'hard'))
            if cut_style_text == 'crossfade' and len(doc.clips) > 1:
                transition_value = float(
                    getattr(doc, 'transition_seconds', 0.25) or 0.25)
                cut_style_suffix = (
                    f' · Transición: crossfade {transition_value:.2f}s')
            elif cut_style_text == 'fade':
                cut_style_suffix = ' · Transición: fundido'
            else:
                cut_style_suffix = ''
            # Output effects (fusion-output-effects-label): the
            # render box named the framing, watermark, narration,
            # subtitles, their style and the cut style, but never
            # the effect, but each clip's effect already flows
            # through save() into the timeline and the phase-2
            # plan as clip_effects, and export_plan renders every
            # clip with its own EFFECTS filter, so a project with
            # every clip in 'clean' and one with every clip in
            # 'hype' read byte-identical here although the
            # exports differ (measured probe: same source, two
            # 2 s clips, the frame at 1.0 s differs in thousands
            # of bytes between the two exports, SAME_OUTPUT=True).
            # Name it from _effects_text over the clips' own
            # effects, only when one non-default effect describes
            # the whole render exactly; a mixed project keeps the
            # exact old label (the clip info already names each
            # clip's own effect). The suffix goes last, after the
            # cut-style one.
            effects_text = _effects_text(
                [clip.effect for clip in doc.clips])
            effects_suffix = (
                f' · Efecto: {effects_text}' if effects_text else '')
            # Output zoom (fusion-output-zoom-label): the render
            # box named the framing, watermark, narration,
            # subtitles, their style, the cut style and the
            # effect, but never the zoom, but each clip's zoom
            # already flows through save() into the timeline and
            # the phase-2 plan as clip_zooms, and export_plan
            # crops and rescales every clip whose zoom is over
            # 1.001, so a project with every clip at 1.0 and one
            # with every clip at 1.50 read byte-identical here
            # although the exports differ (measured probe: same
            # source, two 2 s clips, the frame at 1.0 s differs
            # in thousands of bytes between the two exports,
            # SAME_OUTPUT=True). Name it from _zoom_text over
            # the clips' own zooms, only when one zoom over the
            # render threshold describes the whole render
            # exactly; a mixed project keeps the exact old label
            # (the clip info already names each clip's own
            # zoom). The suffix goes last, after the effects one.
            zoom_text = _zoom_text(
                [clip.zoom for clip in doc.clips])
            zoom_suffix = (
                f' · Zoom: {zoom_text}×' if zoom_text else '')
            # Output layers (fusion-output-layers-label): the
            # render box named the framing, watermark, narration,
            # subtitles, their style, the cut style, the effect
            # and the zoom, but never the composition layers, but
            # doc.layers already flows through save() into the
            # timeline and the phase-2 plan, and export_plan
            # composes it for real (each V2 image overlaid on the
            # frames in its span, each A3 music track mixed into
            # the audio), so a project with no layers and one
            # with an image and a music track read byte-identical
            # here although the exports differ (measured probe:
            # same source, two 2 s clips, plan layers 0/0 vs 1/1,
            # the frame at 1.0 s differs in thousands of bytes
            # and the mean volume differs by several dB between
            # the two exports, SAME_OUTPUT=True). Name them from
            # _layers_text over the document's own layers, with
            # the house track names (V2 images, A3 music); a
            # project with no layers keeps the exact old label
            # (the layer list already names each layer). The
            # suffix goes last, after the zoom one.
            layers_text = _layers_text(
                getattr(doc, 'layers', None))
            layers_suffix = (
                f' · Capas: {layers_text}' if layers_text else '')
            self.output_label.setText(f"MP4 · {doc.project.get('platform','youtube').upper()} · H.264" + composition_suffix + watermark_suffix + narration_suffix + subtitles_suffix + caption_style_suffix + cut_style_suffix + effects_suffix + zoom_suffix + layers_suffix)
            self.caption_combo.setCurrentIndex(max(0,self.caption_combo.findData(doc.caption_style)))
            self.transition_combo.setCurrentIndex(max(0,self.transition_combo.findData(doc.cut_style)))
            self.transition_spin.setValue(float(doc.transition_seconds))
        else:
            self.clip_info.setText('Importa un archivo y selecciona un clip.')
        self._refresh_layers()
        self.export_button.setEnabled(bool(doc) and not self._render)
        self.export_action.setEnabled(bool(doc) and not self._render)

    def _refresh_layers(self):
        if not hasattr(self,'layer_list'):
            return
        selected=self.layer_list.currentItem()
        selected_key=selected.data(Qt.ItemDataRole.UserRole) if selected else None
        self.layer_list.clear()
        if not self.document:
            return
        for kind,title in [('images','V2  ▧'),('audio','A3  ♫')]:
            for idx,entry in enumerate(self.document.layers[kind]):
                duration=(entry['end']-entry['start']) if kind=='images' else entry['duration']
                # Source start (fusion-layer-list-source-start-label):
                # the timeline block already labels an A3 layer's
                # source_start ('desde 30.0s'), but this list named
                # only file, start and duration, so two layers with
                # the same file/start/duration and different
                # source_start read byte-identical here although they
                # play different fragments (measured probe: a
                # two-tone WAV peaks 1.000 from source_start 0 and
                # 0.116 from 1.5 s). Name it with the timeline's own
                # wording; zero or absent keeps the exact old text,
                # and V2 images have no source_start at all.
                source_suffix=''
                if kind=='audio':
                    source_start=float(entry.get('source_start') or 0)
                    if source_start:
                        source_suffix=f'  ·  desde {source_start:.1f}s'
                # Gain envelope
                # (fusion-layer-list-gain-envelope-label): the
                # timeline block already labels an A3 layer's
                # gain envelope ('env 0%-100%'), but this list
                # named no gain at all, so a fixed-gain layer,
                # one with a 0 -> 1 gain envelope and one with a
                # 0 -> 0.5 envelope read byte-identical here
                # although their real gain at mid-layer is
                # 0.8 / 0.5 / 0.25 (measured probe:
                # layer_gain_range (0.8, 0.8) / (0.0, 1.0) /
                # (0.0, 0.5); SAME_LIST=True for both pairs).
                # Name the effective range from layer_gain_range
                # -- the same helper and the 'vol env' wording
                # of the timeline's envelope branch, which
                # composes envelope and fades exactly as the
                # render -- only when a gain envelope is present
                # (non-empty list); the fixed gain stays
                # unlabelled here, as settled in earlier rounds
                # (the timeline labels it always, so it has no
                # exact-text frontier in this list), an empty
                # envelope keeps the exact old text, and V2
                # images have no gain at all.
                gain_suffix=''
                if kind=='audio' and entry.get('gain_envelope'):
                    gain_low,gain_high=layer_gain_range(entry)
                    gain_suffix=(f'  ·  vol env {gain_low:.0%}'
                                 f'–{gain_high:.0%}')
                # Opacity (fusion-layer-list-opacity-label): the
                # timeline block already labels a V2 layer's effective
                # opacity ('op 50%', 'op env 0%-100%'), but this list
                # named only file, start and duration, so two layers
                # with the same file/start/duration at opacity 1 and
                # 0.5 read byte-identical here although the render
                # blends one at half strength (measured probe:
                # layer_opacity_at 1.0 vs 0.5 at mid-layer, envelope
                # range (0.0, 1.0), SAME_LIST=True for both pairs).
                # Name the effective range from layer_opacity_range
                # -- the same helper the timeline uses, which already
                # composes fixed opacity, envelope and fades -- with
                # the timeline's 'op' wording; full opacity (1..1,
                # including an absent key) keeps the exact old text,
                # and A3 audio has no opacity at all.
                opacity_suffix=''
                if kind=='images':
                    opacity_low,opacity_high=layer_opacity_range(entry)
                    if opacity_low!=opacity_high:
                        opacity_suffix=(f'  ·  op {opacity_low:.0%}'
                                        f'–{opacity_high:.0%}')
                    elif opacity_low!=1:
                        opacity_suffix=f'  ·  op {opacity_low:.0%}'
                # Pan (fusion-layer-list-pan-label): the timeline
                # block already labels an A3 layer's effective pan
                # ('pan +0.50', 'pan env -1.00-+1.00'), but this list
                # named only file, start and duration, so two layers
                # with the same file/start/duration at centre pan and
                # at hard left read byte-identical here although the
                # render silences opposite channels (measured probe:
                # pan_gains -1 -> (1.0, 0.0), +1 -> (0.0, 1.0), centre
                # -> (1.0, 1.0); SAME_LIST=True for centre vs half,
                # hard-left and envelope pairs). Name the effective
                # range from layer_pan_range -- the same helper the
                # timeline uses, where the envelope replaces the
                # fixed pan exactly as in the render -- with the
                # timeline's 'pan' wording; centre pan (0..0,
                # including an absent key) keeps the exact old text,
                # and V2 images have no pan at all.
                pan_suffix=''
                if kind=='audio':
                    pan_low,pan_high=layer_pan_range(entry)
                    if pan_low!=pan_high:
                        pan_suffix=(f'  ·  pan {pan_low:+.2f}'
                                    f'–{pan_high:+.2f}')
                    elif pan_low!=0:
                        pan_suffix=f'  ·  pan {pan_low:+.2f}'
                # Position (fusion-layer-list-position-label): the
                # timeline block already labels a V2 layer's effective
                # position ('pos 0.20,0.30', 'pos env
                # 0.20-0.80,0.30-0.90'), but this list named only
                # file, start and duration, so two layers with the
                # same file/start/duration at the default position
                # and at (0.2, 0.3) read byte-identical here although
                # the render centres one at the default point and the
                # other at (0.2, 0.3) (measured probe:
                # layer_position_at mid-layer (0.5, 0.8) vs
                # (0.2, 0.3), an envelope (0.2, 0.3) -> (0.8, 0.9)
                # passing through (0.5, 0.6); SAME_LIST=True for
                # both pairs). Name the effective range from
                # layer_position_range -- the same helper the
                # timeline uses, where the envelope replaces the
                # fixed x/y exactly as in the render -- with the
                # timeline's 'pos' wording; the default position
                # (0.5, 0.8 on both axes, including absent keys)
                # keeps the exact old text, and A3 audio has no
                # position at all.
                position_suffix=''
                if kind=='images':
                    (pos_x_low,pos_x_high),(pos_y_low,pos_y_high)=(
                        layer_position_range(entry))
                    if pos_x_low!=pos_x_high or pos_y_low!=pos_y_high:
                        position_suffix=(f'  ·  pos {pos_x_low:.2f}'
                                         f'–{pos_x_high:.2f},'
                                         f'{pos_y_low:.2f}'
                                         f'–{pos_y_high:.2f}')
                    elif (pos_x_low,pos_y_low)!=(0.5,0.8):
                        position_suffix=(f'  ·  pos {pos_x_low:.2f},'
                                         f'{pos_y_low:.2f}')
                # Size (fusion-layer-list-size-label): the timeline
                # block already labels a V2 layer's effective size
                # ('tam 40%', 'tam env 20%-60%'), but this list named
                # only file, start and duration, so two layers with
                # the same file/start/duration at the default width
                # and at width 0.40 read byte-identical here although
                # the render draws one at 24% and the other at 40%
                # of the frame width (measured probe:
                # layer_width_range (0.24, 0.24) vs (0.40, 0.40),
                # an envelope 0.20 -> 0.60 ranging (0.20, 0.60) and
                # passing through 0.40 at mid-layer; SAME_LIST=True
                # for both pairs). Name the effective range from
                # layer_width_range -- the same helper the timeline
                # uses, where the envelope replaces the fixed width
                # exactly as in the render -- with the timeline's
                # 'tam' wording; the default width (0.24..0.24,
                # including an absent key) keeps the exact old text,
                # and A3 audio has no size at all.
                size_suffix=''
                if kind=='images':
                    size_low,size_high=layer_width_range(entry)
                    if size_low!=size_high:
                        size_suffix=(f'  ·  tam {size_low:.0%}'
                                     f'–{size_high:.0%}')
                    elif size_low!=0.24:
                        size_suffix=f'  ·  tam {size_low:.0%}'
                # Rotation (fusion-layer-list-rotation-label): the
                # timeline block already labels a V2 layer's
                # effective rotation ('rot +30°', 'rot env
                # -30°-+90°'), but this list named only file, start
                # and duration, so two layers with the same
                # file/start/duration at no rotation and at +30°
                # read byte-identical here although the render
                # turns one and not the other (measured probe:
                # layer_rotation_range (0.0, 0.0) vs (30.0, 30.0),
                # an envelope -30 -> 90 ranging (-30.0, 90.0) and
                # passing through 30.0 at mid-layer; SAME_LIST=True
                # for both pairs). Name the effective range from
                # layer_rotation_range -- the same helper the
                # timeline uses, where the envelope replaces the
                # fixed rotation exactly as in the render -- with
                # the timeline's 'rot' wording; no rotation
                # (0..0, including an absent key) keeps the exact
                # old text, and A3 audio has no rotation at all.
                rotation_suffix=''
                if kind=='images':
                    rotation_low,rotation_high=layer_rotation_range(entry)
                    if rotation_low!=rotation_high:
                        rotation_suffix=(f'  ·  rot {rotation_low:+.0f}°'
                                         f'–{rotation_high:+.0f}°')
                    elif rotation_low!=0:
                        rotation_suffix=f'  ·  rot {rotation_low:+.0f}°'
                # Flip (fusion-layer-list-flip-label): the timeline
                # block already labels a V2 layer's effective flip
                # ('flip H', 'flip env V'), but this list named only
                # file, start and duration, so two layers with the
                # same file/start/duration at no flip and flipped
                # horizontally read byte-identical here although the
                # render mirrors one and not the other (measured
                # probe: layer_flip_modes ('none',) vs
                # ('horizontal',), an envelope none -> vertical
                # visiting ('none', 'vertical') and passing from
                # layer_flip_at 'none' at the layer start to
                # 'vertical' later in the layer; SAME_LIST=True for
                # both pairs). Name the effective modes from
                # layer_flip_modes -- the same helper the timeline
                # uses, where the envelope replaces the fixed flip
                # exactly as in the render, a flip being discrete
                # so there is no numeric range -- with the
                # timeline's 'flip'/'flip env' wording and its
                # _FLIP_SHORT codes; no flip (('none',), including
                # an absent key or an envelope all 'none') keeps
                # the exact old text, and A3 audio has no flip.
                flip_suffix=''
                if kind=='images':
                    flip_modes=layer_flip_modes(entry)
                    if flip_modes!=('none',):
                        flip_shorts='→'.join(
                            _FLIP_SHORT[m] for m in flip_modes
                            if m!='none')
                        if entry.get('flip_envelope'):
                            flip_suffix=f'  ·  flip env {flip_shorts}'
                        else:
                            flip_suffix=f'  ·  flip {flip_shorts}'
                # Fades (fusion-layer-list-fade-label): the timeline
                # blocks already name a layer's fades by side and
                # duration ('ent 2.0s', 'sal 3.0s', on both the V2
                # opacity label and the A3 gain label), but this
                # list named neither: a V2 fade only surfaced as the
                # opacity range it causes, so a layer with a 2 s
                # fade-in and one with a 2 s fade-out read
                # byte-identical here ('op 0%-100%' both) although
                # one is transparent at its head and the other at
                # its tail (measured probe: layer_opacity_at at the
                # head 0.25 vs 1.0 and at the tail 1.0 vs 0.25),
                # and an A3 layer's fades did not surface at all
                # (default, fade-in and fade-out layers all read
                # byte-identical; layer_gain_at at the head 0.8 vs
                # 0.2 with a 2 s fade-in, at the tail 0.2 with a
                # 2 s fade-out; SAME_LIST=True for both A3 pairs
                # and for the V2 in/out pair). Name the active
                # fades directly from the entry's fade_in/fade_out
                # seconds -- the same values the render's fade
                # factor uses for both kinds -- with the timeline's
                # 'fade' + 'ent'/'sal' wording; no fade (0 or
                # absent on both sides) keeps the exact old text.
                # Scope of this suffix: the sides and durations
                # are named here; their curves are named by the
                # fade-curve suffix below.
                fade_suffix=''
                fade_in_s=float(entry.get('fade_in') or 0)
                fade_out_s=float(entry.get('fade_out') or 0)
                if fade_in_s and fade_out_s:
                    fade_suffix=(f'  ·  fade ent {fade_in_s:.1f}s'
                                 f' sal {fade_out_s:.1f}s')
                elif fade_in_s:
                    fade_suffix=f'  ·  fade ent {fade_in_s:.1f}s'
                elif fade_out_s:
                    fade_suffix=f'  ·  fade sal {fade_out_s:.1f}s'
                # Fade curves (fusion-layer-list-fade-curve-label):
                # the timeline blocks already name a non-linear
                # fade curve ('curva exp'), but this list named
                # only side and duration, so four layers with the
                # same 2 s fade-in -- linear, exponential,
                # logarithmic, smooth -- read byte-identical here
                # although their real ramp differs up to 8x
                # (measured probe: V2 layer_opacity_at 0.5 s into
                # the fade 0.25 / 0.0625 / 0.50 / 0.1562; A3
                # layer_gain_at 0.20 / 0.05 / 0.40 / 0.125;
                # SAME_LIST=True for linear-vs-exponential and
                # exponential-vs-logarithmic, both kinds). Name
                # the active non-linear curves from
                # layer_fade_curves -- the same helper the
                # timeline uses, which keeps only fades that
                # actually run (duration > 0) -- with the
                # timeline's 'curva' wording and deduped short
                # names in in->out order; linear curves, inactive
                # fades and layers without fades keep the exact
                # old text.
                fade_curve_suffix=''
                fade_curves=layer_fade_curves(entry)
                if fade_curves:
                    curve_shorts='/'.join(dict.fromkeys(
                        _FADE_CURVE_SHORT[c] for _,c in fade_curves))
                    fade_curve_suffix=f'  ·  curva {curve_shorts}'
                # Envelope curves
                # (fusion-layer-list-envelope-curve-label): the
                # timeline blocks already name a non-linear
                # envelope curve ('envcurva exp'), but this list
                # named only the envelope ranges, so two layers
                # with the same envelope -- a V2 rotation sweep
                # 0 -> 90 degrees or an A3 gain sweep 0 -> 1 over
                # 4 s -- read byte-identical here in linear,
                # exponential, logarithmic and smooth form
                # although the real sweep differs up to 8x
                # (measured probe: layer_rotation_at at 1 s of
                # the sweep 22.5 / 5.625 / 45.0 / 14.0625;
                # layer_gain_at 0.25 / 0.0625 / 0.50 / 0.1562;
                # SAME_LIST=True for linear-vs-exponential and
                # exponential-vs-logarithmic, both kinds). Name
                # the present non-linear envelope curves from
                # layer_v2_envelope_curves /
                # layer_envelope_curves -- the same helpers the
                # timeline uses, which keep only envelopes that
                # actually exist (a non-empty keyframe list) --
                # with the timeline's 'envcurva' wording and
                # deduped short names in the helpers' own order
                # (V2: opacity, position, rotation, size; A3:
                # gain, pan); linear curves, curves without an
                # envelope and layers without envelopes keep the
                # exact old text.
                envelope_curve_suffix=''
                if kind=='images':
                    envelope_curves=layer_v2_envelope_curves(entry)
                else:
                    envelope_curves=layer_envelope_curves(entry)
                if envelope_curves:
                    env_curve_shorts='/'.join(dict.fromkeys(
                        _FADE_CURVE_SHORT[c] for _,c in envelope_curves))
                    envelope_curve_suffix=(
                        f'  ·  envcurva {env_curve_shorts}')
                item=QListWidgetItem(
                    f'{title}  {Path(entry["path"]).name}  ·  {entry["start"]:.1f}s / {duration:.1f}s'
                    + source_suffix + gain_suffix + opacity_suffix
                    + pan_suffix
                    + position_suffix + size_suffix + rotation_suffix
                    + flip_suffix + fade_suffix + fade_curve_suffix
                    + envelope_curve_suffix
                )
                item.setData(Qt.ItemDataRole.UserRole,(kind,idx))
                item.setToolTip(str(entry['path']))
                self.layer_list.addItem(item)
                if selected_key==(kind,idx):
                    self.layer_list.setCurrentItem(item)

    def add_image_layer(self):
        if not self.document:
            QMessageBox.information(self,'V2','Abre primero un proyecto.')
            return
        source,_=QFileDialog.getOpenFileName(self,'Seleccionar imagen para overlay',str(Path.home()),
            'Imágenes (*.png *.jpg *.jpeg *.webp)')
        if not source:
            return
        try:
            self.document.add_image(source,start=0,end=min(self.document.output_duration,3.0))
            self.timeline.redraw()
            self._refresh()
        except Exception as exc:
            QMessageBox.warning(self,'Añadir imagen',str(exc))

    def add_audio_layer(self):
        if not self.document:
            QMessageBox.information(self,'A3','Abre primero un proyecto.')
            return
        source,_=QFileDialog.getOpenFileName(self,'Seleccionar música',str(Path.home()),
            'Audio (*.wav *.mp3 *.m4a *.flac *.ogg *.aac)')
        if not source:
            return
        try:
            self.document.add_audio(source,gain=.35)
            self._start_layer_waveform(len(self.document.layers['audio'])-1)
            self.timeline.redraw()
            self._refresh()
        except Exception as exc:
            QMessageBox.warning(self,'Añadir audio',str(exc))

    def remove_selected_layer(self):
        item=self.layer_list.currentItem()
        if not item or not self.document:
            return
        kind,index=item.data(Qt.ItemDataRole.UserRole)
        try:
            self.document.remove_layer(kind,index)
            if kind=='audio':
                self.timeline.drop_layer_waveform(index)
                self.timeline.drop_layer_meter(index)
            self.timeline.redraw()
            self._refresh()
        except Exception as exc:
            QMessageBox.warning(self,'Quitar pista',str(exc))

    def edit_selected_layer(self,*_args):
        item=self.layer_list.currentItem()
        if not item or not self.document:
            return
        kind,index=item.data(Qt.ItemDataRole.UserRole)
        layer=self.document.layers[kind][index]
        dialog=QDialog(self)
        dialog.setWindowTitle('Editar pista '+('V2' if kind=='images' else 'A3'))
        form=QFormLayout(dialog)
        inputs={}
        fields=(['start','end','width','x','y','opacity','rotation','fade_in','fade_out'] if kind=='images'
                else ['start','source_start','duration','gain','fade_in','fade_out','pan'])
        for key in fields:
            control=QDoubleSpinBox(dialog)
            control.setDecimals(3)
            control.setSingleStep(.05 if key in ('x','y','width','gain','opacity','pan') else .1)
            if key=='pan':
                control.setRange(-1,1)
            elif key=='rotation':
                control.setRange(-180,180)
                control.setSingleStep(1)
            else:
                control.setRange(0,172800 if key in ('start','source_start','end','duration','fade_in','fade_out') else 2)
            control.setValue(float(layer.get(key,0)))
            form.addRow({'start':'Inicio en composición (s)',
                'end':'Fin en composición (s)', 'width':'Tamaño relativo',
                'x':'Posición X (0-1)', 'y':'Posición Y (0-1)',
                'opacity':'Opacidad', 'rotation':'Rotación (grados, + horario)',
                'source_start':'Inicio dentro de audio (s)',
                'duration':'Duración musical (s)','gain':'Volumen (0-2)',
                'fade_in':'Fade de entrada (s)','fade_out':'Fade de salida (s)','pan':'Panorámica (-1 izq. · 1 der.)'}[key],control)
            inputs[key]=control
        curve_inputs={}
        if kind in ('audio','images'):
            curve_fields=[('fade_in_curve','Curva de fade de entrada'),
                    ('fade_out_curve','Curva de fade de salida')]
            if kind=='audio':
                curve_fields+=[('gain_envelope_curve','Curva de envolvente de ganancia'),
                    ('pan_envelope_curve','Curva de envolvente de panorámica')]
            if kind=='images':
                curve_fields+=[('opacity_envelope_curve','Curva de envolvente de opacidad'),
                    ('position_envelope_curve','Curva de envolvente de posición'),
                    ('rotation_envelope_curve','Curva de envolvente de rotación'),
                    ('size_envelope_curve','Curva de envolvente de tamaño')]
            for curve_key,curve_label in curve_fields:
                combo=QComboBox(dialog)
                combo.addItems(list(FADE_CURVES))
                combo.setCurrentText(str(layer.get(curve_key,'linear')))
                form.addRow(curve_label,combo)
                curve_inputs[curve_key]=combo
            if kind=='images':
                flip_combo=QComboBox(dialog)
                flip_combo.addItems(list(FLIP_MODES))
                flip_combo.setCurrentText(str(layer.get('flip','none')))
                form.addRow('Volteo (espejo)',flip_combo)
                curve_inputs['flip']=flip_combo
        actions=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                                 QDialogButtonBox.StandardButton.Cancel)
        actions.accepted.connect(dialog.accept)
        actions.rejected.connect(dialog.reject)
        form.addRow(actions)
        if dialog.exec()!=QDialog.DialogCode.Accepted:
            return
        try:
            changes={key:control.value() for key,control in inputs.items()}
            changes.update({key:combo.currentText()
                            for key,combo in curve_inputs.items()})
            self.document.update_layer(kind,index,**changes)
            if kind=='audio':
                self._start_layer_waveform(index)
            self.timeline.redraw()
            self._refresh()
        except Exception as exc:
            QMessageBox.warning(self,'Actualizar pista',str(exc))

    def select_layer(self, kind, index):
        for i in range(self.layer_list.count()):
            item=self.layer_list.item(i)
            if item.data(Qt.ItemDataRole.UserRole)==(kind,index):
                self.layer_list.setCurrentItem(item)
                self.statusBar().showMessage('Pista seleccionada; usa Editar o doble clic para sus propiedades',4000)
                return

    def select_clip(self, index):
        if self.document and 0 <= index < len(self.document.clips):
            self.timeline.selected_index=index
            self._refresh()

    def effect_picked(self, item):
        key = item.data(Qt.ItemDataRole.UserRole)
        index = self.effect_combo.findData(key)
        if index >= 0:
            self.effect_combo.setCurrentIndex(index)
            self.apply_properties()

    def apply_properties(self):
        if not self.document:
            return
        try:
            idx=self.timeline.selected_index
            self.document.set_effect(idx,effect=self.effect_combo.currentData(),zoom=self.zoom_spin.value())
            self.timeline.redraw()
            self._refresh()
        except Exception as exc:
            QMessageBox.warning(self,'Inspector',str(exc))

    def apply_transition(self):
        if not self.document:
            return
        try:
            self.document.set_transition(cut_style=self.transition_combo.currentData(),transition_seconds=self.transition_spin.value())
            self.timeline.redraw()
            self._refresh()
        except Exception as exc:
            QMessageBox.warning(self,'Transición',str(exc))

    def split_at_player(self):
        if not self.document:
            return
        try:
            idx=self.timeline.selected_index
            self.document.split(idx,self.player.position()/1000)
            self.timeline.redraw()
            self._refresh()
        except Exception as exc:
            QMessageBox.warning(self,'Dividir clip',str(exc))

    def remove_clip(self):
        if not self.document:
            return
        try:
            idx=self.timeline.selected_index
            self.document.remove(idx)
            self.timeline.selected_index=min(idx,len(self.document.clips)-1)
            self.timeline.redraw()
            self._refresh()
        except Exception as exc:
            QMessageBox.warning(self,'Eliminar clip',str(exc))

    def move_clip(self, delta):
        if not self.document:
            return
        try:
            idx=self.timeline.selected_index
            next_idx=idx+delta
            self.document.move(idx,next_idx)
            self.timeline.selected_index=next_idx
            self.timeline.redraw()
            self._refresh()
        except (IndexError,ValueError) as exc:
            self.statusBar().showMessage(str(exc),4000)

    def trim_clip(self):
        if not self.document:
            return
        index=self.timeline.selected_index
        clip=self.document.clips[index]
        a,ok=QInputDialog.getDouble(self,'Entrada','Inicio del medio (segundos)',
                                    clip.start,0.0,self.document.media_info['duration'],3)
        if not ok:
            return
        b,ok=QInputDialog.getDouble(self,'Salida','Final del medio (segundos)',
                                    clip.end,0.0,self.document.media_info['duration'],3)
        if not ok:
            return
        try:
            self.document.trim(index,start=a,end=b)
            self.timeline.redraw()
            self._refresh()
        except ValueError as exc:
            QMessageBox.warning(self,'Recorte',str(exc))

    def undo(self):
        if self.document and self.document.undo():
            self.timeline.selected_index=min(self.timeline.selected_index,len(self.document.clips)-1)
            self.timeline.redraw()
            self._refresh()

    def redo(self):
        if self.document and self.document.redo():
            self.timeline.selected_index=min(self.timeline.selected_index,len(self.document.clips)-1)
            self.timeline.redraw()
            self._refresh()

    def save_project(self):
        if not self.document:
            return
        try:
            self.document.caption_style=self.caption_combo.currentData()
            path=self.document.save()
            self.statusBar().showMessage('Línea de tiempo guardada: '+str(path),5000)
        except Exception as exc:
            QMessageBox.critical(self,'Guardar',str(exc))

    def export(self):
        if not self.document or self._render:
            return
        try:
            self.document.caption_style=self.caption_combo.currentData()
            self.document.save()
            target=self.document.folder/'output'/f"{self.document.project.get('platform','youtube')}-{self.document.project.get('effects','clean')}.mp4"
            overwrite=False
            if target.exists():
                response=QMessageBox.question(self,'Exportación existente',
                    'Ya existe un render con este nombre. ¿Sobrescribir solamente ese MP4?',
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
                if response!=QMessageBox.StandardButton.Yes:
                    return
                overwrite=True
            self._render=ExportWorker(str(self.document.folder),overwrite=overwrite)
            self._render.completed.connect(self._export_complete)
            self._render.failed.connect(self._export_failed)
            self.export_progress.setRange(0,0)
            self.export_button.setEnabled(False)
            self.export_action.setEnabled(False)
            self._render.start()
            self.statusBar().showMessage('Codificando MP4 con FFmpeg…',10000)
        except Exception as exc:
            QMessageBox.critical(self,'Renderización',str(exc))

    def create_motion(self):
        if not self.document:
            QMessageBox.information(self,'Director creativo','Importa primero una grabación para guardar la intro en su proyecto.')
            return
        prompt,ok=QInputDialog.getMultiLineText(self,'Director creativo local',
            'Describe el estilo, título, duración y formato:',
            'Crea una intro cinematográfica verde con texto «DEXTER FF» de 4 segundos')
        if not ok or not prompt.strip():
            return
        try:
            spec=parse_prompt(prompt)
            target=self.document.folder/'output'/'intro-director.mp4'
            overwrite=False
            if target.exists():
                response=QMessageBox.question(self,'Intro existente',
                    '¿Reemplazar únicamente intro-director.mp4?',
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
                if response!=QMessageBox.StandardButton.Yes:
                    return
                overwrite=True
            if self._motion and self._motion.isRunning():
                QMessageBox.information(self,'Director','Ya se está generando una intro.')
                return
            worker=MotionWorker(spec,target,overwrite)
            worker.completed.connect(self._motion_complete)
            worker.failed.connect(self._motion_failed)
            self._motion=worker
            worker.start()
            self.statusBar().showMessage('Creando intro animada local con FFmpeg…')
        except Exception as exc:
            QMessageBox.warning(self,'Director creativo',str(exc))

    def _motion_complete(self,path):
        self._motion.wait(2500)
        self._motion=None
        self.statusBar().showMessage('Intro creada: '+path,9000)
        QMessageBox.information(self,'Director creativo','Intro MP4 creada:\\n'+path+
            '\\n\\nSe exporta separada del montaje; puedes importarla más adelante.')

    def _motion_failed(self,message):
        self._motion.wait(2500)
        self._motion=None
        QMessageBox.critical(self,'Director creativo',message)

    def _export_complete(self, path):
        self.export_progress.setRange(0,100)
        self.export_progress.setValue(100)
        self._render.wait(2500)
        self._render=None
        self._refresh()
        self.statusBar().showMessage('Exportación terminada: '+path,10000)
        self._render_output=path
        self.final_btn.setEnabled(True)
        self.show_final_video()
        QMessageBox.information(self,'Render completado','Archivo MP4 generado:\n'+path)

    def _export_failed(self, message):
        self.export_progress.setRange(0,100)
        self.export_progress.setValue(0)
        self._render.wait(2500)
        self._render=None
        self._refresh()
        QMessageBox.critical(self,'Falló la exportación',message)

    def seek_timeline(self, seconds):
        """Seek the rendered composition or translate edited time to original source."""
        if self._preview_rendered:
            self.player.setPosition(round(max(0,seconds)*1000))
            return
        if not self.document:
            return
        offset=0.0
        for clip in self.document.clips:
            if offset <= seconds < offset + clip.duration:
                self.player.setPosition(round((clip.start + seconds - offset) * 1000))
                return
            offset += clip.duration
        if self.document.clips:
            self.player.setPosition(round(self.document.clips[-1].end*1000))

    def _player_position(self, position):
        if not self.scrub.isSliderDown():
            self.scrub.setValue(position)
        self.time_display.setText(f'{format_time(position/1000)}  /  {format_time(self.player.duration()/1000)}')
        # Source time is not necessarily composition time after reordering.
        if self._preview_rendered:
            self.timeline.set_playhead(position/1000)

    def _player_duration(self, duration):
        self.scrub.setRange(0,max(0,int(duration)))

    def toggle_play(self):
        if self.player.playbackState()==QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.preview_stack.setCurrentWidget(self.video)
            self.player.play()

    def back_5(self):
        self.player.setPosition(max(0,self.player.position()-5000))

    def forward_5(self):
        self.player.setPosition(min(self.player.duration(),self.player.position()+5000))

    def about(self):
        QMessageBox.information(self,'Dexter Fusion Studio',
            'Espacio de edición Qt profesional en desarrollo.\n'
            'Motor de exportación FFmpeg integrado.\n'
            'Actualmente V1 y A1 tienen montaje/exportación real.\n'
            'La previsualización usa el video original; no representa aún las capas compuestas.\n'
            'Las pistas adicionales no son exportables.')

    def closeEvent(self, event):
        if (self._render and self._render.isRunning()) or (self._motion and self._motion.isRunning()):
            QMessageBox.warning(self,'Exportación en curso',
                'Espera a que termine el render antes de cerrar.')
            event.ignore()
            return
        event.accept()


def main(argv=None):
    import argparse
    from PySide6.QtCore import QTimer
    parser=argparse.ArgumentParser(description='DEXTER FUSION STUDIO Qt workspace')
    parser.add_argument('--project',help='Carpeta de proyecto compatible con timeline-v2.json')
    parser.add_argument('--screenshot',help='Captura verdadera de la interfaz Qt, sin renderizar medios externos')
    parser.add_argument('--profile',help='Perfil local a usar sin pantalla de bloqueo (solo perfiles sin contraseña)')
    parser.add_argument('--no-profile-prompt',action='store_true',help='No mostrar la pantalla de perfiles; usa el perfil activo o Invitado')
    args=parser.parse_args(argv)
    app=QApplication.instance() or QApplication(sys.argv[:1])
    manager=ProfileManager()
    profile=None
    automated=bool(args.project or args.screenshot or args.no_profile_prompt)
    if args.profile:
        try:
            profile=manager.unlock(args.profile)
        except (KeyError, ValueError) as exc:
            print(f'No se pudo abrir el perfil "{args.profile}": {exc}')
            return 2
    elif not automated:
        dialog=ProfilePickerDialog(manager)
        if dialog.exec() != QDialog.DialogCode.Accepted or dialog.selected_profile is None:
            return 0
        profile=dialog.selected_profile
    if profile is None:
        profile=manager.get_profile(manager.get_active_slug())
    win=StudioWindow(args.project, profile=profile, profile_manager=manager)
    win.show()
    if args.screenshot:
        def screenshot():
            path=Path(args.screenshot).expanduser().resolve()
            path.parent.mkdir(parents=True,exist_ok=True)
            win.grab().save(str(path))
            app.quit()
        QTimer.singleShot(1300,screenshot)
    return app.exec()


if __name__ == '__main__':
    raise SystemExit(main())
