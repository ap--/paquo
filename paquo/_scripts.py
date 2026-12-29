"""run groovy scripts, and access the scripts stored in projects"""
import re
from collections.abc import Iterable
from collections.abc import Iterator
from collections.abc import MutableMapping
from typing import TYPE_CHECKING
from typing import Any

import jpype

from paquo._logging import redirect
from paquo.java import QP
from paquo.java import BigDecimal
from paquo.java import BigInteger
from paquo.java import Binding
from paquo.java import CharSequence
from paquo.java import CompilerConfiguration
from paquo.java import GroovyShell
from paquo.java import ImportCustomizer
from paquo.java import QPEx
from paquo.java import String
from paquo.java import StringWriter
from paquo.java import Throwable

if TYPE_CHECKING:
    import paquo.projects


def _java_strings(values: Iterable[str]) -> Any:
    return jpype.JArray(jpype.JString)([str(value) for value in values])


def _create_shell(binding: Any) -> Any:
    """create a shell with the same default imports as QuPath's script editor"""
    imports = ImportCustomizer()
    imports.addImports(_java_strings(cls.getName() for cls in QPEx.getCoreClasses()))
    imports.addStaticStars(_java_strings([QPEx.class_.getName()]))
    config = CompilerConfiguration()
    config.addCompilationCustomizers([imports])
    return GroovyShell(binding, config)


def _error_message(err: Any, name: str) -> str:
    lines = [int(frame.getLineNumber()) for frame in err.getStackTrace() if frame.getFileName() == name]
    location = f"{name}, line {lines[0]}" if lines else name
    return f"{location}: {err.getClass().getSimpleName()}: {err.getMessage()}"


def run_groovy_script(source: str, *, name: str, args: Iterable[str], project: Any, image_data: Any) -> Any:
    """run a script for an image and return its result"""
    binding = Binding()
    binding.setVariable("args", _java_strings(args))
    # collect everything that is printed, because Java can't write to sys.stdout
    output = StringWriter()
    binding.setVariable("out", output)

    try:
        with redirect(stdout=True, stderr=True):
            QP.setBatchProjectAndImage(project, image_data)
            try:
                result = _create_shell(binding).evaluate(String(source), String(name))
            finally:
                QP.resetBatchProjectAndImage()
    except Throwable as err:
        raise RuntimeError(_error_message(err, name)) from err
    finally:
        # Scripts can change objects without notifying the hierarchy, and those changes
        # wouldn't be saved. QuPath always saves after "Run for project" too.
        image_data.setChanged(True)
        print(str(output.toString()), end="")

    if isinstance(result, CharSequence):  # String, or GString for "text with ${variables}"
        return str(result.toString())
    if isinstance(result, BigInteger):
        return int(str(result.toString()))
    if isinstance(result, BigDecimal):  # the type of decimal numbers in groovy
        return float(result.doubleValue())
    return result


class ProjectScripts(MutableMapping[str, str]):
    """dict interface for the scripts stored in a project

    Changes are written immediately.
    """

    def __init__(self, project: "paquo.projects.QuPathProject") -> None:
        # noinspection PyProtectedMember
        self._readonly = project._readonly
        self._manager = project.java_object.getScripts()

    def __getitem__(self, name: str) -> str:
        if name not in self:
            raise KeyError(name)
        return str(self._manager.get(String(name)))

    def __setitem__(self, name: str, script: str) -> None:
        if self._readonly:
            raise OSError("project in readonly mode")
        if not isinstance(name, str):
            raise TypeError(f"name must be of type `str` got `{type(name)}`")
        if not isinstance(script, str):
            raise TypeError(f"script must be of type `str` got `{type(script)}`")
        # the name is used as file name, and QuPath doesn't check it
        if not name.strip() or name.startswith(".") or re.search(r'[<>:"/\\|?*\x00-\x1f]', name):
            raise ValueError(f"not a valid name for a script: {name!r}")
        if name.lower().endswith(".groovy"):
            raise ValueError(f"QuPath adds '.groovy' to the name, use {name[:-7]!r} instead of {name!r}")
        self._manager.put(String(name), String(script))

    def __delitem__(self, name: str) -> None:
        if self._readonly:
            raise OSError("project in readonly mode")
        if name not in self:
            raise KeyError(name)
        self._manager.remove(String(name))

    def __contains__(self, name: object) -> bool:
        return name in list(self)

    def __iter__(self) -> Iterator[str]:
        return iter(sorted(str(name) for name in self._manager.getNames()))

    def __len__(self) -> int:
        return len(self._manager.getNames())

    def __repr__(self) -> str:
        return f"Scripts({list(self)!r})"
