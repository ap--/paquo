Quickstart
==========

Before you start diving deep into `paquo` we strongly recommend to read the excellent
`QuPath Documentation <https://qupath.readthedocs.io/en/latest/>`_. Since `paquo` is
just providing a pythonic interface to QuPath functionality very many concepts map
directly between the python and java world.

.. danger::
    `Paquo` is undergoing heavy development. Expect things to change before we reach version `1.0.0`


Working with projects
---------------------

QuPath projects are accessed in `paquo` via :class:`paquo.projects.QuPathProject`.
It's best to use them in a `with` statement, because then your changes are saved automatically:

.. code-block:: python

    from paquo.projects import QuPathProject

    with QuPathProject('./my_qupath_project/project.qpproj', mode='r+') as qp:
        ...  # science

By default `paquo` opens projects in readonly mode. See :ref:`Saving changes` for the other modes.
Images on a project are provided via a sequence-like proxy interface (basically a tuple) and they
can be added via the projects :meth:`paquo.projects.QuPathProject.add_image` method.

.. code-block:: python

    >>> from paquo.projects import QuPathProject
    >>> from paquo.images import QuPathImageType
    >>> qp = QuPathProject('./my_qupath_project', mode='a')  # open project for appending
    >>> qp.images  # <- access images via this
    ImageEntries(['image_0.svs', 'image_1.svs', 'image_2.svs'])
    >>> qp.add_image('/path/to/my/image.svs', image_type=QuPathImageType.OTHER)

When you open an existing project, it might be possible that some of the images in the project
have been moved around. (Maybe you send the project to a friend, and they have the same images on
a network share but the path is of course different.) To check this, projects provide a method
:meth:`paquo.projects.QuPathProject.is_readable`. It returns image ids (URIs in the current default)
and a boolean indicating if the file can be reached:

.. code-block:: python

    >>> from paquo.projects import QuPathProject
    >>> qp = QuPathProject('./my_qupath_project', mode='r')
    >>> qp.images  # <- access images via this
    ImageEntries(['image_0.svs', 'image_1.svs', 'image_2.svs'])
    >>> qp.is_readable()
    {'file:/share/image_0.svs': True,
     'file:/somewhere_else/image_1.svs': False,
     'file:/share/image_2.svs': True}

With default settings you can reassign missing images via :meth:`paquo.projects.QuPathProject.update_image_paths`
which takes a uri to uri mapping as an input:

.. code-block:: python

    with QuPathProject('./my_qupath_project', mode='r+') as qp:
        qp.update_image_paths(uri2uri={"file:/somewhere_else/image_1.svs": "file:/share/image_1.svs"})
        assert all(qp.is_readable().values())

.. danger::
    There's a few things to know about this. The way images are passed in `paquo` uses an abstraction layer
    named :class:`paquo.images.ImageProvider`. It's default implementation doesn't do anything smart and
    uses image URIs to identify images. (It also only supports 'file:/' uris for now.) The idea behind this
    is that we can provide a caching layer for gathering images from many different sources. Follow
    `Paquo Issue #13 <https://github.com/bayer-science-for-a-better-life/paquo/issues/13>`_ for updates.
    We will add additional documentation once the implementation details are sorted out.

Saving changes
^^^^^^^^^^^^^^

Changes are only stored in memory until you save them. If annotations are missing when you open the project in QuPath,
they were most likely not saved. There are two ways to save:

.. code-block:: python

    # 1. at the end of the with block, also if there's an error in it
    with QuPathProject('./my_qupath_project', mode='r+') as qp:
        qp.images[0].hierarchy.add_annotation(roi)

    # 2. by calling save
    qp = QuPathProject('./my_qupath_project', mode='r+')
    qp.images[0].hierarchy.add_annotation(roi)
    qp.save()

You can only save if the project is opened in one of these modes:

========  =========================================================================
mode      use it to
========  =========================================================================
``"r+"``  modify an existing project
``"a"``   modify an existing project, or create it if it doesn't exist
``"x"``   create a new project, and fail if it already exists
``"w"``   create a new project. An existing one is deleted after making a backup
========  =========================================================================

.. note::
    Don't modify a project with `paquo` while it's opened in QuPath, because one will overwrite the changes of the
    other. QuPath only shows your changes after opening the project again.

Using paquo in notebooks
^^^^^^^^^^^^^^^^^^^^^^^^

A `with` block has to be in a single cell, which is not practical in a notebook. Open the project in one cell, and
call `save` when you want to keep your changes. You can continue working with the project afterwards:

.. code-block:: python

    # first cell
    qp = QuPathProject('./my_qupath_project', mode='r+')
    image = qp.images[0]
    image  # shows the thumbnail

    # more cells
    annotation = image.hierarchy.add_annotation(roi)
    annotation  # shows the shape

    # last cell
    qp.save()

.. warning::
    Assign the project to a variable. Images don't keep their project open, so they become readonly
    if you use :code:`image = QuPathProject('./my_qupath_project', mode='r+').images[0]`.

There's no need to close a project. To free the memory of an image you're done with, save it and use
:meth:`paquo.images.QuPathProjectImageEntry.unload`.

Classes
^^^^^^^

Projects also serve as a container for classes. They are exposed via another sequence-like proxy:

.. code-block:: python

    >>> from paquo.projects import QuPathProject
    >>> qp = QuPathProject('./my_qupath_project', mode='r')
    >>> qp.path_classes  # <- access classes via this attribute
    (QuPathPathClass('myclass_0'), QuPathPathClass('myclass_1'), QuPathPathClass('myclass_2'))

Refer to the class example :ref:`class example` for more details.


Working with annotations
------------------------

`paquo` uses `shapely <https://shapely.readthedocs.io>`_ to provide a pythonic
interface to Qupath's annotations. It's recommended to make yourself familiar
with shapely. Annotations are accessed on a hierarchy of a `QuPathProjectEntry`.
You access them through a set-like readonly proxy object. If you want to add additional
annotations use the :meth:`paquo.hierarchy.QuPathPathObjectHierarchy.add_annotation` method.


.. code-block:: python

    >>> qp = QuPathProject('./my_new_project/project.qpproj', mode='r')  # open an existing project
    >>> image = qp.images[0]  # get the first image
    >>> image.hierarchy.annotations  # annotations are stored in a set like proxy object
    QuPathPathAnnotationObjectSet(n=3)
    >>> for annotation in image.hierarchy.annotations:
    ...     print(annotation.name, annotation.path_class, annotation.roi)
    ...
    None QuPathPathClass('myclass_1') POLYGON ((50 50, 50 150, 150 150, 150 50, 50 50))
    MyAnnotation QuPathPathClass('myclass_2') POLYGON ((50 650, 50 750, 150 750, 150 650, 50 650))
    Another None POLYGON ((650 650, 650 750, 750 750, 750 650, 650 650))



Examples
--------

You can find the code for many use case examples
To get started setup a python environment with `paquo`. Git clone the repository and cd to the
examples directory.

.. code-block:: console

    user@computer:~$ git clone git@github.com:ap--/paquo.git
    user@computer:~$ cd paquo/examples
    user@computer:examples$ python prepare_resources.py

This will create a folder `images` and a folder `projects` with example data.
These are required for all of the examples to run. Refer to the examples to
quickly learn how to solve a certain problem with paquo. In case your specific
problem does not have an example yet, feel free to open a new issue in `paquo`'s
`issue tracker <https://github.com/ap--/paquo/issues>`_.

.. tip::
    If you already have a solution for a problem and think it might
    have value for others *(NOTE: it always does!)* feel free to fork the `paquo`
    repository and create a Pull Request adding the new example.


Reading annotations
^^^^^^^^^^^^^^^^^^^

To read annotations from an existing project follow the code as shown here:

.. literalinclude:: ../../examples/example_01_read_annotations.py
    :language: python
    :linenos:

Add annotations to a project
^^^^^^^^^^^^^^^^^^^^^^^^^^^^

To add annotations to a project you simply need to define them as `shapely` Geometries and
then add them to your QuPath project as demonstrated here:

.. literalinclude:: ../../examples/example_02_add_annotations.py
    :language: python
    :linenos:

Add annotations as children of other annotations
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Objects in QuPath are organized in a
`hierarchy <https://qupath.readthedocs.io/en/stable/docs/concepts/object_hierarchy.html>`_. New objects are
added at the top level. Provide a `parent` to add them as a child of another object, or use
:meth:`paquo.hierarchy.QuPathPathObjectHierarchy.resolve_hierarchy` to let QuPath find the parents of all objects:

.. literalinclude:: ../../examples/example_06_annotations_with_children.py
    :language: python
    :linenos:

.. note::
    `resolve_hierarchy` only looks at the location of the objects. If you added an object below a parent that
    doesn't contain it, `resolve_hierarchy` will move it.

.. _class example:

Predefine classes in a project
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Sometimes you might want to create projects with many predefined classes so that different users
wont mistype the class names, or that you can enforce a unique coloring scheme accross your projects.
Adding classes is as simple as:

.. literalinclude:: ../../examples/example_03_project_with_classes.py
    :language: python
    :linenos:

Add image metadata
^^^^^^^^^^^^^^^^^^

Especially in bigger projects it can be useful if you know, you annotated a certain image, or what's
the current state of the annotations. For those things it's best to use metadata like this:

.. literalinclude:: ../../examples/example_04_project_with_image_metadata.py
    :language: python
    :linenos:

Images also have `properties`, which are easily confused with `metadata`:

===============  =====================================================  ==================================================
..               ``image.metadata``                                     ``image.properties``
===============  =====================================================  ==================================================
visible          in QuPath, see "Edit project metadata"                 only in scripts
values           text                                                   text, numbers and booleans
stored           in the project file                                    in the data file of the image
saved by         ``qp.save()``                                          ``qp.save()`` or ``image.save()``
Groovy           ``getProjectEntry().getMetadataValue("key")``          ``getCurrentImageData().getProperty("key")``
===============  =====================================================  ==================================================

Use `metadata`, unless you want to pass values to a script that expects them as a property. QuPath also stores its
own values in the properties, so don't replace or clear them. Like the metadata, the name and description of an image are
stored in the project file, so they're only saved by `qp.save()`.

Drawing tiled overlays
^^^^^^^^^^^^^^^^^^^^^^

If you want to display additional information on top of your image, that can be easily hidden by a user,
You can use `TileDetectionObjects` to build a grid containing measurement values:

.. literalinclude:: ../../examples/example_05_draw_tiles_on_image.py
    :language: python
    :linenos:

This will allow you to display extra data like this:

.. image:: _static/screenshot_example_05.png
    :width: 400
    :alt: Tile Overlay Example 05


Working with many images
^^^^^^^^^^^^^^^^^^^^^^^^

Images are loaded when you access them, and stay in memory until you're done with the project.
If you need to modify many images, save and unload each one before moving on to the next:

.. code-block:: python

    with QuPathProject('./my_big_project', mode='r+') as qp:
        for image in qp.images:
            for detection in image.hierarchy.detections:
                ...  # modify the detections
            image.save()
            image.unload()

Analyzing pixels in Python
^^^^^^^^^^^^^^^^^^^^^^^^^^

Use :meth:`paquo.images.QuPathProjectImageEntry.read_region` to read pixels as a `numpy` array with shape
`(height, width, channels)`. Pixels are read with QuPath, so this works for all image formats that QuPath can open.

.. code-block:: python

    with QuPathProject('./my_new_project', mode='r') as qp:
        image = qp.images[0]

        # an overview of the image
        overview = image.read_region(downsample=32)

        # a region defined by x, y, width, height
        region = image.read_region((1000, 2000, 512, 512))

        for annotation in image.hierarchy.annotations:
            # the bounding box of an annotation
            pixels = image.read_region(annotation)
            # with 100 pixels around it
            pixels = image.read_region(annotation.roi.buffer(100))
            # only some channels
            print(image.channel_names)
            pixels = image.read_region(annotation, channels=["DAPI", "FITC"])

Combine this with `shapely` if you're only interested in some of the annotations:

.. code-block:: python

    from shapely.geometry import box

    area = box(0, 0, 5000, 5000)
    annotations = [a for a in image.hierarchy.annotations if a.roi.intersects(area)]

Working with masks
^^^^^^^^^^^^^^^^^^

Annotations can be exported as label images, which are also known as segmentation masks. Use the same region and
`downsample` as for reading pixels, and both arrays will match:

.. code-block:: python

    with QuPathProject('./my_new_project', mode='r') as qp:
        image = qp.images[0]
        region = (1000, 2000, 512, 512)

        pixels = image.read_region(region, downsample=2)
        # every annotation has its own value: 1, 2, 3, ...
        instances = image.to_label_image(region, downsample=2)
        # or define a value for each class
        classes = image.to_label_image(region, downsample=2, labels={"Tumor": 1, "Stroma": 2})

        # only the pixels inside of an annotation
        annotation = image.hierarchy.annotations[0]
        pixels = image.read_region(annotation)
        mask = image.to_label_image(annotation, objects=[annotation]) == 1
        print(pixels[mask].mean(axis=0))

This also works in the other direction, for example to add the result of a segmentation:

.. code-block:: python

    with QuPathProject('./my_new_project', mode='r+') as qp:
        image = qp.images[0]
        for annotation in list(image.hierarchy.annotations):
            pixels = image.read_region(annotation, downsample=4)
            labels = my_segmentation(pixels)  # 0 is the background
            image.add_label_image(labels, annotation, downsample=4, as_detections=True)

        # without a region, the mask covers the full image. It can have a lower resolution
        image.add_label_image(tissue_mask, path_classes=QuPathPathClass("Tissue"))

Running Groovy scripts and detecting cells
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Everything that's scriptable in QuPath can be run from Python with
:meth:`paquo.images.QuPathProjectImageEntry.run_script`, for example the cell detection:

.. literalinclude:: ../../examples/example_07_cell_detection.py
    :language: python
    :linenos:

Scripts work the same as with "Run for project" in QuPath's script editor. Here's how to run a script file for all
images of a project, and to pass arguments to it:

.. code-block:: python

    from pathlib import Path

    with QuPathProject('./my_project', mode='r+') as qp:
        for image in qp.images:
            result = image.run_script(Path("my_script.groovy"), args=["some", "values"])
            image.save()
            image.unload()

The scripts that are stored in a project are available as a dictionary:

.. code-block:: python

    >>> qp.scripts
    Scripts(['Cell detection'])
    >>> qp.scripts["Say hello"] = "println 'hello'"
    >>> qp.images[0].run_script(qp.scripts["Say hello"])
    hello

.. note::
    Functions that require QuPath's user interface are not available, for example dialogs or `getQuPath()`.

Putting Detection Measurements into a Pandas DataFrame
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Extracting data from QuPath into Pandas is similarly straightforward:

.. code-block:: python

    import pandas as pd
    qp = QuPathProject('./my_new_project/project.qpproj', mode='r')  # open an existing project
    image = qp.images[0]  # get the first image
    detections = image.hierarchy.detections  # detections are stored in a set like proxy object
    df = pd.DataFrame(detection.measurements for detection in detections)  # put the measurements dictionary for each detection into a pandas DataFrame



More examples
^^^^^^^^^^^^^

We need your input! |:bow:|

.. tip::
    In case you need another example for the specific thing you'd like to do, please feel free to open a new
    issue on `paquo`'s `issue tracker <https://github.com/ap--/paquo/issues>`_.
    We'll try our best to help you |:+1:|
