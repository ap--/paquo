"""example showing how to run QuPath's cell detection via a groovy script"""
from pathlib import Path
from paquo.projects import QuPathProject
from paquo.images import QuPathImageType
from shapely.geometry import box

EXAMPLE_PROJECT = Path(__file__).parent.absolute() / "projects" / "example_07_project"
EXAMPLE_IMAGE = Path(__file__).parent.absolute() / "images" / "image_1.svs"

# Run a command in QuPath and copy its script from the "Workflow" tab
CELL_DETECTION = """
selectAnnotations()
runPlugin('qupath.imagej.detect.cells.WatershedCellDetection', '''{
    "detectionImageBrightfield": "Hematoxylin OD",
    "requestedPixelSizeMicrons": 0.5,
    "backgroundRadiusMicrons": 8.0,
    "medianRadiusMicrons": 0.0,
    "sigmaMicrons": 1.5,
    "minAreaMicrons": 10.0,
    "maxAreaMicrons": 400.0,
    "threshold": 0.1,
    "maxBackground": 2.0,
    "watershedPostProcess": true,
    "cellExpansionMicrons": 5.0,
    "includeNuclei": true,
    "smoothBoundaries": true,
    "makeMeasurements": true
}''')
println "Script found " + getCellObjects().size() + " cells"
"""

with QuPathProject(EXAMPLE_PROJECT, mode='x') as qp:
    print("created", qp.name)
    entry = qp.add_image(EXAMPLE_IMAGE, image_type=QuPathImageType.BRIGHTFIELD_H_E)
    entry.hierarchy.add_annotation(roi=box(200, 200, 900, 900))

    entry.run_script(CELL_DETECTION)

    for cell in entry.hierarchy.cells[:3]:
        print(cell.roi.centroid, cell.measurements["Nucleus: Area"])

    # store the script in the project, so that it's available in QuPath
    qp.scripts["Cell detection"] = CELL_DETECTION

    print(f"done. Please look at {qp.name} in QuPath.")
