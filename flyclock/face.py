"""Draws the clock face at any size."""
from functools import lru_cache

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetricsF, QImage, QPainter, QPainterPath, QPen, QPixmap, QPolygonF

from flyclock.clip_library import ANIMATION_FPS, FACE_RADIUS, FRAMES_PER_RECORDED, LIMB_TIPS, POINT_NAMES
from flyclock.timeline import HAND_FADE_SEC, TRAIL_SEC, hand_angles

# How the face looks from a given width up, largest first. Lengths other than min_width are in thorax lengths.
#   min_width: smallest face width for the look, pixels
#   numbers: hours written on the face; number_height: font size
#   tick_step: minutes between ticks; tick_width: width of the hour ticks
#   dots: 'all' tracked points or only the 'hands'; dot_size: diameter
#   hour_width, minute_width: widest part of each hand; trail_width: width of the trails
LOOKS = [
    dict(min_width=400, numbers=range(1, 13), number_height=.46, tick_step=1, tick_width=.066,
         dots='all', dot_size=.178, hour_width=.46, minute_width=.18, trail_width=.083),
    dict(min_width=200, numbers=(3, 6, 9, 12), number_height=.75, tick_step=5, tick_width=.1,
         dots='all', dot_size=.25, hour_width=.6, minute_width=.26, trail_width=.12),
    dict(min_width=0, numbers=(), number_height=0., tick_step=15, tick_width=.22,
         dots='hands', dot_size=.5, hour_width=.85, minute_width=.42, trail_width=.2)]
MINUTE_TICK_SHARE = .4            # width of a minute tick / width of an hour tick
RIM_SHARE = .035                  # width of the dark ring around the face / width of the clock
NUMBER_RADIUS = 3.22              # distance of the numbers from the centre
TRAIL_PIECE_FRAMES = 6            # animation frames in each piece of a trail that has a single opacity
LABEL_HEIGHT, MIN_LABEL_PIXELS = .3, 9               # font size of the label: thorax lengths, and smallest in pixels
MAX_LABEL_SHARE = .7              # largest label width / width of the clock
WIDEST_AT = .28                   # where a hand is widest, as a fraction of its length
HAND_OPACITY, TRAIL_OPACITY = .8, .8
PLAIN_HOUR_LENGTH, PLAIN_MINUTE_LENGTH = 1.7, 2.6    # hands that do not follow a limb
MIN_DIRECT_SHRINK = .6            # clip pictures shrunk to less than this fraction are resized with averaging first
PLAIN_OUTLINE = .05               # width of the dark outline of those hands
INK, FACE_COLOR = '#12141c', '#d2d2d2'
FONT_FAMILIES = ['Lato', 'DejaVu Sans', 'Sans Serif']

LIMB_COLORS = {'right front leg': '#e5383b', 'right middle leg': '#f77f00', 'right back leg': '#e0ac00', 'right wing': '#4caf50',
               'left wing': '#00a6a6', 'left back leg': '#3a86ff', 'left middle leg': '#7b4fe0', 'left front leg': '#d63fa8'}
HEAD_COLOR, TRUNK_COLOR = '#7fe7ff', '#c6ff4d'
# Points that are not at the tip of a limb. The front corners of the thorax match the front leg beside them.
POINT_COLORS = {'antennae_midpoint': HEAD_COLOR, 'left_eye': HEAD_COLOR, 'right_eye': HEAD_COLOR,
                'base_thorax': TRUNK_COLOR, 'tip_abdomen': TRUNK_COLOR,
                'left_front_thorax': LIMB_COLORS['left front leg'], 'right_front_thorax': LIMB_COLORS['right front leg'],
                'left_middle_femur_base': LIMB_COLORS['left middle leg'], 'left_middle_femur_tibia_joint': LIMB_COLORS['left middle leg'],
                'right_middle_femur_base': LIMB_COLORS['right middle leg'], 'right_middle_femur_tibia_joint': LIMB_COLORS['right middle leg'],
                'left_outer_wing': LIMB_COLORS['left wing'], 'right_outer_wing': LIMB_COLORS['right wing'],
                **{tip: LIMB_COLORS[limb] for limb, tip in LIMB_TIPS.items()}}
TIP_IDX = {limb: POINT_NAMES.index(tip) for limb, tip in LIMB_TIPS.items()}


def look_for_width(width):
    """
    look = look_for_width(width)
    Chooses how much detail to draw.
    Inputs:
    width: width of the clock; float, pixels
    Outputs:
    look: entry of LOOKS; dict
    """
    return next(look for look in LOOKS if width >= look['min_width'])


def hand_outline(tip, width):
    """
    outline = hand_outline(tip, width)
    Computes a clock hand that widens from the centre of the clock and then tapers to a point.
    Inputs:
    tip: where the hand ends; 2-vector
    width: size of the hand at its widest; float
    Outputs:
    outline: corners of the hand; 4 x 2
    """
    across = np.array([-tip[1], tip[0]]) / max(np.hypot(*tip), 1e-6) * width / 2
    return np.array([[0, 0], WIDEST_AT * tip + across, tip, WIDEST_AT * tip - across])


def color_with_opacity(name, opacity):
    """
    color = color_with_opacity(name, opacity)
    Makes a partly transparent colour.
    Inputs:
    name: colour such as '#12141c'; str
    opacity: 0 to 1; float
    Outputs:
    color: QColor
    """
    color = QColor(name); color.setAlphaF(min(max(float(opacity), 0.), 1.))
    return color


def mix_pictures(clips, layers):
    """
    picture = mix_pictures(clips, layers)
    Blends the video frames that are visible at one moment.
    Inputs:
    clips: clip of each layer, from ClipLibrary.load; list of dicts
    layers: from Player.layers; list of dicts
    Outputs:
    picture: size x size, uint8
    """
    mixed = 0.
    for clip, layer in zip(clips, layers):
        last = len(clip['images']) - 1
        position = min(int(layer['elapsed'] * ANIMATION_FPS) / FRAMES_PER_RECORDED, last)     # in recorded frames
        k = int(position); part = position - k
        for frame, share in ((k, 1 - part), (min(k + 1, last), part)):
            if share * layer['weight'] > 0:
                mixed = mixed + np.float32(share * layer['weight']) * clip['images'][frame]
    return np.clip(np.round(mixed), 0, 255).astype(np.uint8)


def trail_piece(clip, limb, start, end):
    """
    piece = trail_piece(clip, limb, start, end)
    Finds the path of a limb tip over a few frames. Keeps it in the clip under 'trail_pieces', since each is drawn many times.
    Inputs:
    clip: from ClipLibrary.load; dict
    limb: key of LIMB_TIPS; str
    start, end: first and last animation frame; ints
    Outputs:
    piece: the tip's positions in thorax lengths; QPolygonF
    """
    pieces = clip.setdefault('trail_pieces', {}); key = limb, start, end
    if key not in pieces:
        pieces[key] = QPolygonF([QPointF(x, y) for x, y in clip['poses'][start:end + 1, TIP_IDX[limb]].tolist()])
    return pieces[key]


@lru_cache(8)
def ticks_and_numbers(face_pixels, pixel_ratio, look_idx):
    """
    marks = ticks_and_numbers(face_pixels, pixel_ratio, look_idx)
    Draws the ticks and numbers on a transparent picture, and remembers it, since they only change with the size.
    Inputs:
    face_pixels: radius of the face; float, pixels
    pixel_ratio: screen pixels per pixel; float
    look_idx: index into LOOKS; int
    Outputs:
    marks: square picture of the whole face; QPixmap
    """
    look = LOOKS[look_idx]; scale = face_pixels / FACE_RADIUS            # pixels per thorax length
    size = int(np.ceil(2 * face_pixels * pixel_ratio))
    marks = QPixmap(size, size); marks.setDevicePixelRatio(pixel_ratio); marks.fill(Qt.transparent)
    painter = QPainter(marks); painter.setRenderHint(QPainter.Antialiasing); painter.translate(face_pixels, face_pixels)
    for minute in range(0, 60, look['tick_step']):
        direction = np.array([np.sin(np.radians(6 * minute)), -np.cos(np.radians(6 * minute))]) * scale              # y down
        is_hour = minute % 5 == 0
        painter.setPen(QPen(QColor(INK), look['tick_width'] * (1 if is_hour else MINUTE_TICK_SHARE) * scale, Qt.SolidLine, Qt.FlatCap))
        painter.drawLine(QPointF(*(direction * (FACE_RADIUS - (.3 if is_hour else .15)))), QPointF(*(direction * FACE_RADIUS)))
    font = QFont(); font.setFamilies(FONT_FAMILIES); font.setBold(True); font.setPixelSize(max(1, round(look['number_height'] * scale)))
    for number in look['numbers']:
        angle = np.radians(30 * number)
        path = QPainterPath(); path.addText(0, 0, font, str(number))
        path.translate(QPointF(np.sin(angle), -np.cos(angle)) * NUMBER_RADIUS * scale - path.boundingRect().center())
        # a light outline keeps the number readable over a dark part of the video
        painter.strokePath(path, QPen(QColor(FACE_COLOR), font.pixelSize() * .15, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.fillPath(path, QColor(INK))
    painter.end()
    return marks


def draw_clock(painter, centre, width, library, layers, label=''):
    """
    draw_clock(painter, centre, width, library, layers, label='')
    Draws the whole clock.
    Inputs:
    painter: where to draw; active QPainter
    centre: centre of the clock; QPointF
    width: width of the clock; float, pixels
    library: source of the clips; ClipLibrary
    layers: what to show, from Player.layers; list of dicts
    label: short text on the lower edge of the clock; str
    """
    look = look_for_width(width)
    face_pixels = width / 2 * (1 - 2 * RIM_SHARE)                       # radius of the face
    scale = face_pixels / FACE_RADIUS                                   # pixels per thorax length

    def to_screen(point):
        """
        screen_point = to_screen(point)
        Converts a position on the clock face to pixels.
        Inputs:
        point: x and y in thorax lengths, y up; 2-vector
        Outputs:
        screen_point: QPointF
        """
        return QPointF(centre.x() + float(point[0]) * scale, centre.y() - float(point[1]) * scale)

    def draw_dot(point, color):
        """
        draw_dot(point, color)
        Draws one round dot.
        Inputs:
        point: position in thorax lengths; 2-vector
        color: QColor
        """
        painter.setPen(Qt.NoPen); painter.setBrush(color)
        painter.drawEllipse(to_screen(point), look['dot_size'] / 2 * scale, look['dot_size'] / 2 * scale)

    painter.save()
    painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    # dark ring, then the face
    painter.setPen(Qt.NoPen); painter.setBrush(QColor(INK)); painter.drawEllipse(centre, width / 2, width / 2)
    painter.setBrush(QColor(FACE_COLOR)); painter.drawEllipse(centre, face_pixels, face_pixels)

    # video of the fly
    clips = [library.load(layer['clock_minute']) for layer in layers]
    picture = mix_pictures(clips, layers); size = len(picture)
    image = QImage(picture.data, size, size, size, QImage.Format_Grayscale8)
    screen_size = round(2 * face_pixels * painter.device().devicePixelRatioF())
    if screen_size < MIN_DIRECT_SHRINK * size:
        # shrinking this much while painting would skip pixels
        image = image.scaled(screen_size, screen_size, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    square = QRectF(centre.x() - face_pixels, centre.y() - face_pixels, 2 * face_pixels, 2 * face_pixels)
    circle = QPainterPath(); circle.addEllipse(square)
    painter.save(); painter.setClipPath(circle); painter.drawImage(square, image); painter.restore()

    # trails behind the limb tips of the newest clip, drawn in thorax lengths
    clip, layer = clips[-1], layers[-1]
    now = int(layer['elapsed'] * ANIMATION_FPS); trail_frames = int(TRAIL_SEC * ANIMATION_FPS); last = len(clip['poses']) - 1
    painter.save(); painter.translate(centre); painter.scale(scale, -scale); painter.setBrush(Qt.NoBrush)
    for limb in LIMB_TIPS if look['dots'] == 'all' else (clip['hour_limb'], clip['minute_limb']):
        # each piece is one line of a single opacity; pieces start at fixed frames, so they do not shift between pictures
        for start in range(max(0, now - trail_frames) // TRAIL_PIECE_FRAMES * TRAIL_PIECE_FRAMES, min(now, last), TRAIL_PIECE_FRAMES):
            end = min(start + TRAIL_PIECE_FRAMES, now, last)
            opacity = TRAIL_OPACITY * (1 - (now - (start + end) / 2) / trail_frames) * layer['weight']
            painter.setPen(QPen(color_with_opacity(LIMB_COLORS[limb], opacity), look['trail_width'], Qt.SolidLine, Qt.FlatCap, Qt.RoundJoin))
            painter.drawPolyline(trail_piece(clip, limb, start, end))
    painter.restore()

    ratio = painter.device().devicePixelRatioF()
    painter.drawPixmap(centre - QPointF(face_pixels, face_pixels), ticks_and_numbers(face_pixels, ratio, LOOKS.index(look)))

    # hands and dots; the hands appear once the fly has stopped
    for clip, layer in zip(clips, layers):
        frame = min(int(layer['elapsed'] * ANIMATION_FPS), len(clip['poses']) - 1); pose = clip['poses'][frame]      # points x 2
        shown = np.clip((layer['elapsed'] - library.movement_sec(layer['clock_minute'])) / HAND_FADE_SEC, 0, 1) * layer['weight']
        hour_tip, minute_tip = pose[TIP_IDX[clip['hour_limb']]], pose[TIP_IDX[clip['minute_limb']]]
        hour_color, minute_color = LIMB_COLORS[clip['hour_limb']], LIMB_COLORS[clip['minute_limb']]
        if not clip['shows_time']:
            # this fly stands in for a missing clip, so plain hands show the time
            hour_color = minute_color = 'white'
            hour_tip, minute_tip = (length * np.array([np.sin(np.radians(angle)), np.cos(np.radians(angle))])
                                    for length, angle in zip((PLAIN_HOUR_LENGTH, PLAIN_MINUTE_LENGTH), hand_angles(layer['clock_minute'])))
        # the hour hand lies on top of the minute hand, and both under the dots
        painter.setPen(Qt.NoPen if clip['shows_time'] else QPen(color_with_opacity(INK, shown), PLAIN_OUTLINE * scale))
        if shown > 0:
            for tip, hand_width, color in ((minute_tip, look['minute_width'], minute_color), (hour_tip, look['hour_width'], hour_color)):
                painter.setBrush(QBrush(color_with_opacity(color, HAND_OPACITY * shown)))
                painter.drawPolygon(QPolygonF([to_screen(corner) for corner in hand_outline(tip, hand_width)]))
        if look['dots'] == 'all':
            for name, point in zip(POINT_NAMES, pose):
                draw_dot(point, color_with_opacity(POINT_COLORS[name], layer['weight']))
        elif clip['shows_time']:
            for tip, color in ((minute_tip, minute_color), (hour_tip, hour_color)):
                draw_dot(tip, color_with_opacity(color, layer['weight']))
    # centre of the thorax, where the hands start
    draw_dot((0, 0), QColor('white'))

    if label:
        # light text on a dark tab that continues the ring at the bottom of the clock
        font = QFont(); font.setFamilies(FONT_FAMILIES); font.setBold(True)
        font.setPixelSize(round(max(LABEL_HEIGHT * scale, MIN_LABEL_PIXELS)))
        text_width = QFontMetricsF(font).horizontalAdvance(label)
        if text_width > MAX_LABEL_SHARE * width:
            font.setPixelSize(max(1, int(font.pixelSize() * MAX_LABEL_SHARE * width / text_width)))
            text_width = QFontMetricsF(font).horizontalAdvance(label)
        tab_width, tab_height = text_width + font.pixelSize(), font.pixelSize() * 1.35
        # the lower corners of the tab touch the edge of the clock
        bottom = centre.y() + np.sqrt((width / 2) ** 2 - (tab_width / 2) ** 2)
        tab = QRectF(centre.x() - tab_width / 2, bottom - tab_height, tab_width, tab_height)
        painter.setPen(Qt.NoPen); painter.setBrush(QColor(INK)); painter.drawRoundedRect(tab, tab_height / 3, tab_height / 3)
        painter.setFont(font); painter.setPen(QColor('white')); painter.drawText(tab, Qt.AlignCenter, label)
    painter.restore()
