"""example showing how to add annotations as children of other annotations"""
from pathlib import Path
from paquo.projects import QuPathProject
from paquo.images import QuPathImageType
from shapely.geometry import box

EXAMPLE_PROJECT = Path(__file__).parent.absolute() / "projects" / "example_06_project"
EXAMPLE_IMAGE = Path(__file__).parent.absolute() / "images" / "image_1.svs"


def print_tree(path_object, indent=0):
    for child in path_object.children:
        print(" " * indent + child.name)
        print_tree(child, indent + 2)


with QuPathProject(EXAMPLE_PROJECT, mode='x') as qp:
    print("created", qp.name)
    entry = qp.add_image(EXAMPLE_IMAGE, image_type=QuPathImageType.BRIGHTFIELD_H_E)
    hierarchy = entry.hierarchy

    # option 1: set the parent when adding an object
    tissue = hierarchy.add_annotation(roi=box(400, 400, 600, 600))
    tissue.name = "Tissue"
    tumor = hierarchy.add_annotation(roi=box(410, 410, 500, 500), parent=tissue)
    tumor.name = "Tumor"
    necrosis = hierarchy.add_annotation(roi=box(420, 420, 450, 450), parent=tumor)
    necrosis.name = "Necrosis"

    # option 2: add all objects, and let QuPath find the parents based on their location
    for name, roi in {
        "Other Tissue": box(700, 700, 900, 900),
        "Other Tumor": box(710, 710, 800, 800),
    }.items():
        annotation = hierarchy.add_annotation(roi=roi)
        annotation.name = name
    hierarchy.resolve_hierarchy()

    print_tree(hierarchy.root)
    print(f"done. Please look at {qp.name} in QuPath.")
