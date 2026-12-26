Configuration
=============

.. note::
    `Paquo` uses `dynaconf <https://www.dynaconf.com/>`_ for configuration management.

`Paquo`\ s internal settings are configurable via a `.paquo.toml` file or via environment variables.
If anything remains unclear after reading this section, please open an issue in the github repository!

The .paquo.toml file
--------------------

To configure you `paquo` installation you can  place a `.paquo.toml` file in a spot where `paquo` can find it.
To list all possible locations *(note: it's very many)* run:

.. code-block:: console

    user@computer:~$ python -m paquo config --search-tree

This will output all search locations. These partially depend on where you run `paquo` from, which allows you
to override certain settings for a project you're working on by having a custom `.paquo.toml` file in a
project related location.

To get a default template for the `.paquo.toml` run:

.. code-block:: console

    user@computer:~$ python -m paquo config --list --default

This outputs the contents of the default paquo config toml:

.. literalinclude:: ../../paquo/.paquo.defaults.toml
    :language: toml
    :linenos:

.. tip::
    If you want to store this in the directory `./config` run

    .. code-block:: console

        user@computer:~$ python -m paquo config -l -o `./config`

    This will write a `.paquo.toml` file in the specified directory |:tada:|
    (The directory must already exist)




Environment variables
---------------------

All `paquo` settings can also be overridden by environment variables. Just prefix the particular
setting with :code:`PAQUO_` (single underscore!) and set the environment variable to what you
want it to be.

    PAQUO_QUPATH_DIR = :code:`""`
        if set will skip search and try to use qupath from this folder

    PAQUO_QUPATH_SEARCH_DIRS
        defaults to all default installation locations for QuPath this can be set to the folders that will be
        searched for QuPath installations.

    PAQUO_QUPATH_SEARCH_DIR_REGEX = :code:`"(?i)qupath.*"`
        used to regex match qupath_dirs during search

    PAQUO_QUPATH_SEARCH_CONDA = :code:`true`
        should the conda installed QuPath be considered?

    PAQUO_QUPATH_PREFER_CONDA = :code:`true`
        should the conda installed QuPath be preferred over another locally installed QuPath

    PAQUO_QUPATH_EXTENSIONS = :code:`[]`
        a list of jar files or directories with QuPath extensions. See :ref:`QuPath extensions`

    PAQUO_JAVA_OPTS = :code:`["-XX:MaxRAMPercentage=50", "-XX:ErgoHeapSizeLimit=16g"]`
        a list of JVM options passed to the java virtual machine. See :ref:`Memory usage` for how to change
        the memory limit.

    PAQUO_JVM_PATH_OVERRIDE = :code:`""`
        path to a JVM library (`libjvm.so`, `libjli.dylib` or `jvm.dll`) that is used instead of the one
        shipped with QuPath

    PAQUO_MOCK_BACKEND = :code:`false`
        an internal setting which allows building the docs without having qupath installed

    PAQUO_CLI_FORCE_LOG_LEVEL_ERROR = :code:`true`
        only show paquo errors on cli

    PAQUO_WARN_MICROSOFT_STORE_PYTHON = :code:`true`
        windows only, warn if paquo is run via a microsoft store python


Which QuPath is used?
---------------------

If you have multiple versions of QuPath, the command below shows which one is used:

.. code-block:: console

    user@computer:~$ python -m paquo --qupath-version --qupath-dir
    0.7.1
    /opt/QuPath-0.7.1

The same information is available in Python via :code:`paquo.java.qupath_version` and
:code:`paquo.jpype_backend.get_qupath_dir()`. To use another version, set :code:`qupath_dir` to its directory.


QuPath extensions
-----------------

Extensions are not loaded by default. Set :code:`qupath_extensions` to the extension directory of your QuPath user
directory to use the same extensions as in QuPath, or list the jar files that you need:

.. code-block:: toml

    # .paquo.toml
    qupath_extensions = ["~/QuPath/v0.7/extensions"]

The classes of the extensions are then available in scripts, and in Python:

.. code-block:: python

    image.run_script("""
        import qupath.ext.stardist.StarDist2D
        ...
    """)

    from paquo.java import JClass
    StarDist2D = JClass("qupath.ext.stardist.StarDist2D")

Menus and other parts of the user interface are not available. Extensions have to be compatible with your QuPath
version, and changes to this setting require a restart of Python.


Memory usage
------------

Importing `paquo` starts Java inside your Python process. By default Java can use up to half of the available
memory, but at most 16GB. Most of it is only reserved, so tools like `top` show a high virtual memory usage
(`VIRT`), while the memory that's really used (`RES`) is much lower.

If Java runs out of memory (:code:`java.lang.OutOfMemoryError`) raise the limit. If you're on a cluster that limits
the virtual memory of your jobs, or if you need the memory for other things, lower it:

.. code-block:: toml

    # .paquo.toml
    java_opts = ["-Xmx4g"]

or for a single run:

.. code-block:: console

    user@computer:~$ PAQUO_JAVA_OPTS="-Xmx4g" python my_script.py

Java needs roughly 3GB of virtual memory in addition to this limit.


Verifying the config
--------------------

The easiest way to verify if your current configuration is correct is to run the command below,
which will output something like the following to the console, and represents your current config:

.. code-block:: console

    user@computer:~$ python -m paquo config --list
    # current paquo configuration
    # ===========================
    # format: TOML
    qupath_dir = ""
    qupath_search_dirs = [ "/usr/local",]
    qupath_search_dir_regex = "(?i)qupath.*"
    qupath_search_conda = true
    qupath_prefer_conda = true
    java_opts = [ "-XX:MaxRAMPercentage=50", "-XX:ErgoHeapSizeLimit=16g",]
    mock_backend = false

.. note::
    Or if you want to go directly via `dynaconf` you can run

    .. code-block:: console

        user@computer:~$ dynaconf -i paquo.settings list


Logging
-------

Paquo uses Python's :code:`logging` for console debug output. There's two logger namespaces for paquo:
"paquo" and "qupath". "paquo" logs :code:`paquo` internal things and the java loggers are reroutet through
the "qupath" logger.
