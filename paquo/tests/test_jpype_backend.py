import json
import os
import subprocess
import sys
import zipfile
from contextlib import nullcontext
from pathlib import Path

import pytest

# noinspection PyProtectedMember
from paquo.jpype_backend import QuPathJVMInfo
from paquo.jpype_backend import _conda_qupath_dir
from paquo.jpype_backend import _find_extension_jars
from paquo.jpype_backend import find_qupath
from paquo.jpype_backend import get_qupath_dir
from paquo.jpype_backend import qupath_jvm_info_from_qupath_dir
from paquo.jpype_backend import start_jvm


def test_start_jvm_run_twice():
    assert start_jvm() == start_jvm()


def test_non_standard_qupath_installation(tmp_path):
    qupath_dir = Path(tmp_path)
    with pytest.raises(FileNotFoundError):
        qupath_jvm_info_from_qupath_dir(qupath_dir, [])


def test_conda_qupath_dir(monkeypatch, tmp_path):
    monkeypatch.delenv("CONDA_PREFIX", raising=False)
    assert _conda_qupath_dir() is None


def test_find_qupath(tmp_path):
    # prepare dirs
    opt = Path(tmp_path).absolute() / "opt"
    opt.mkdir()
    for qp in ["QuPath-123", "QuPath-234"]:
        (opt / qp).mkdir()

    with pytest.raises(FileNotFoundError):
        # qupath_dir provided by user must point to a valid qupath dir
        find_qupath(qupath_dir=str(tmp_path.absolute()))

    with pytest.raises(ValueError):
        # there is no spoon
        find_qupath(
            qupath_search_dirs=[str(opt), 'not-anything'],
            qupath_search_conda=False
        )

    with pytest.raises(ValueError):
        # search only one
        find_qupath(
            qupath_search_dirs=str(opt),
            qupath_search_conda=False
        )

    # first search others than try conda
    _d = _conda_qupath_dir()
    if _d is not None and _d.is_dir():
        cm = nullcontext()
    else:
        cm = pytest.raises(ValueError)  # pragma: no cover
    with cm:
        # search conda last
        find_qupath(qupath_dir=None, qupath_search_conda=True, qupath_prefer_conda=False)


def test_find_qupath_java_opts_as_string():
    with pytest.raises(ValueError):
        # search only one
        find_qupath(
            java_opts="-Djava.library.path='/123' -Djava.launcher.path='/'",
            qupath_search_conda=False
        )


@pytest.mark.parametrize(
    "error,jvm_exists,expected,match", [
        # the library exists but can't be loaded: wrong architecture
        (OSError(0, "JVM DLL not found: libjvm"), True, RuntimeError, "different architectures"),
        (OSError(0, "JVM DLL not found: libjvm"), False, OSError, "JVM DLL not found"),
        (OSError("JVM cannot be restarted"), True, OSError, "JVM cannot be restarted"),
    ]
)
def test_start_jvm_reports_errors(monkeypatch, tmp_path, error, jvm_exists, expected, match):
    jvm_path = tmp_path / "libjvm"
    if jvm_exists:
        jvm_path.touch()

    def start_jvm_fails(*_, **__):
        raise error

    monkeypatch.setattr("jpype.isJVMStarted", lambda: False)
    monkeypatch.setattr("jpype.addClassPath", lambda _: None)
    monkeypatch.setattr("jpype.startJVM", start_jvm_fails)

    with pytest.raises(expected, match=match):
        start_jvm(finder=lambda: QuPathJVMInfo(tmp_path, tmp_path, jvm_path, []))


def test_get_qupath_dir(qupath_version):
    # usable as qupath_dir setting
    info = qupath_jvm_info_from_qupath_dir(get_qupath_dir(), [])
    assert info.app_dir.is_dir()


def test_find_extension_jars(tmp_path):
    names = ["a.jar", "catalog/b.jar", "catalog/docs/b-javadoc.jar", "catalog/docs/b-sources.jar", "README.txt"]
    for name in names:
        path = tmp_path / "extensions" / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.touch()
    directory = tmp_path / "extensions"
    a, b = directory / "a.jar", directory / "catalog" / "b.jar"

    assert _find_extension_jars("") == _find_extension_jars([]) == _find_extension_jars(None) == []
    assert _find_extension_jars(str(a)) == [a]
    assert _find_extension_jars([str(b), str(a)]) == [b, a]
    assert _find_extension_jars([str(directory)]) == [a, b]

    with pytest.raises(FileNotFoundError, match="missing.jar.*qupath_extensions"):
        _find_extension_jars([str(tmp_path / "missing.jar")])
    (tmp_path / "empty").mkdir()
    with pytest.warns(UserWarning, match="no QuPath extensions found"):
        assert _find_extension_jars(str(tmp_path / "empty")) == []


def test_extensions_are_loaded(tmp_path, monkeypatch):
    with zipfile.ZipFile(tmp_path / "extension.jar", "w") as jar:
        jar.writestr("paquo-test-extension.txt", "hello")
    code = (
        "from paquo.java import JClass; "
        "print(JClass('java.lang.ClassLoader').getSystemResource('paquo-test-extension.txt') is not None)"
    )

    def run(**env):
        # extensions can only be loaded when the jvm starts
        process = subprocess.run(
            [sys.executable, "-c", code], env={**os.environ, **env}, capture_output=True, text=True, check=True
        )
        return process.stdout.split()[-1]

    assert run() == "False"
    assert run(PAQUO_QUPATH_EXTENSIONS=json.dumps([str(tmp_path)])) == "True"
    # relative to the current directory
    monkeypatch.chdir(tmp_path)
    assert run(PAQUO_QUPATH_EXTENSIONS='["extension.jar"]') == "True"
