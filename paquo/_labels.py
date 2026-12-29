"""helpers to convert between geometries and label images"""
from collections.abc import Iterable
from typing import Any

import numpy as np
import shapely
from shapely.geometry.base import BaseGeometry

from paquo._regions import Region
from paquo.java import BasicStroke
from paquo.java import BufferedImage
from paquo.java import Color
from paquo.java import RenderingHints
from paquo.pathobjects import _PathROIObject

# labels are drawn as RGB colors
MAX_LABEL = 2**24 - 1


def draw_label_image(region: Region, labeled_objects: Iterable[tuple[int, _PathROIObject]]) -> "np.ndarray[Any, Any]":
    """draw objects with their label, later objects are drawn over earlier ones

    Areas cover all pixels that have their center inside the area. Lines
    and points cover the pixels they're in.
    """
    height, width = region.shape
    image = BufferedImage(width, height, BufferedImage.TYPE_INT_RGB)
    graphics = image.createGraphics()
    graphics.setRenderingHint(RenderingHints.KEY_ANTIALIASING, RenderingHints.VALUE_ANTIALIAS_OFF)
    graphics.setRenderingHint(RenderingHints.KEY_STROKE_CONTROL, RenderingHints.VALUE_STROKE_PURE)
    graphics.setStroke(BasicStroke(0.0))  # the thinnest possible line
    graphics.scale(1.0 / region.downsample, 1.0 / region.downsample)
    graphics.translate(-region.x, -region.y)

    for label, obj in labeled_objects:
        roi = obj.java_object.getROI()
        if roi is None or int(roi.getZ()) != region.z or int(roi.getT()) != region.t:
            continue
        if roi.isPoint():
            for point in roi.getAllPoints():
                col = int((point.getX() - region.x) // region.downsample)
                row = int((point.getY() - region.y) // region.downsample)
                if 0 <= col < width and 0 <= row < height:
                    image.setRGB(col, row, label)
        else:
            graphics.setColor(Color(label))
            if roi.isArea():
                graphics.fill(roi.getShape())
            else:
                graphics.draw(roi.getShape())
    graphics.dispose()

    label_image = np.array(image.getRaster().getDataBuffer().getData(), dtype=np.int32)
    label_image &= MAX_LABEL  # remove the alpha channel, which is always set
    return label_image.reshape(height, width)


def _find_corners(labels: "np.ndarray[Any, Any]") -> "tuple[np.ndarray[Any, Any], ...]":
    """find all corners of the outlines of the labels

    Returns label, y, x, whether the corner is convex, and if the corner belongs to
    the pixel to the right and below of it.
    """
    padded = np.pad(labels, 1)
    # the four pixels around every corner of the pixel grid
    pixels = {
        (0, 0): padded[:-1, :-1],
        (0, 1): padded[:-1, 1:],
        (1, 0): padded[1:, :-1],
        (1, 1): padded[1:, 1:],
    }
    corners = []
    for (below, right), pixel in pixels.items():
        horizontal = pixels[below, 1 - right]
        vertical = pixels[1 - below, right]
        diagonal = pixels[1 - below, 1 - right]
        convex = (pixel != 0) & (pixel != horizontal) & (pixel != vertical)
        concave = (horizontal != 0) & (horizontal != pixel) & (horizontal == vertical) & (horizontal == diagonal)
        for is_convex, mask, label in ((True, convex, pixel), (False, concave, horizontal)):
            y, x = np.nonzero(mask)
            corners.append((
                label[y, x], y, x, np.full(len(y), is_convex), np.full(len(y), right), np.full(len(y), below)
            ))
    return tuple(np.concatenate(values) for values in zip(*corners))


def _connect_corners(*keys: "np.ndarray[Any, Any]") -> "np.ndarray[Any, Any]":
    """return the other end of the edge for every corner, keys are sorted by the last key first"""
    order = np.lexsort(keys)
    other = np.empty(len(order), dtype=np.int64)
    # corners on the same line are always start and end of an edge in turns
    other[order[0::2]] = order[1::2]
    other[order[1::2]] = order[0::2]
    return other


def _trace_rings(
    horizontal: list[int], vertical: list[int], position: list[int], is_convex: list[bool]
) -> tuple[list[list[int]], list[list[int]]]:
    """follow the edges and return the corners of all outer rings and of all holes

    The first corner of every ring has to be its topmost and leftmost corner.
    """
    outer: list[list[int]] = []
    holes: list[list[int]] = []
    seen = [False] * len(position)
    for start in range(len(position)):
        if seen[start]:
            continue
        ring: list[int] = []
        ring_positions: dict[int, int] = {}
        corner = start
        while True:
            for current, edges in ((corner, horizontal), (horizontal[corner], vertical)):
                seen[current] = True
                pos = position[current]
                if pos in ring_positions:
                    # The ring touches itself, which is not allowed in valid polygons.
                    # The part in between is always a hole.
                    idx = ring_positions[pos]
                    holes.append(ring[idx:])
                    for removed in ring[idx + 1:]:
                        del ring_positions[position[removed]]
                    del ring[idx + 1:]
                else:
                    ring_positions[pos] = len(ring)
                    ring.append(current)
                corner = edges[current]
            if corner == start:
                break
        (outer if is_convex[start] else holes).append(ring)
    return outer, holes


def _make_rings(rings: list[list[int]], coords: "np.ndarray[Any, Any]") -> "np.ndarray[Any, Any]":
    sizes = np.array([len(ring) for ring in rings], dtype=np.int64)
    corners = np.fromiter((corner for ring in rings for corner in ring), dtype=np.int64, count=int(sizes.sum()))
    rings_ = shapely.linearrings(coords[corners], indices=np.repeat(np.arange(len(rings)), sizes))
    return np.asarray(rings_)


def label_image_to_geometries(
    labels: "np.ndarray[Any, Any]",
    *,
    offset: tuple[float, float] = (0, 0),
    scale: tuple[float, float] = (1, 1),
) -> dict[int, BaseGeometry]:
    """return the outline of the pixels of every label, except for 0

    offset and scale are (x, y) and convert from pixels of the label image
    to the coordinates of the geometries.
    """
    label, y, x, is_convex, right, below = _find_corners(labels)
    if len(label) == 0:
        return {}
    # start with the topmost, leftmost corner of every ring
    order = np.lexsort((right, x, y, label))
    label, y, x, is_convex, right, below = (v[order] for v in (label, y, x, is_convex, right, below))

    outer, holes = _trace_rings(
        horizontal=_connect_corners(right, x, y, label).tolist(),
        vertical=_connect_corners(below, y, x, label).tolist(),
        position=(y.astype(np.int64) * (labels.shape[1] + 1) + x).tolist(),
        is_convex=is_convex.tolist(),
    )

    coords = np.column_stack([x, y]) * np.asarray(scale, dtype=float) + np.asarray(offset, dtype=float)
    outer_rings = _make_rings(outer, coords)
    outer_labels = label[[ring[0] for ring in outer]]
    polygons = shapely.polygons(outer_rings)

    if holes:
        # find the smallest polygon with the same label around each hole
        hole_rings = _make_rings(holes, coords)
        first = np.array([min(ring) for ring in holes])
        inside = shapely.points(coords[first] + np.asarray(scale, dtype=float) / 2)
        polygon_idx, hole_idx = shapely.STRtree(inside).query(polygons, predicate="contains")
        same_label = outer_labels[polygon_idx] == label[first[hole_idx]]
        polygon_idx, hole_idx = polygon_idx[same_label], hole_idx[same_label]
        order = np.lexsort((shapely.area(polygons)[polygon_idx], hole_idx))
        hole_idx, unique = np.unique(hole_idx[order], return_index=True)
        polygon_idx = polygon_idx[order][unique]
        order = np.argsort(polygon_idx, kind="stable")
        with_holes, start = np.unique(polygon_idx[order], return_index=True)
        for idx, hole_group in zip(with_holes, np.split(hole_rings[hole_idx[order]], start[1:])):
            polygons[idx] = shapely.polygons(outer_rings[idx], holes=hole_group)

    # outer rings are sorted by label
    values, start = np.unique(outer_labels, return_index=True)
    return {
        int(value): group[0] if len(group) == 1 else shapely.multipolygons(group)
        for value, group in zip(values, np.split(polygons, start[1:]))
    }
