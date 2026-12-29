import shutil

import jpype
import numpy as np
import pytest
from shapely.geometry import Point
from shapely.geometry import Polygon
from shapely.geometry import box

from paquo._regions import Region
from paquo._utils import QuPathVersion
from paquo.java import ROIs
from paquo.projects import QuPathProject

WIDTH, HEIGHT = 80, 60
CHANNELS = ["Channel 1", "Channel 2", "Channel 3", "Channel 4"]


def write_imagej_tiff(path, array):
    """write an array with dimensions (t, z, channel, y, x) with QuPath's ImageJ"""
    java_type, signed, bits = {
        "uint8": (jpype.JByte, "int8", 8),
        "uint16": (jpype.JShort, "int16", 16),
        "float32": (jpype.JFloat, "float32", 32),
    }[array.dtype.name]
    num_t, num_z, num_c, height, width = array.shape
    image = jpype.JClass("ij.IJ").createHyperStack("test", width, height, num_c, num_z, num_t, bits)
    for t, z, c in np.ndindex(num_t, num_z, num_c):
        pixels = jpype.JArray(java_type)(array[t, z, c].ravel().view(signed))
        image.getStack().setPixels(pixels, image.getStackIndex(c + 1, z + 1, t + 1))
    assert jpype.JClass("ij.io.FileSaver")(image).saveAsTiffStack(str(path))


@pytest.fixture(scope="module", params=["uint8", "uint16", "float32"])
def multichannel(request, tmp_path_factory):
    """an image entry and its pixels as (t, z, y, x, channel)"""
    path = tmp_path_factory.mktemp("multichannel")
    max_value = {"uint8": 255, "uint16": 65535, "float32": 1.0}[request.param]
    pixels = np.random.default_rng(0).random((2, 3, 4, HEIGHT, WIDTH)) * max_value
    pixels = pixels.astype(request.param)
    write_imagej_tiff(path / "image.tif", pixels)
    with QuPathProject(path / "project", mode="x") as qp:
        yield qp.add_image(path / "image.tif"), np.moveaxis(pixels, 2, -1)


@pytest.fixture(scope="module")
def svs_entry(tmp_path_factory, svs_small):
    with QuPathProject(tmp_path_factory.mktemp("svs") / "project", mode="x") as qp:
        yield qp.add_image(svs_small)


def test_read_region_values(multichannel):
    entry, pixels = multichannel
    assert entry.channel_names == CHANNELS

    full = entry.read_region()
    assert full.dtype == pixels.dtype
    np.testing.assert_array_equal(full, pixels[0, 0])

    part = entry.read_region((5, 7, 20, 10), z=2, t=1, channels=["Channel 3", 0])
    np.testing.assert_array_equal(part, pixels[1, 2, 7:17, 5:25][..., [2, 0]])

    # one channel keeps the dimension
    part = entry.read_region((5, 7, 20, 10), channels="Channel 2")
    np.testing.assert_array_equal(part, pixels[0, 0, 7:17, 5:25, 1:2])


def test_read_region_in_multiple_parts(multichannel, monkeypatch):
    entry, pixels = multichannel
    monkeypatch.setattr("paquo._regions._BUFFER_SIZE", 7 * WIDTH + 1)
    np.testing.assert_array_equal(entry.read_region(), pixels[0, 0])


@pytest.mark.parametrize(
    "region,rows,cols", [
        (box(5.5, 7.2, 24.1, 16.9), slice(7, 17), slice(5, 25)),
        (Polygon([(10, 10), (20, 15), (10, 20)]), slice(10, 20), slice(10, 20)),
        (Point(3, 4), slice(4, 5), slice(3, 4)),
        # clipped to the image
        ((-5, -5, 10, 20), slice(0, 15), slice(0, 5)),
        (Point(WIDTH, HEIGHT).buffer(10), slice(HEIGHT - 10, HEIGHT), slice(WIDTH - 10, WIDTH)),
    ],
    ids=["box", "triangle", "point", "top-left", "bottom-right"],
)
def test_read_region_bounds(multichannel, region, rows, cols):
    entry, pixels = multichannel
    np.testing.assert_array_equal(entry.read_region(region), pixels[0, 0, rows, cols])


def test_read_region_of_annotation(multichannel):
    entry, pixels = multichannel
    annotation = entry.hierarchy.add_annotation(box(5, 7, 25, 17))
    np.testing.assert_array_equal(entry.read_region(annotation), pixels[0, 0, 7:17, 5:25])
    np.testing.assert_array_equal(entry.read_region(annotation.roi.buffer(3)), pixels[0, 0, 4:20, 2:28])

    # use the plane of the annotation
    plane = jpype.JClass("qupath.lib.regions.ImagePlane").getPlane(2, 1)
    annotation.java_object.setROI(ROIs.createRectangleROI(5, 7, 20, 10, plane))
    np.testing.assert_array_equal(entry.read_region(annotation), pixels[1, 2, 7:17, 5:25])
    np.testing.assert_array_equal(entry.read_region(annotation, z=0), pixels[1, 0, 7:17, 5:25])


@pytest.mark.parametrize(
    "error,args,kwargs", [
        (TypeError, ("abc",), {}),
        (TypeError, ((1, 2, 3),), {}),
        (ValueError, ((0, 0, 0, 10),), {}),
        (ValueError, ((WIDTH, 0, 10, 10),), {}),
        (ValueError, (Polygon(),), {}),
        (ValueError, (), {"downsample": 0}),
        (ValueError, (), {"downsample": float("nan")}),
        (ValueError, (), {"downsample": 1e-6}),
        (ValueError, (), {"z": 3}),
        (ValueError, (), {"t": -1}),
        (ValueError, (), {"channels": "abc"}),
        (ValueError, (), {"channels": [4]}),
        (ValueError, (), {"channels": []}),
    ],
)
def test_read_region_invalid_arguments(multichannel, error, args, kwargs):
    entry, _ = multichannel
    with pytest.raises(error):
        entry.read_region(*args, **kwargs)
    with pytest.raises(ValueError, match="no roi"):
        entry.read_region(entry.hierarchy.root)


@pytest.mark.parametrize("downsample", [1, 1.5, 3.3, 10, 64])
def test_read_region_rgb(svs_entry, downsample):
    region = (100, 200, 333, 1001)
    array = svs_entry.read_region(region, downsample=downsample)
    assert array.dtype == np.uint8
    assert array.shape == (*Region(*region, z=0, t=0, downsample=downsample).shape, 3)
    # the example image is pink
    red, green, blue = array.reshape(-1, 3).mean(axis=0)
    assert red > blue > green


def test_read_region_missing_image(tmp_path, svs_small, qupath_version):
    if qupath_version < QuPathVersion("0.3.0"):
        pytest.skip("this version still has the pixels cached")

    image = tmp_path / svs_small.name
    shutil.copy(svs_small, image)
    with QuPathProject(tmp_path / "project", mode="x") as qp:
        qp.add_image(image).hierarchy.add_annotation(box(0, 0, 10, 10))
    del qp
    image.unlink()

    entry, = QuPathProject(tmp_path / "project", mode="r").images
    assert entry.channel_names == ["Red", "Green", "Blue"]
    with pytest.raises(FileNotFoundError, match=svs_small.name):
        entry.read_region((0, 0, 10, 10))
