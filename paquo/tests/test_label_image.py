import numpy as np
import pytest
import shapely
from shapely.geometry import LineString
from shapely.geometry import MultiPoint
from shapely.geometry import Point
from shapely.geometry import Polygon
from shapely.geometry import box

from paquo._labels import label_image_to_geometries
from paquo.classes import QuPathPathClass
from paquo.pathobjects import QuPathPathAnnotationObject
from paquo.pathobjects import QuPathPathDetectionObject
from paquo.projects import QuPathProject


@pytest.fixture
def entry(tmp_path, svs_small):
    with QuPathProject(tmp_path / "project", mode="x") as qp:
        yield qp.add_image(svs_small)


def as_array(text):
    return np.array([list(map(int, line)) for line in text.split()])


@pytest.mark.parametrize(
    "text,geom_type,num_holes", [
        ("1", "Polygon", 0),
        ("111 101 111", "Polygon", 1),
        # pixels that only touch at a corner aren't connected
        ("10 01", "MultiPolygon", 0),
        # the outline touches itself, inside and outside
        ("111 101 110", "Polygon", 1),
        ("1111 1011 1101 1111", "Polygon", 2),
        # another object in a hole
        ("11111 10001 10101 10001 11111", "MultiPolygon", 1),
        ("11111 12221 12121 12221 11111", "MultiPolygon", 1),
    ],
)
def test_outline_of_labels(text, geom_type, num_holes):
    labels = as_array(text)
    geometry = label_image_to_geometries(labels)[1]
    assert geometry.is_valid
    assert geometry.geom_type == geom_type
    assert sum(len(p.interiors) for p in shapely.get_parts(geometry)) == num_holes
    assert geometry.area == (labels == 1).sum()


def test_outline_of_random_labels():
    rng = np.random.default_rng(0)
    for _ in range(200):
        labels = rng.integers(0, 4, rng.integers(1, 12, size=2))
        geometries = label_image_to_geometries(labels)
        assert set(geometries) == set(labels[labels != 0])
        for label, geometry in geometries.items():
            y, x = np.nonzero(labels == label)
            assert geometry.is_valid
            assert geometry.equals(shapely.union_all(shapely.box(x, y, x + 1, y + 1)))


@pytest.mark.parametrize("downsample", [1, 2, 3.7])
def test_label_image_roundtrip(entry, downsample):
    region = (100, 200, 300, 150)
    shape = entry.read_region(region, downsample=downsample).shape[:2]
    labels = np.random.default_rng(0).integers(0, 5, shape)

    objects = entry.add_label_image(labels, region, downsample=downsample)

    assert list(objects) == [1, 2, 3, 4]
    np.testing.assert_array_equal(entry.to_label_image(region, downsample=downsample), labels)


def test_to_label_image(entry):
    h = entry.hierarchy
    tumor, stroma = QuPathPathClass("Tumor"), QuPathPathClass("Stroma")
    parent = h.add_annotation(box(10, 10, 20, 20), path_class=tumor)
    h.add_annotation(box(12, 12, 14, 14), path_class=stroma, parent=parent)
    # covers the center of one pixel only
    h.add_annotation(Polygon([(0.4, 0.4), (1.4, 0.4), (0.4, 1.4)]))
    detection = h.add_detection(box(0, 0, 5, 5))

    full = entry.to_label_image()
    assert full.dtype == np.int32
    assert full.shape == (entry.height, entry.width)

    region = (0, 0, 30, 25)
    labels = entry.to_label_image(region)
    np.testing.assert_array_equal(labels, full[:25, :30])
    # labels are the position in annotations + 1
    for value, annotation in enumerate(h.annotations, start=1):
        assert (labels == value).sum() == {"Tumor": 96, "Stroma": 4}.get(getattr(annotation.path_class, "id", None), 1)

    expected = np.zeros((25, 30))
    expected[10:20, 10:20] = 7
    np.testing.assert_array_equal(entry.to_label_image(region, labels={"Tumor": 7}), expected)
    expected[0, 0] = 1
    expected[12:14, 12:14] = 0
    np.testing.assert_array_equal(entry.to_label_image(region, labels={"Tumor": 7, "Stroma": 0, None: 1}), expected)

    expected = np.zeros((25, 30))
    expected[:5, :5] = 1
    np.testing.assert_array_equal(entry.to_label_image(region, objects=[detection]), expected)


def test_to_label_image_lines_and_points(entry):
    entry.hierarchy.add_annotation(LineString([(1, 1), (4, 1), (4, 3)]))
    entry.hierarchy.add_annotation(Point(2.5, 3.5))
    entry.hierarchy.add_annotation(MultiPoint([(0, 0), (100, 100)]))
    np.testing.assert_array_equal(
        entry.to_label_image((0, 0, 6, 5), labels={None: 1}),
        as_array("100000 011110 000010 001010 000000"),
    )


def test_label_image_planes(entry):
    annotation = QuPathPathAnnotationObject.from_shapely(box(0, 0, 5, 5), image_plane=(3, 2))
    entry.hierarchy.annotations.add(annotation)
    assert not entry.to_label_image((0, 0, 10, 10)).any()

    # changing the roi doesn't change the plane
    annotation.update_roi(box(0, 0, 8, 8))
    assert not entry.to_label_image((0, 0, 10, 10)).any()
    assert annotation.java_object.getROI().getZ() == 3
    assert annotation.java_object.getROI().getT() == 2


def test_add_label_image(tmp_path, svs_small):
    # the full image at a lower resolution
    height, width = 100, 75
    labels = np.zeros((height, width), dtype=np.uint16)
    labels[:50] = 5
    labels[60:70, 10:20] = 300
    tumor = QuPathPathClass("Tumor")

    with QuPathProject(tmp_path / "project", mode="x") as qp:
        entry = qp.add_image(svs_small)
        annotations = entry.add_label_image(labels, path_classes={300: tumor})
        annotations[5].name = "top"
        detections = entry.add_label_image(labels == 300, as_detections=True, path_classes=tumor)
        assert list(detections) == [1]

    with QuPathProject(tmp_path / "project", mode="r") as qp:
        entry, = qp.images
        top, other = sorted(entry.hierarchy.annotations, key=lambda a: a.roi.bounds[1])
        assert top.name == "top"
        assert top.path_class is None
        assert top.roi.equals_exact(box(0, 0, entry.width, entry.height / 2), 1e-3, normalize=True)
        assert other.path_class == tumor
        detection, = entry.hierarchy.detections
        assert isinstance(detection, QuPathPathDetectionObject)
        assert detection.path_class == tumor
        assert detection.roi.equals(other.roi)


def test_analyze_annotation_with_mask(entry):
    """segment the pixels in the area of an annotation"""
    annotation = entry.hierarchy.add_annotation(Point(500, 500).buffer(100))
    pixels = entry.read_region(annotation, downsample=2)
    mask = entry.to_label_image(annotation, downsample=2, objects=[annotation]) == 1
    assert mask.shape == pixels.shape[:2]
    assert mask.sum() * 4 == pytest.approx(annotation.roi.area, rel=0.01)

    result, = entry.add_label_image(mask, annotation, downsample=2).values()
    assert result.roi.symmetric_difference(annotation.roi).area < 0.05 * annotation.roi.area


@pytest.mark.parametrize(
    "error,labels,kwargs", [
        (ValueError, np.zeros((5, 5, 3), dtype=int), {}),
        (ValueError, np.zeros((0, 5), dtype=int), {}),
        (ValueError, np.full((5, 5), -1), {"region": (0, 0, 5, 5)}),
        (TypeError, np.zeros((5, 5)), {}),
        # doesn't fit to the region
        (ValueError, np.ones((10, 20), dtype=int), {"region": (0, 0, 100, 200)}),
        (ValueError, np.ones((10, 10), dtype=int), {"region": (0, 0, 100, 100), "downsample": 5}),
    ],
)
def test_add_invalid_label_image(entry, error, labels, kwargs):
    with pytest.raises(error):
        entry.add_label_image(labels, **kwargs)
    assert len(entry.hierarchy) == 0


@pytest.mark.parametrize("labels", [{"a": -1}, {"a": 2**24}, {"a": "b"}])
def test_to_label_image_invalid_labels(entry, labels):
    with pytest.raises(ValueError):
        entry.to_label_image((0, 0, 10, 10), labels=labels)
