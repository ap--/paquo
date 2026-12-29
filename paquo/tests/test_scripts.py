import pytest
from shapely.geometry import box

from paquo.images import QuPathImageType
from paquo.projects import QuPathProject


@pytest.fixture
def project(tmp_path, svs_small):
    with QuPathProject(tmp_path / "project", mode="x") as qp:
        qp.add_image(svs_small, image_type=QuPathImageType.BRIGHTFIELD_H_E)
        yield qp


@pytest.fixture(scope="module")
def entry(tmp_path_factory, svs_small):
    with QuPathProject(tmp_path_factory.mktemp("scripts") / "project", mode="x") as qp:
        yield qp.add_image(svs_small)


@pytest.mark.parametrize(
    "script,expected", [
        ("return 1", 1),
        ("return 2.5", 2.5),
        ("return 'abc'", "abc"),
        ('return "n=${1 + 1}"', "n=2"),
        ("return 2 ** 100", 2 ** 100),
        ("return true", True),
        ("def a = 1", 1),
        ("return null", None),
        ("return args[1] + args.length", "b2"),
        ("getProjectEntry().getImageName()", "CMU-1-Small-Region.svs"),
        ("getCurrentServer().getWidth()", 2220),
        ("getProject().size()", 1),
    ],
)
def test_run_script_result(entry, script, expected):
    result = entry.run_script(script, args=["a", "b"])
    assert result == expected
    if isinstance(expected, (str, float)) or expected == 2 ** 100:
        assert type(result) is type(expected)


def test_run_script_output(entry, capsys):
    entry.run_script("println 'Größe'; print args; printf(' %d', 3)", args=["x"])
    assert capsys.readouterr().out.replace("\r", "") == "Größe\n[x] 3"


@pytest.mark.parametrize("name", ["script.groovy", "01 my-script (ü).groovy"])
def test_run_script_file(entry, tmp_path, name, capsys):
    path = tmp_path / name
    path.write_text("println 'ü'\n\ndef x = null\nx.length()", encoding="utf-8")
    with pytest.raises(RuntimeError) as excinfo:
        entry.run_script(path)
    assert str(excinfo.value).startswith(f"{name}, line 4: NullPointerException: Cannot invoke method length()")
    # the output until the error is available
    assert capsys.readouterr().out.strip() == "ü"


@pytest.mark.parametrize(
    "script,match", [
        ("def a = \n(", "line 2"),
        ("\nassert 1 == 2", "line 2: PowerAssertionError"),
        ("missing()", "line 1: MissingMethodException"),
    ],
)
def test_run_script_errors(entry, script, match):
    with pytest.raises(RuntimeError, match=match):
        entry.run_script(script)
    # doesn't affect the next script
    assert entry.run_script("return 1") == 1


def test_run_script_invalid_type(entry):
    with pytest.raises(TypeError):
        entry.run_script(123)


def test_run_script_cell_detection(project):
    entry = project.images[0]
    hierarchy = entry.hierarchy
    hierarchy.add_annotation(box(200, 200, 900, 900))
    assert len(hierarchy.cells) == 0

    count = entry.run_script("""
        selectAnnotations()
        runPlugin(
            'qupath.imagej.detect.cells.WatershedCellDetection',
            '{"detectionImageBrightfield": "Hematoxylin OD", "threshold": 0.1}'
        )
        getAnnotationObjects()[0].setName("done")
        return getDetectionObjects().size()
    """)

    assert count > 0
    # available without getting the hierarchy again
    assert len(hierarchy.cells) == len(hierarchy.detections) == count
    project.save()

    with QuPathProject(project.path, mode="r") as qp:
        annotation, = qp.images[0].hierarchy.annotations
        assert annotation.name == "done"
        assert len(annotation.children) == count
        assert annotation.children[0].measurements["Nucleus: Area"] > 0


def test_run_script_changes_without_event_are_saved(project):
    entry = project.images[0]
    entry.hierarchy.add_annotation(box(0, 0, 10, 10))
    entry.save()
    entry.run_script("getAnnotationObjects().each { it.setName('changed') }")
    entry.save()
    entry.unload()
    assert entry.hierarchy.annotations[0].name == "changed"

    # also if the script fails later
    with pytest.raises(RuntimeError):
        entry.run_script("getAnnotationObjects().each { it.setName('again') }; missing()")
    entry.save()
    entry.unload()
    assert entry.hierarchy.annotations[0].name == "again"


def test_project_scripts(project):
    scripts = project.scripts
    assert dict(scripts) == {}
    script = "println 'ü'\nreturn 1\n"
    scripts["My script"] = script
    scripts["a"] = "return 2"
    scripts["a"] = "return 3"
    assert repr(scripts) == "Scripts(['My script', 'a'])"
    assert (project.path.parent / "scripts" / "My script.groovy").read_text(encoding="utf-8") == script

    reopened = QuPathProject(project.path, mode="r").scripts
    assert dict(reopened) == {"My script": script, "a": "return 3"}
    assert project.images[0].run_script(reopened["a"]) == 3

    del scripts["a"]
    assert list(reopened) == ["My script"]
    assert len(reopened) == 1
    with pytest.raises(KeyError):
        _ = scripts["a"]
    with pytest.raises(KeyError):
        del scripts["a"]


def test_project_scripts_invalid_names(project):
    for name in ["", " ", ".hidden", "../outside", "a/b", "a\\b", "a:b", "a\nb", "a.groovy"]:
        with pytest.raises(ValueError):
            project.scripts[name] = "return 1"
    assert not list(project.path.parent.parent.rglob("*.groovy"))


def test_project_scripts_invalid_types(project):
    with pytest.raises(TypeError):
        project.scripts[1] = "abc"
    with pytest.raises(TypeError):
        project.scripts["a"] = 1
