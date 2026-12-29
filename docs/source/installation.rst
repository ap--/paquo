Installation
============

.. note::

    `paquo` should work with any QuPath version starting with `0.2.0` or higher. Follow
    `Paquo Issue #19 <https://github.com/bayer-science-for-a-better-life/paquo/issues/19>`_ to be
    notified when we're starting to work on adding QuPath version tests to our CI.


Install paquo
-------------

`paquo` requires Python 3.11 or newer and is installable via `pypi`. To get the newest stable version, run:

.. code-block:: console

    user@computer:~$ pip install paquo

You can also install it via `conda`:

.. code-block:: console

    user@computer:~$ conda install -c conda-forge paquo


Install QuPath
--------------

`paquo` requires a working QuPath installation. Please follow the instructions
`here <https://qupath.readthedocs.io/en/stable/docs/intro/installation.html>`_ on how to install QuPath on your
system. As long as you install in the default directory paquo should be able to find it without any additional
configuration. If you have installed QuPath in a different location, you need to configure paquo so that it can
find it. Check out the :ref:`Configuration` section to learn more.


.. tip::

    For your convenience we added a commandline option to the `paquo` commandline interface to
    simplify installing a specific version of QuPath. After having installed paquo, run:

    .. code-block:: console

        user@computer:~$ paquo get_qupath --install-path ./some-directory 0.3.2

    This will download the specified version and extract it to ./some-directory. It also prints
    some instructions on how to use paquo with the downloaded QuPath.


.. note::

    **Python and QuPath need to have the same architecture.** On Macs with Apple silicon both an
    `arm64` and an `x86_64` Python can be installed, and QuPath is available for both too. If paquo
    reports that it can't load the Java Virtual Machine, check the architecture of your Python:

    .. code-block:: console

        user@computer:~$ python -c "import platform; print(platform.machine())"

    and install the matching QuPath. :code:`paquo get_qupath` always downloads the one that matches
    your Python. If there is no matching QuPath for the version you need, install a matching JVM from
    `adoptium.net <https://adoptium.net>`_ and set :code:`jvm_path_override` in your
    :ref:`configuration <Configuration>`.


Install paquo's dev environment
-------------------------------

While we're rushing towards the next release, we're constantly changing and improving the way paquo operates.
If you think you have what it takes to live on the bleeding edge of paquo development, the easiest way is to
make sure you have `git` and `uv <https://docs.astral.sh/uv/getting-started/installation/>`_ installed and
then run:

.. code-block:: console

    user@computer:~$ git clone https://github.com/ap--/paquo.git
    user@computer:~$ cd paquo
    user@computer:paquo$ uv sync

This will create a virtual environment in `.venv` with `paquo` installed in development mode, and with
everything you need to run the tests. If you don't have QuPath installed, you can download it with:

.. code-block:: console

    user@computer:paquo$ uv run paquo get_qupath --install-path ../some-directory 0.7.1

Follow the printed instructions to configure paquo to use it. You should now be able to run:

.. code-block:: console

    user@computer:paquo$ uv run pytest

And you should see that all the tests pass |:heart:|

To run the type checks and to build the documentation, use:

.. code-block:: console

    user@computer:paquo$ uv run --extra ome mypy paquo
    user@computer:paquo$ uv run --group docs sphinx-build docs/source docs/_build/html
