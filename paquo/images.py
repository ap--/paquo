import json
import pathlib
import re
import warnings
import weakref
from collections.abc import Iterable
from collections.abc import Iterator
from collections.abc import Mapping
from collections.abc import MutableMapping
from copy import deepcopy
from enum import Enum
from pathlib import Path
from pathlib import PurePath
from pathlib import PurePosixPath
from pathlib import PureWindowsPath
from typing import TYPE_CHECKING
from typing import Any
from typing import Dict
from typing import List
from typing import Optional
from typing import Union
from urllib.parse import quote
from urllib.parse import urlsplit
from urllib.parse import urlunsplit

import numpy as np

from paquo._labels import MAX_LABEL
from paquo._labels import draw_label_image
from paquo._labels import label_image_to_geometries
from paquo._logging import get_logger
from paquo._logging import redirect
from paquo._regions import Region
from paquo._regions import RegionLike
from paquo._regions import raster_to_array
from paquo._regions import resolve_channels
from paquo._regions import resolve_downsample
from paquo._regions import resolve_region
from paquo._scripts import run_groovy_script
from paquo._utils import cached_property
from paquo.classes import QuPathPathClass
from paquo.hierarchy import PathObjectProxy
from paquo.hierarchy import QuPathPathObjectHierarchy
from paquo.java import URI
from paquo.java import BufferedImage
from paquo.java import DefaultProjectImageEntry
from paquo.java import File
from paquo.java import FileNotFoundException
from paquo.java import ImageData
from paquo.java import ImageType
from paquo.java import IOException
from paquo.java import JavaException
from paquo.java import NoSuchFileException
from paquo.java import OutOfMemoryError
from paquo.java import PathIO
from paquo.java import RegionRequest
from paquo.java import RuntimeException
from paquo.java import String
from paquo.java import URISyntaxException
from paquo.java import compatibility
from paquo.pathobjects import QuPathPathAnnotationObject
from paquo.pathobjects import QuPathPathDetectionObject
from paquo.pathobjects import _PathROIObject

if TYPE_CHECKING:
    import paquo.projects

__all__ = [
    "ImageProvider",
    "QuPathImageType",
    "QuPathProjectImageEntry",
    "SimpleFileImageId",
]

_log = get_logger(__name__)


def __getattr__(name):
    if name == "SimpleURIImageProvider":
        warnings.warn(
            "SimpleURIImageProvider is deprecated. Please use ImageProvider",
            DeprecationWarning,
            stacklevel=2,
        )
        return ImageProvider
    raise AttributeError(name)


# [URI:java-python]
# NOTE: pathlib handles URIs a little different to QuPath's java URIs
#   having looked into it a little bit it seems neither are entirely
#   rfc3986 compliant because they both try to be permissive with
#   broken URIs...
#   For the sake of moving forward we go with the workarounds below.
#   This should all be replaced with rfc3986 compliant URI handling.
def _normalize_pathlib_uris(uri):
    """this will correctly unescape and normalize uri's received from pathlib.Path.as_uri()"""
    # https://docs.oracle.com/javase/7/docs/api/java/net/URI.html section Identities
    try:
        u = URI(uri)
    except URISyntaxException:
        try:
            s = urlsplit(uri)
            s = s._replace(path=quote(s.path))
            uri = urlunsplit(s)
        except ValueError:
            raise ValueError(f"uri not valid '{uri}'")
        else:
            u = URI(uri)
    scheme = u.getScheme()
    if scheme != "file":
        raise ValueError(f"uri unsupported scheme '{uri}'")
    host = u.getHost()
    path = str(u.getPath())
    if host:
        path = f"////{host}{path}"
    elif re.match("^//[^/]+/[a-zA-Z][$]/", path):
        path = f"//{path}"
    try:
        x = URI(
            scheme,
            u.getUserInfo(),
            None,
            u.getPort(),
            path,
            u.getQuery(),
            u.getFragment()
        )
    except URISyntaxException:
        raise ValueError(f"uri syntax error '{uri}'")
    return x


SimpleFileImageId = Union[str, pathlib.Path]


class ImageProvider:
    """Maps image ids to paths and paths to image ids."""

    class FilenamePathId(str):
        """an id that uses the filename as it's identifier"""
        def __eq__(self, other):
            return Path(self).name == Path(other).name

        def __hash__(self):
            return hash(Path(self).name)

        def __repr__(self):  # pragma: no cover
            p = Path(self)
            return f'FilenamePathId("{p.name}", parent="{p.parent}")'

    class URIString(str):
        """string uri's can differ in their string representation and still be identical"""
        # we need some way to normalize uris
        def __eq__(self, other):  # pragma: no cover
            return ImageProvider.compare_uris(self, other)
        __hash__ = str.__hash__  # fixme: this is not correct!

    def uri(self, image_id: SimpleFileImageId) -> Optional['URIString']:
        """accepts a path and returns a URIString"""
        if not isinstance(image_id, (Path, str, ImageProvider.FilenamePathId)):
            raise TypeError("image_id not of correct format")  # pragma: no cover
        if isinstance(image_id, str) and image_id.startswith("file:/"):
            # image_id is uri
            image_id = _normalize_pathlib_uris(image_id)
            return ImageProvider.URIString(image_id)
        img_path = pathlib.Path(image_id).absolute().resolve()
        if not img_path.is_file():
            return None
        return ImageProvider.URIString(img_path.as_uri())

    def id(self, uri: URIString) -> str:
        """accepts a uri string and returns a FilenamePathId"""
        if not isinstance(uri, (str, ImageProvider.URIString)):
            raise TypeError("uri not of correct format")  # pragma: no cover
        return ImageProvider.FilenamePathId(ImageProvider.path_from_uri(uri))

    def rebase(self, *uris: str, **kwargs) -> list[str | None]:
        uri2uri = kwargs.pop('uri2uri', {})
        return [uri2uri.get(uri, None) for uri in uris]

    @staticmethod
    def path_from_uri(uri: str) -> PurePath:
        """
        Parses an URI representing a file system path into a Path.
        """
        # TODO: needs way more tests... See note [URI:java-python]
        java_uri = _normalize_pathlib_uris(uri)
        # test current scheme support
        if str(java_uri.getScheme()) != "file":
            raise NotImplementedError("paquo only supports file:/ URIs as of now")
        else:
            path_str = str(java_uri.getPath())

        host = java_uri.getHost()
        if host:
            path_str = f"//{host}{path_str}"

        # fixme: this should be replaced with something more reliable...
        # check if we encode a windows path
        if re.match(r"/[A-Z]:/[^/]", path_str):
            return PureWindowsPath(path_str[1:])
        elif re.match(r"//(?P<share>[^/]+)/(?P<directory>[^/]+)/", path_str):
            return PureWindowsPath(path_str)
        else:
            return PurePosixPath(path_str)

    @staticmethod
    def uri_from_path(path: PurePath) -> str:
        """
        Convert a python path object to an URI
        """
        # TODO: needs way more tests... See note [URI:java-python]
        if not path.is_absolute():
            raise ValueError("uri_from_path requires an absolute path")
        java_uri = str(_normalize_pathlib_uris(path.as_uri()).toString())
        # fixme: this should be replaced with a rfc3896 compliant solution...
        if re.match("file://([^/]|$)", java_uri):
            uri = f"file:////{java_uri[7:]}"  # network shares have redundant authority on the java side
        # vvv this would only be required if we wouldn't normalize the uri like above
        # elif re.match("file:///([^/]|$)", java_uri):
        #     uri = f"file:/{java_uri[8:]}"  # the local windows absolute paths don't
        else:
            uri = java_uri
        return uri

    @staticmethod
    def compare_uris(a: str, b: str) -> bool:
        """
        Test if two URIs point two the same resource
        """
        # TODO: needs way more tests... See note [URI:java-python]
        uri_a = _normalize_pathlib_uris(a)
        uri_b = _normalize_pathlib_uris(b)
        return bool(uri_a.equals(uri_b))


# noinspection PyPep8Naming
class _RecoveredReadOnlyImageServer:
    """internal. used to allow access to image server metadata recovered from project.qpproj"""

    # noinspection PyMethodParameters,PyPep8Naming
    class _FakeResolutionLevel:
        def __init__(self_, _lvl):
            self_._lvl = _lvl

        def getDownsample(self_):
            return self_._lvl['downsample']

        def getHeight(self_):
            return self_._lvl['height']

        def getWidth(self_):
            return self_._lvl['width']

    # noinspection PyMethodParameters,PyPep8Naming
    class _FakeChannel:
        def __init__(self_, _channel):
            self_._channel = _channel

        def getName(self_):
            return self_._channel['name']

    # noinspection PyMethodParameters,PyPep8Naming
    class _FakeMetadata:
        def __init__(self_, _metadata):
            self_._md = _metadata

        def getChannels(self_):
            # noinspection PyProtectedMember
            return [_RecoveredReadOnlyImageServer._FakeChannel(c) for c in self_._md['channels']]

        def nLevels(self_):
            return len(self_._md.get('levels', []))

        def getLevel(self_, idx):
            _rl = self_._md.get('levels')[idx]
            # noinspection PyProtectedMember
            return _RecoveredReadOnlyImageServer._FakeResolutionLevel(_rl)

    def __init__(self, entry_path: Path):
        server_json_f = Path(entry_path) / "server.json"
        with server_json_f.open('r') as f:
            self._metadata = json.load(f).get('metadata', {})

    def getWidth(self):
        return self._metadata['width']

    def getHeight(self):
        return self._metadata['height']

    def nChannels(self):
        return len(self._metadata['channels'])

    def nZSlices(self):
        return self._metadata['sizeZ']

    def nTimepoints(self):
        return self._metadata['sizeT']

    def getMetadata(self) -> Any:
        # fake the java metadata interface
        _md = deepcopy(self._metadata)
        # noinspection PyProtectedMember
        return _RecoveredReadOnlyImageServer._FakeMetadata(_md)


class _ProjectImageEntryMetadata(MutableMapping):
    """provides a python dict interface for image entry metadata"""

    def __init__(self, image: 'QuPathProjectImageEntry') -> None:
        self._image = image
        self._entry = image.java_object

    def __setitem__(self, k: str, v: str) -> None:
        # noinspection PyProtectedMember
        if self._image._readonly:
            raise AttributeError("project in readonly mode")
        if not isinstance(k, str):
            raise TypeError(f"key must be of type `str` got `{type(k)}`")
        if not isinstance(v, str):
            raise TypeError(f"value must be of type `str` got `{type(v)}`")
        self._entry.putMetadataValue(String(str(k)), String(str(v)))

    def __delitem__(self, k: str) -> None:
        # noinspection PyProtectedMember
        if self._image._readonly:
            raise AttributeError("project in readonly mode")
        if not isinstance(k, str):
            raise TypeError(f"key must be of type `str` got `{type(k)}`")
        self._entry.removeMetadataValue(String(str(k)))

    def __getitem__(self, k: str) -> str:
        if not isinstance(k, str):
            raise TypeError(f"key must be of type `str` got `{type(k)}`")
        v = self._entry.getMetadataValue(String(str(k)))
        if v is None:
            raise KeyError(f"'{k}' not in metadata")
        return str(v)

    def __len__(self) -> int:
        return int(self._entry.getMetadataKeys().size())

    def __iter__(self) -> Iterator[str]:
        return iter(map(str, self._entry.getMetadataKeys()))

    def __contains__(self, item):
        return bool(self._entry.containsMetadata(String(str(item))))

    def clear(self) -> None:
        # noinspection PyProtectedMember
        if self._image._readonly:
            raise AttributeError("project in readonly mode")
        self._entry.clearMetadata()

    def __repr__(self):
        return f"Metadata({repr(dict(self))})"


class _ImageDataProperties(MutableMapping):
    """provides a python dict interface for image data properties"""

    def __init__(self, image: 'QuPathProjectImageEntry') -> None:
        self._image = image
        # noinspection PyProtectedMember
        self._image_data = image._image_data
        self._unloaded = False

    @property
    def _readonly(self) -> bool:
        # noinspection PyProtectedMember
        return self._unloaded or self._image._readonly

    def __setitem__(self, k: str, v: Any) -> None:
        if self._readonly:
            raise AttributeError("project in readonly mode")
        if not isinstance(k, str):
            raise TypeError(f"key must be of type `str` got `{type(k)}`")
        self._image_data.setProperty(String(k), v)

    def __delitem__(self, k: str) -> None:
        if self._readonly:
            raise AttributeError("project in readonly mode")
        if not isinstance(k, str):
            raise TypeError(f"key must be of type `str` got `{type(k)}`")
        self._image_data.removeProperty(String(k))

    def __getitem__(self, k: str) -> Any:
        if not isinstance(k, str):
            raise TypeError(f"key must be of type `str` got `{type(k)}`")
        if k not in self:
            raise KeyError(f"'{k}' not in metadata")
        v = self._image_data.getProperty(String(k))
        return v

    def __contains__(self, item: Any) -> bool:
        if not isinstance(item, str):
            return False
        return bool(
            self._image_data.getProperties().containsKey(String(item))
        )

    def __len__(self) -> int:
        return int(self._image_data.getProperties().size())

    def __iter__(self) -> Iterator[str]:
        return iter(map(str, dict(self._image_data.getProperties())))

    def __repr__(self):
        return f"Properties({repr(dict(self))})"


def _out_of_memory_message(action: str) -> str:
    return (
        f"not enough Java memory to {action}. Use a higher downsample, "
        "a smaller region, or increase the memory limit with the setting `java_opts`"
    )


def _close_image_data(image_data: ImageData) -> None:
    """internal: close the image server of the java image data"""
    with redirect(stdout=True, stderr=True):
        try:
            if compatibility.supports_image_data_close:
                image_data.close()  # doesn't open the image if it's not in use
            else:
                server = image_data.getServer()
                if server is not None:
                    server.close()
        except JavaException as err:
            # the image file might not be available
            _log.debug(f"could not close image server: {err}")


# note: this could just be autogenerated by inspecting the ImageType
#   but it's better to be explicit so that all values are defined here
class QuPathImageType(str, Enum):
    """Enum representing image types"""
    java_enum: ImageType

    def __new__(cls, value: str, java_enum: ImageType):
        # noinspection PyArgumentList
        obj = super().__new__(cls, value)
        obj._value_ = value
        obj.java_enum = java_enum
        return obj

    @classmethod
    def from_java(cls, java_enum) -> 'QuPathImageType':
        """internal for converting from java to python"""
        for value in cls.__members__.values():
            if value.java_enum == java_enum:
                return value
        raise ValueError("unsupported java_enum")  # pragma: no cover

    # Brightfield image with hematoxylin and DAB stains.
    BRIGHTFIELD_H_DAB = ("Brightfield (H-DAB)", ImageType.BRIGHTFIELD_H_DAB)
    # Brightfield image with hematoxylin and eosin stains.
    BRIGHTFIELD_H_E = ("Brightfield (H&E)", ImageType.BRIGHTFIELD_H_E)
    # Brightfield image with any stains.
    BRIGHTFIELD_OTHER = ("Brightfield (other)", ImageType.BRIGHTFIELD_OTHER)
    # Fluorescence image.
    FLUORESCENCE = ("Fluorescence", ImageType.FLUORESCENCE)
    # Other image type, not covered by any of the alternatives above.
    OTHER = ("Other", ImageType.OTHER)
    # Image type has not been set.
    UNSET = ("Not set", ImageType.UNSET)


class QuPathProjectImageEntry:
    java_object: DefaultProjectImageEntry

    def __init__(self, entry: DefaultProjectImageEntry,
                 *, _project_ref: Optional['paquo.projects.QuPathProject'] = None) -> None:
        """Wrapper for qupath image entries

        this is normally not instantiated by the user
        """
        if not isinstance(entry, DefaultProjectImageEntry):
            raise ValueError("don't instantiate directly. use `QuPathProject.add_image`")
        self.java_object = entry
        self._project_ref = weakref.ref(_project_ref) if _project_ref else lambda: None
        self._metadata = _ProjectImageEntryMetadata(self)

    @property
    def _readonly(self):
        p = self._project_ref()
        return getattr(p, "_readonly", False) if p else True

    @cached_property
    def _image_data(self):
        with redirect(stdout=True, stderr=True):
            try:
                return self.java_object.readImageData()
            # from java land
            except (IOException, RuntimeException):  # pragma: no cover
                image_data_fn = self.entry_path / "data.qpdata"
                try:
                    image_data = PathIO.readImageData(
                        File(str(image_data_fn)),
                        None, None, BufferedImage
                    )
                except (FileNotFoundException, NoSuchFileException):
                    raise FileNotFoundError("image_data missing")
                return image_data

    @cached_property
    def _properties(self):
        return _ImageDataProperties(self)

    @cached_property
    def _image_server(self):
        try:
            server = self._image_data.getServer()
        except RuntimeException:
            server = None
        if not server:
            _log.warning("recovering readonly from server.json")
            try:
                server = _RecoveredReadOnlyImageServer(self.entry_path)
            except FileNotFoundError:
                if not compatibility.supports_image_server_recovery:
                    raise RuntimeError("QuPath < 0.2.0 is not guaranteed to write server.json")
                raise
        return server

    @property
    def entry_id(self) -> str:
        """the unique image entry id"""
        return str(self.java_object.getID())

    @property
    def entry_path(self) -> Path:
        """path to the image directory"""
        return Path(str(self.java_object.getEntryPath().toString()))

    @property
    def image_name(self) -> str:
        """the image entry name"""
        return str(self.java_object.getImageName())

    @image_name.setter
    def image_name(self, name: str) -> None:
        if self._readonly:
            raise AttributeError("project in readonly mode")
        self.java_object.setImageName(String(name))

    # remove until there's a good use case for this...
    # @property
    # def image_name_original(self) -> Optional[str]:
    #     """original name in case the user has changed the image name"""
    #     org_name = self.java_object.getOriginalImageName()
    #     return str(org_name) if org_name else None

    @property
    def image_type(self) -> QuPathImageType:
        """image type"""
        return QuPathImageType.from_java(self._image_data.getImageType())

    @image_type.setter
    def image_type(self, value: QuPathImageType) -> None:
        if self._readonly:
            raise AttributeError("project in readonly mode")
        if not isinstance(value, QuPathImageType):
            raise TypeError("requires a QuPathImageType enum")
        self._image_data.setImageType(value.java_enum)

    @property
    def description(self) -> str:
        """free text describing the image"""
        text = self.java_object.getDescription()
        if text is None:
            return ""
        return str(text)

    @description.setter
    def description(self, text: str) -> None:
        if self._readonly:
            raise AttributeError("project in readonly mode")
        self.java_object.setDescription(text)

    @property
    def width(self):
        """image width in pixels"""
        return int(self._image_server.getWidth())

    @property
    def height(self):
        """image height in pixels"""
        return int(self._image_server.getHeight())

    @property
    def num_channels(self):
        """number of channels in the image"""
        return int(self._image_server.nChannels())

    @property
    def channel_names(self) -> list[str]:
        """names of the channels in the image"""
        return [str(channel.getName()) for channel in self._image_server.getMetadata().getChannels()]

    @property
    def num_z_slices(self):
        """number of z_slices in the image"""
        return int(self._image_server.nZSlices())

    @property
    def num_timepoints(self):
        """number of time points in the image"""
        return int(self._image_server.nTimepoints())

    @cached_property
    def downsample_levels(self) -> list[dict[str, float]]:
        """downsample levels provided by the image

        Notes
        -----
        The available downsample levels can differ dependent
        on which image backend is used by QuPath
        """
        with redirect(stdout=True, stderr=True):
            md = self._image_server.getMetadata()
        levels = []
        for level in range(int(md.nLevels())):
            resolution_level = md.getLevel(level)
            levels.append({
                'downsample': float(resolution_level.getDownsample()),
                'width': int(resolution_level.getWidth()),
                'height': int(resolution_level.getHeight()),
            })
        return levels

    def _resolve_region(self, region: RegionLike, *, downsample: float, z: int | None, t: int | None) -> Region:
        return resolve_region(
            region,
            image_shape=(self.num_timepoints, self.num_z_slices, self.height, self.width),
            downsample=downsample,
            z=z,
            t=t,
        )

    def read_region(
        self,
        region: RegionLike = None,
        *,
        downsample: float = 1.0,
        channels: int | str | Iterable[int | str] | None = None,
        z: int | None = None,
        t: int | None = None,
    ) -> "np.ndarray[Any, Any]":
        """read the pixels of an image region as a numpy array

        Parameters
        ----------
        region:
            the region to read, either as

            - `(x, y, width, height)` in pixels of the full resolution image
            - a shapely geometry, for example `annotation.roi.buffer(100)`
            - an object of the hierarchy, for example an annotation

            Geometries and objects are read with their bounding box. Default is the
            full image, which should only be used with a high `downsample`.
        downsample:
            2.0 returns half the width and height of the region. The best resolution
            level of the image is used, so this is also faster.
        channels:
            name or index of the channels to return. Default are all channels.
        z:
            index of the z-slice. Default is the z-slice of the object, or 0.
        t:
            index of the timepoint. Default is the timepoint of the object, or 0.

        Returns
        -------
        array:
            the pixels with shape `(height, width, channels)` and the data type of the image

        Notes
        -----
        Regions are clipped to the image, so the array is smaller if a region is
        partially outside of the image.
        """
        server = self._image_server
        if isinstance(server, _RecoveredReadOnlyImageServer):
            raise FileNotFoundError(
                f"image file is not available: '{self.uri}'. "
                "Use `QuPathProject.update_image_paths` if the file was moved."
            )

        bands = resolve_channels(channels, self.channel_names)
        r = self._resolve_region(region, downsample=downsample, z=z, t=t)
        request = RegionRequest.createInstance(
            server.getPath(), r.downsample, r.x, r.y, r.width, r.height, r.z, r.t
        )
        with redirect(stdout=True, stderr=True):
            try:
                if compatibility.supports_read_region:
                    image = server.readRegion(request)
                else:
                    image = server.readBufferedImage(request)
                if image is None:
                    raise OSError(f"no pixels available for {r} of '{self.image_name}'")
                dtype = np.dtype(str(server.getPixelType().name()).lower())
                return raster_to_array(image.getRaster(), bands, dtype)
            except JavaException as err:
                raise OSError(f"can't read {r} of '{self.image_name}': {err}") from err
            except OutOfMemoryError as err:
                raise MemoryError(_out_of_memory_message(f"read {r}")) from err

    def to_label_image(
        self,
        region: RegionLike = None,
        *,
        downsample: float = 1.0,
        objects: Iterable[_PathROIObject] | None = None,
        labels: Mapping[str | None, int] | None = None,
        z: int | None = None,
        t: int | None = None,
    ) -> "np.ndarray[Any, Any]":
        """draw annotations into an array, also known as segmentation mask

        The array matches the pixels returned by `read_region` for the same
        `region` and `downsample`.

        Parameters
        ----------
        region, downsample, z, t:
            see `read_region`. Only objects on this z-slice and timepoint are drawn.
        objects:
            the objects to draw. Default are all annotations of the image.
        labels:
            values for the names of the classes, for example `{"Tumor": 1, "Stroma": 2}`.
            Objects with another class are ignored. Use `None` as the name to include
            objects without a class. By default, every object gets its own label:
            1 for the first of the `objects`, 2 for the second, and so on.

        Returns
        -------
        label_image:
            an int32 array with shape `(height, width)`. The background is 0.

        Notes
        -----
        If objects overlap, the last one is used. Annotations are drawn after
        their parents. An area covers all pixels that have their center in it.
        """
        r = self._resolve_region(region, downsample=downsample, z=z, t=t)
        if objects is None:
            objects = self.hierarchy.annotations

        labeled_objects: Iterable[tuple[int, _PathROIObject]]
        if labels is None:
            labeled_objects = list(enumerate(objects, start=1))
            max_label = len(labeled_objects)
        else:
            if not all(isinstance(value, (int, np.integer)) and value >= 0 for value in labels.values()):
                raise ValueError(f"labels must be integers greater than or equal to 0, got: {labels!r}")
            labeled_objects = (
                (int(labels[name]), obj) for obj in objects
                if (name := obj.path_class.id if obj.path_class else None) in labels
            )
            max_label = max(labels.values(), default=0)
        if max_label > MAX_LABEL:
            raise ValueError(f"labels greater than {MAX_LABEL} are not supported")

        try:
            return draw_label_image(r, labeled_objects)
        except OutOfMemoryError as err:
            raise MemoryError(_out_of_memory_message(f"draw {r}")) from err

    def add_label_image(
        self,
        label_image: "np.ndarray[Any, Any]",
        region: RegionLike = None,
        *,
        downsample: float | None = None,
        path_classes: QuPathPathClass | Mapping[int, QuPathPathClass] | None = None,
        as_detections: bool = False,
        z: int | None = None,
        t: int | None = None,
    ) -> dict[int, _PathROIObject]:
        """create annotations from a label image, also known as segmentation mask

        Parameters
        ----------
        label_image:
            an integer or boolean array with shape `(height, width)`. One annotation
            is created for each value, except for 0, which is the background.
        region, z, t:
            the region of the image that is covered by the array, see `read_region`.
            Default is the full image.
        downsample:
            the downsample of the array. By default it's calculated from the size of the
            region. Provide the same value as for `read_region` for the best precision.
        path_classes:
            the class for all annotations, or a dictionary with a class for each value
        as_detections:
            create detections instead of annotations. QuPath handles many
            detections, for example cells, a lot better than many annotations.

        Returns
        -------
        objects:
            a dictionary with the new objects for each value in the array

        Notes
        -----
        The outlines exactly follow the pixels of the array. An annotation has multiple
        parts if the pixels with the same value aren't connected.
        """
        if self._readonly:
            raise OSError("project in readonly mode")
        label_image = np.asarray(label_image)
        if label_image.ndim != 2 or label_image.size == 0:
            raise ValueError(f"requires an array with shape (height, width), got: {label_image.shape}")
        if label_image.dtype.kind not in "biu":
            raise TypeError(f"requires an integer or boolean array, got: {label_image.dtype}")
        if label_image.dtype.kind == "b":
            label_image = label_image.astype(np.uint8)
        if label_image.min() < 0:
            raise ValueError("negative labels are not supported")

        r = self._resolve_region(region, downsample=downsample or 1.0, z=z, t=t)
        geometries = label_image_to_geometries(
            label_image,
            offset=(r.x, r.y),
            scale=resolve_downsample(r, label_image.shape, downsample),
        )

        cls: type[_PathROIObject] = QuPathPathAnnotationObject
        proxy: PathObjectProxy = self.hierarchy.annotations
        if as_detections:
            cls, proxy = QuPathPathDetectionObject, self.hierarchy.detections

        objects = []
        for label, geometry in geometries.items():
            path_class = path_classes.get(label) if isinstance(path_classes, Mapping) else path_classes
            objects.append(cls.from_shapely(geometry, path_class, image_plane=(r.z, r.t)))
        # noinspection PyProtectedMember
        return dict(zip(geometries, self.hierarchy._add_many_connected(objects, proxy)))

    def run_script(self, script: str | Path, args: Iterable[str] = ()) -> Any:
        """run a groovy script for this image

        Scripts work the same as with "Run for project" in QuPath's script editor, but
        functions that require the user interface are not available.

        Parameters
        ----------
        script:
            the source code of the script, or a `pathlib.Path` of a script file
        args:
            available in the script as `args`

        Returns
        -------
        result:
            The value returned by the script. Numbers, booleans and strings
            are Python objects, everything else is a Java object.

        Raises
        ------
        RuntimeError
            if the script fails

        Notes
        -----
        Changes to the image data and hierarchy are saved like all other changes: when
        the project is closed, or when calling `save`. The image is always saved after
        running a script, because paquo can't know if the script changed something.
        Get annotations and detections from the hierarchy again after running a script,
        because they might be outdated.
        """
        if self._readonly:
            raise OSError("project in readonly mode")
        if isinstance(script, Path):
            name = script.name
            source = script.read_text(encoding="utf-8")
        elif isinstance(script, str):
            name = "script.groovy"
            source = script
        else:
            raise TypeError(f"script must be of type `str` or `Path` got `{type(script)}`")

        project: Any = self._project_ref()  # never None, because then _readonly is True
        hierarchy = self.hierarchy
        try:
            return run_groovy_script(
                source, name=name, args=args, project=project.java_object, image_data=self._image_data
            )
        finally:
            # noinspection PyProtectedMember
            hierarchy._invalidate_proxy_caches()

    @property
    def metadata(self) -> _ProjectImageEntryMetadata:
        """the metadata stored on the image as dict-like proxy"""
        return self._metadata

    @metadata.setter
    def metadata(self, value: dict) -> None:
        if self._readonly:
            raise AttributeError("project in readonly mode")
        self._metadata.clear()
        self._metadata.update(value)

    @property
    def properties(self):
        """the properties stored in the image data as a dict-like proxy"""
        return self._properties

    @properties.setter
    def properties(self, value):
        if self._readonly:
            raise AttributeError("project in readonly mode")
        self._properties.clear()
        self._properties.update(value)

    @cached_property
    def hierarchy(self) -> QuPathPathObjectHierarchy:
        """the image entry hierarchy. it contains all annotations"""
        if self._readonly:
            h = self.java_object.readHierarchy()
        else:
            try:
                h = self._image_data.getHierarchy()
            except (OSError, RuntimeError):
                _log.warning("could not open image data. loading annotation hierarchy from project.")
                h = self.java_object.readHierarchy()

        return QuPathPathObjectHierarchy(h, readonly=self._readonly, image_name=self.image_name)

    def __repr__(self):
        return f"ImageEntry(image_name='{self.image_name}')"

    def _repr_html_(self, compact=False, index=0):
        from base64 import b64encode

        from paquo._repr import br
        from paquo._repr import div
        from paquo._repr import h4
        from paquo._repr import img
        from paquo._repr import p
        from paquo._repr import span

        img_css = {
            "max-width": "100px",
            "max-height": "100px",
            "border": "1px solid",
            "margin": "auto",
        }
        header_css = {
            "position": "absolute",
            "top": "-1.6em",
            "width": "100px",
            "overflow": "hidden",
            "text-overflow": "ellipsis",
            "font-size": "0.75em",
        }
        container_css = {
            "display": "flex",
            "align-items": "center",
            "justify-content": "center",
            "position": "relative",
            "width": "100px",
            "height": "100px",
            "background": "#ddd",
            "margin": "2px",
        }

        try:
            with (self.entry_path / "thumbnail.jpg").open(mode="rb") as f:
                data = b64encode(f.read()).decode('utf-8')
        except FileNotFoundError:  # pragma: no cover
            image = span(style={"font-size": "3em"}, text="?")
        else:
            image = img(title=self.image_name,
                        src=f"data:image/jpeg;base64,{data}",
                        style=img_css)
        if compact:
            container_css["margin-top"] = "1em"
            return div(
                span(text=f"[{index}]\xa0{self.image_name}", style=header_css),
                image,
                style=container_css
            )

        try:
            uri = self.uri[5:]
        except RuntimeError as err:  # pragma: no cover
            uri = f"N/A ({err})"
        return div(
            h4(text=f"Image: {self.image_name}", style={"margin-top": "0"}),
            p(
                span(text="path: ", style={"font-weight": "bold"}),
                span(text=uri),
                br(),
                span(text="type: ", style={"font-weight": "bold"}),
                span(text=str(self.image_type.value)),
                style={"margin": "0.5em"},
            ),
            div(
                image,
                style=container_css,
            )
        )

    @property
    def uri(self):
        """the image entry uri"""
        if compatibility.supports_get_uris:
            uris = self.java_object.getURIs()
        else:
            uris = self.java_object.getServerURIs()
        if len(uris) == 0:
            raise RuntimeError("no server")  # pragma: no cover
        elif len(uris) > 1:
            raise NotImplementedError("unsupported in paquo as of now")
        return str(uris[0].toString())

    def is_readable(self) -> bool:
        """check if the image file is readable"""
        concrete_path = Path(ImageProvider.path_from_uri(self.uri))
        return concrete_path.is_file()

    def is_changed(self) -> bool:
        """check if image_data is changed

        Raises
        ------
        IOError
            if image_data can't be read

        """
        return bool(self._image_data.isChanged())

    def save(self):
        """save image entry"""
        with redirect(stdout=True, stderr=True):
            if self._readonly:
                raise OSError("project in readonly mode")
            if not self._is_loaded:
                # checking for changes would load the image data
                _log.debug(f"Saving skipped for '{self.image_name}': not loaded")
            elif self.is_readable():
                if self.is_changed():
                    self.java_object.saveImageData(self._image_data)
                    _log.info(f"Changes saved for '{self.image_name}'")
                else:
                    _log.info(f"Saving skipped for '{self.image_name}': no changes")
            else:
                _log.warning(f"Saving skipped for '{self.image_name}': uri '{self.uri}' not reachable")

    @property
    def _is_loaded(self) -> bool:
        """internal: True if anything was loaded that could contain changes"""
        return "_image_data" in self.__dict__ or "hierarchy" in self.__dict__

    def unload(self, *, discard_changes: bool = False) -> None:
        """free the memory used by the image data and close the image file

        The image data gets loaded when it's needed (for example when accessing the
        hierarchy) and is kept until the project is garbage collected. Use this to
        limit memory usage when iterating over many images. Everything is loaded again
        on the next access.

        Notes
        -----
        A hierarchy retrieved before calling `unload`, and all objects in it, become
        readonly, and so do the properties. Get them from the image entry again to
        make further changes.

        Parameters
        ----------
        discard_changes:
            by default a RuntimeError is raised if there are unsaved changes.
            Set to True to discard them.
        """
        image_data = self.__dict__.get("_image_data", None)
        if image_data is not None:
            if not (discard_changes or self._readonly) and image_data.isChanged():
                raise RuntimeError(
                    f"'{self.image_name}' has unsaved changes: call save() first or use discard_changes=True"
                )
            _close_image_data(image_data)

        # prevent changes that could never be saved
        hierarchy = self.__dict__.get("hierarchy", None)
        if hierarchy is not None:
            hierarchy._readonly = True
        properties = self.__dict__.get("_properties", None)
        if properties is not None:
            properties._unloaded = True

        for key in ("_image_data", "_image_server", "_properties", "hierarchy"):
            self.__dict__.pop(key, None)
