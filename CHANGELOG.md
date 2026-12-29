# paquo changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).


## [Unreleased]

## [0.10.0] - 2026-12-29
### Added
- added `qupath_extensions` setting to load QuPath extensions
- added `paquo --qupath-dir` and `paquo.jpype_backend.get_qupath_dir` to get the directory of the QuPath in use
- added `QuPathProjectImageEntry.run_script` to run Groovy scripts, for example for cell detection
- added `QuPathProject.scripts` to read, add and remove the scripts of a project
- added `QuPathProjectImageEntry.to_label_image` and `add_label_image` to export annotations as masks, and to create annotations or detections from masks
- added `image_plane` option to `from_shapely` to create objects on other z-slices and timepoints
- added `QuPathProjectImageEntry.read_region` to read image pixels as numpy arrays, and `channel_names`
- added `parent` option to `add_annotation`, `add_detection`, `add_tile` and `add_cell` to add objects as children of other objects
- added `QuPathPathObjectHierarchy.resolve_hierarchy` to set the parents of all objects based on their location
- added a `children` property to all path objects
- added `QuPathProjectImageEntry.unload` to free the memory used by an image
- added `create_thumbnail` option to `QuPathProject.add_image`
- added support for Python 3.15

### Changed
- `numpy` is now a direct dependency. It was already installed with `shapely`
- drop Python=3.10 support
- raised the lower bounds of the dependencies: `dynaconf>=3.2.10`, `JPype1>=1.5.2`, `numpy>=2.1`, `packaging>=24.2`, `shapely>=2.1` and `ome-types>=0.6`
- development uses `uv` instead of `conda devenv`. The `dev` and `docs` extras are now dependency groups
- package metadata moved from `setup.cfg` to `pyproject.toml`, and the license is declared as `GPL-3.0-only`
- the docs explain how to save changes, how to use paquo in notebooks, and the difference between `metadata` and `properties`
- opening a missing or broken project explains what's wrong and how to fix it. Broken project files raise an `OSError`
- `QuPathProject.add_image` only warns if the thumbnail can't be created, and explains why an image can't be opened
- the default Java heap limit is still 50% of the available memory, but now at most 16GB. See the configuration docs on how to change it

### Fixes
- `update_roi` keeps the z-slice and timepoint of the object
- the docs can be built with recent versions of `setuptools`
- `parent` returns the correct type for detections, and changes made to a parent are saved
- `hierarchy.cells` and `hierarchy.tiles` are up to date after adding cells or tiles
- objects accessed via `hierarchy.cells`, `hierarchy.tiles` or a slice can be modified, instead of raising an error after changing them
- `QuPathProject.save` no longer loads every image, and `QuPathProject.add_image` no longer keeps images open
- setting the class, name, locked state or measurements of an object no longer moves it to the root of the hierarchy
- errors when starting the JVM are now reported, instead of failing later with `JVMNotRunning`
- `update_image_paths(try_relative=True)` works on Windows with QuPath 0.7, and if images are on a different drive
- changes to an annotation's description, and to objects returned by `add_annotation` and friends, are now always saved
- accessing an image raises `FileNotFoundError` instead of a `TypeError` if both the image file and its `server.json` are missing
- `jvm_path_override` can be set with the `PAQUO__JVM_PATH_OVERRIDE` environment variable

## [0.9.1] - 2026-12-23
### Added
- added support for QuPath 0.7.0 and 0.7.1
- added support for Python 3.13 and 3.14

### Changed
- drop Python=3.8 and Python=3.9 support
- development continues at https://github.com/ap--/paquo
- updated package metadata: homepage and project urls point to https://github.com/ap--/paquo, updated author email
- releases are published to PyPI via trusted publishing when a GitHub release is published

## [0.9.0] - 2025-08-29
### Added
- added support for QuPath 0.6.0
- added tests for all supported QuPath minor versions

### Fixes
- fixed pathtileobject loading for QuPath 0.3.x

## [0.8.2] - 2024-12-19
### Fixes
- exclude jpype==1.5.1 (see: https://github.com/Bayer-Group/paquo/issues/122)

## [0.8.1] - 2024-07-21
### Fixes
- `paquo get_qupath` now downloads the correct QuPath on Mac arm64

## [0.8.0] - 2024-06-02
### Added
- added support for PathCellObjects
- added `.cells` and `.tiles` attributes to hierarchy

### Fixed
- fixed QuPath=0.5.1 download via get_qupath

## [0.7.2] - 2024-02-22
### Fixed
- fixed QuPath=0.5.0 download via get_qupath

### Changed
- ci: test against QuPath=0.5.0

## [0.7.1] - 2023-08-05
### Fixed
- prevent warning in ome conversion with pydantic>=2
- speedup hierarchy loading in readonly mode
- fix import of geojson tile objects

## [0.7.0] - 2023-06-16
### Changed
- drop Python=3.7 support

### Added
- paquo: support for newer ome-types

### Fixed
- paquo: fixed deprecation warnings on py311

## [0.6.1] - 2023-03-01
### Fixed
- paquo: fix saving manually updated measurements
- paquo: prevent deprecation warnings with QuPath>=0.4.0
- paquo: prevent deprecation warnings with shapely>=2

## [0.6.0] - 2022-11-21
### Fixed
- paquo: support windows network share URIs
- paquo: add all available scenes of image in `add_image`

### Added
- paquo: support snapshot versions of QuPath for testing newer upstream compatibility
- paquo: allow user to provide path to JVM to support Apple M1 hardware
- paquo: add `remove_image` method to QuPathProject

### Changed
- paquo: simplify ImageProvider and deprecate SimpleImageProvider
- ci: install paquo via pip to speedup workflows
- ci: test against python 3.11

## [0.5.1] - 2022-07-15
### Fixed
- paquo: env var configuration now works via `PAQUO_` and `PAQUO__` prefix

## [0.5.0] - 2022-04-05
### Fixed
- cli: startup time improved
- docs: fix configuration section (double underscore for prefix `PAQUO__`)
- paquo.java: prevent emitting a QuPath logging message on import
- paquo: reduce cli startup time by lazy importing settings
- cli: fixed help display if terminal doesn't support unicode

### Added
- cli: add get_qupath command for downloading specific QuPaths

### Changed
- paquo: drop Python=3.6 support

## [0.4.2] - 2022-01-10
### Added
- paquo: support QuPath v0.2.0 (a83d8a2)

### Fixed
- paquo._config: fixed searchtree to allow local override
- tests: fixed jpype test when run in conda env with external QuPath

### Changed
- paquo: multiple typing improvements and minor fixes

## [0.4.1] - 2022-01-05
### Added
- paquo: emit warning on windows when MicrosoftStore Python is detected

### Fixed
- paquo: fixed EXCEPTION_ACCESS_VIOLATION on Windows with QuPath versions 0.3.x
- paquo: removed distutils.version usage to silence warnings on py39+ (pep632)

## [0.4.0] - 2021-08-25
### Added
- paquo: support qupath version 0.3.0-rc1
- paquo.hierarchy: no_autoflush context manager for speeding up adding many path objects
- paquo.projects: support try_relative in update_image_paths
- cli: allow providing both --annotations and --annotations-cmd
- paquo.hierarchy: support conversion to ome xml
- cli: added `--qupath-version` option to print the QuPath version
- docs: quickstart example for loading detection measurements as pd.DataFrame (@nickdelgrosso)

### Changed
- paquo._base: remove QuPathBase base class

### Fixed
- paquo.hierarchy: improved update_class_path speed
- paquo.hierarchy: support slicing for annotation and detection proxies
- paquo.hierarchy: fixed proxy issue after load_geosjon
- paquo.projects: speedup add_image for large projects

## [0.3.1] - 2021-04-02
### Fixed
- paquo: changing annotations in a hierarchy now propagates to is_changed

## [0.3.0] - 2021-03-29
### Added
- cli: added open subcommand for launching QuPath with a project
- cli: added qpzip subcommand that allows opening zipped QuPath projects
- cli: added quickview subcommand for opening qupath with a specific image
- cli: quickview subcommand support loading annotations
- extras: added an example for an osx app shim allowing paquo to be used as an OSX app

### Changed
- switched conda env to conda-devenv
- changed repr style of paquo classes
- conda env doesn't use defaults anymore

### Fixed
- paquo._logging: paquo doesn't call basicConfig anymore
- paquo: fixed java logging redirection in images and projects
- paquo: hierarchy now skips broken annotations
- paquo: hierarchy annotation loading speedup
- mypy: fixes

## [0.2.0] - 2020-08-21
### Added
- more verbose logging when saving project data

### Changed
- `QuPathProject` uses the readonly mode `r` by default, instead of `x`
- projects opened in readonly mode can't be modified anymore
- updated the docs

### Fixed
- parse windows network share URIs correctly

## [0.1.1] - 2020-08-12
### Added
- added verbose repr's for improved ipython notebook display

### Fixed
- excluded broken dynaconf==3.1.0
- `QuPathProject.add_image` is now calling `QuPathProject.save`

## [0.1.0] - 2020-08-12
### Added
- initial release of paquo


[Unreleased]: https://github.com/ap--/paquo/compare/v0.10.0...HEAD
[0.10.0]: https://github.com/ap--/paquo/compare/v0.9.1...v0.10.0
[0.9.1]: https://github.com/ap--/paquo/compare/v0.9.0...v0.9.1
[0.9.0]: https://github.com/ap--/paquo/compare/v0.8.2...v0.9.0
[0.8.2]: https://github.com/ap--/paquo/compare/v0.8.1...v0.8.2
[0.8.1]: https://github.com/ap--/paquo/compare/v0.8.0...v0.8.1
[0.8.0]: https://github.com/ap--/paquo/compare/v0.7.2...v0.8.0
[0.7.2]: https://github.com/ap--/paquo/compare/v0.7.1...v0.7.2
[0.7.1]: https://github.com/ap--/paquo/compare/v0.7.0...v0.7.1
[0.7.0]: https://github.com/ap--/paquo/compare/v0.6.1...v0.7.0
[0.6.1]: https://github.com/ap--/paquo/compare/v0.6.0...v0.6.1
[0.6.0]: https://github.com/ap--/paquo/compare/v0.5.1...v0.6.0
[0.5.1]: https://github.com/ap--/paquo/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/ap--/paquo/compare/v0.4.2...v0.5.0
[0.4.2]: https://github.com/ap--/paquo/compare/v0.4.1...v0.4.2
[0.4.1]: https://github.com/ap--/paquo/compare/v0.4.0...v0.4.1
[0.4.0]: https://github.com/ap--/paquo/compare/v0.3.1...v0.4.0
[0.3.1]: https://github.com/ap--/paquo/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/ap--/paquo/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/ap--/paquo/compare/v0.1.1...v0.2.0
[0.1.1]: https://github.com/ap--/paquo/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/ap--/paquo/tree/v0.1.0
