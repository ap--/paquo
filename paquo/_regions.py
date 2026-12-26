"""helpers to select image regions and to convert their pixels to numpy arrays"""
import math
from collections.abc import Iterable
from collections.abc import Sequence
from typing import Any
from typing import NamedTuple
from typing import Union

import jpype
import numpy as np
from shapely.geometry.base import BaseGeometry

from paquo.pathobjects import _PathROIObject

# (x, y, width, height), a shapely geometry, a path object or None for the full image
RegionLike = Union[tuple[float, float, float, float], BaseGeometry, _PathROIObject, None]

# Java arrays and images can't be larger
_JAVA_MAX_SIZE = 2**31 - 1
# number of values copied from Java to Python at once
_BUFFER_SIZE = 2**22


class Region(NamedTuple):
    """a region of an image plane, in pixels of the full resolution image"""
    x: int
    y: int
    width: int
    height: int
    z: int
    t: int
    downsample: float

    @property
    def shape(self) -> tuple[int, int]:
        """(height, width) of the region after downsampling, calculated like in QuPath"""
        height, width = (max(1, math.floor(v / self.downsample + 0.5)) for v in (self.height, self.width))
        return height, width


def _get_bounds(region: RegionLike, image_width: int, image_height: int) -> tuple[float, float, float, float]:
    if region is None:
        return 0, 0, image_width, image_height
    if isinstance(region, (BaseGeometry, _PathROIObject)):
        if isinstance(region, BaseGeometry):
            geometry = region
        elif region.java_object.getROI() is not None:
            geometry = region.roi
        else:
            raise ValueError("the object has no roi")
        if geometry.is_empty:
            raise ValueError("the geometry is empty")
        min_x, min_y, max_x, max_y = geometry.bounds
        return min_x, min_y, max_x, max_y
    try:
        x, y, width, height = (float(v) for v in region)
    except (TypeError, ValueError):
        raise TypeError(
            f"region requires (x, y, width, height), a shapely geometry or a path object, got: {region!r}"
        ) from None
    if not (width > 0 and height > 0):
        raise ValueError(f"width and height of a region must be greater than 0, got: {region!r}")
    return x, y, x + width, y + height


def resolve_region(
    region: RegionLike,
    *,
    image_shape: tuple[int, int, int, int],
    downsample: float,
    z: int | None,
    t: int | None,
) -> Region:
    """clip a region to the image and validate it

    image_shape is (timepoints, z-slices, height, width)
    """
    num_t, num_z, image_height, image_width = image_shape

    if not (downsample > 0 and math.isfinite(downsample)):
        raise ValueError(f"downsample must be greater than 0, got: {downsample!r}")

    min_x, min_y, max_x, max_y = _get_bounds(region, image_width, image_height)
    x0, y0 = max(0, math.floor(min_x)), max(0, math.floor(min_y))
    # points and lines cover at least one pixel
    x1 = min(image_width, max(math.ceil(max_x), math.floor(min_x) + 1))
    y1 = min(image_height, max(math.ceil(max_y), math.floor(min_y) + 1))
    if x0 >= x1 or y0 >= y1:
        raise ValueError(f"region is outside of the image with width={image_width} and height={image_height}")

    # objects know on which plane they are
    if isinstance(region, _PathROIObject):
        roi = region.java_object.getROI()
        z = int(roi.getZ()) if z is None else z
        t = int(roi.getT()) if t is None else t
    z, t = z or 0, t or 0
    if not 0 <= z < num_z:
        raise ValueError(f"z={z} is not available, the image has {num_z} z-slice(s)")
    if not 0 <= t < num_t:
        raise ValueError(f"t={t} is not available, the image has {num_t} timepoint(s)")

    out = Region(x0, y0, x1 - x0, y1 - y0, z, t, float(downsample))
    height, width = out.shape
    if height * width > _JAVA_MAX_SIZE:
        raise ValueError(
            f"region is too large: {width}x{height} pixels. Use a higher downsample, or multiple smaller regions"
        )
    return out


def resolve_downsample(
    region: Region, shape: tuple[int, ...], downsample: float | None
) -> tuple[float, float]:
    """return the size (x, y) of the pixels of an array that covers the region"""
    height, width = shape
    if downsample is None:
        # Sizes are rounded, or might come from another tool that rounds down or up.
        # So check if there's a downsample for which both are off by less than a pixel.
        smallest = max(region.width / (width + 1), region.height / (height + 1))
        largest = min(region.width / max(width - 1, 1e-9), region.height / max(height - 1, 1e-9))
        fits = smallest < largest
        scale = region.width / width, region.height / height
    else:
        fits = abs(region.width / downsample - width) < 1 and abs(region.height / downsample - height) < 1
        fits = fits or region.shape == (height, width)
        scale = downsample, downsample
    if not fits:
        raise ValueError(
            f"array with height={height} and width={width} doesn't fit to the "
            f"region with height={region.height} and width={region.width}"
            + (f" and downsample={downsample}" if downsample is not None else "")
        )
    return scale


def resolve_channels(channels: int | str | Iterable[int | str] | None, names: Sequence[str]) -> list[int]:
    """convert channel names and indices to a list of indices"""
    if channels is None:
        return list(range(len(names)))
    if isinstance(channels, (int, str)):
        channels = [channels]
    out = []
    for channel in channels:
        if isinstance(channel, str) and channel in names:
            out.append(names.index(channel))
        elif not isinstance(channel, str) and 0 <= channel < len(names):
            out.append(int(channel))
        else:
            raise ValueError(f"channel {channel!r} is not available, the image has: {', '.join(map(repr, names))}")
    if not out:
        raise ValueError("requires at least one channel")
    return out


def raster_to_array(raster: Any, bands: Sequence[int], dtype: "np.dtype[Any]") -> "np.ndarray[Any, Any]":
    """copy bands of a java.awt.image.Raster to an array with shape (height, width, bands)"""
    height, width = int(raster.getHeight()), int(raster.getWidth())
    out = np.empty((height, width, len(bands)), dtype=dtype)
    java_type = jpype.JDouble if dtype.kind == "f" else jpype.JInt
    max_rows = max(1, _BUFFER_SIZE // width)
    for y in range(0, height, max_rows):
        rows = min(max_rows, height - y)
        buffer = java_type[rows * width]
        for idx, band in enumerate(bands):
            raster.getSamples(0, y, width, rows, band, buffer)
            out[y:y + rows, :, idx] = np.array(buffer).reshape(rows, width)
    return out
