import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def simulate_images(folder, offset_left_mm=0.0):
    """Create four simulated EPID images (gantry 0, 90, 180, 270) with a known BB offset."""
    from pylinac.core.image_generator import AS1200Image, GaussianFilterLayer
    from pylinac.core.image_generator.layers import FilteredFieldLayer
    from pylinac.core.image_generator.utils import generate_winstonlutz

    generate_winstonlutz(
        simulator=AS1200Image(sid=1000), field_layer=FilteredFieldLayer, dir_out=str(folder),
        final_layers=[GaussianFilterLayer(sigma_mm=1)], bb_size_mm=5, offset_mm_left=offset_left_mm,
        tags={"ContentDate": "20260115", "ContentTime": "073000"},
    )
    return [p.read_bytes() for p in sorted(folder.glob("*.dcm"))]


@pytest.fixture(scope="session")
def images_by_offset(tmp_path_factory):
    return {mm: simulate_images(tmp_path_factory.mktemp("wl"), mm) for mm in (0.0, 1.2, 2.0)}
