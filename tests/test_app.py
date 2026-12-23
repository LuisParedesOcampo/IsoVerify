"""Run the real app with simulated images whose error is known."""
import pytest
from streamlit.testing.v1 import AppTest

from conftest import ROOT


def analyze(app, images, same_name=False):
    names = ["image.dcm" if same_name else f"image{i}.dcm" for i in range(len(images))]
    uploader = next(u for u in app.file_uploader if u.label == "Upload DICOM files")
    uploader.set_value([(n, data, "application/dicom") for n, data in zip(names, images)])
    next(b for b in app.button if "Run Winston" in b.label).click()
    app.run()
    assert not app.exception


def add_to_trend(app):
    # AppTest cannot type a new option, so the machine comes from the loaded CSV
    assert next(s for s in app.selectbox if s.label == "Machine ID").value == "Linac1"
    next(b for b in app.button if "Add to trend" in b.label).click()
    app.run()
    assert not app.exception


@pytest.fixture
def app():
    app = AppTest.from_file(str(ROOT / "main.py"), default_timeout=120).run()
    assert not app.exception
    return app


def test_known_offsets_and_trend(app, images_by_offset):
    trend_uploader = next(u for u in app.file_uploader if u.label == "Load a trend CSV")
    trend_uploader.set_value(("t.csv", b"date,machine_id,max_2d_mm\n2026-01-01 07:00,Linac1,0.5\n", "text/csv"))
    app.run()
    for offset, message in ((0.0, "PASS"), (1.2, "out of tolerance"), (2.0, "above action level")):
        analyze(app, images_by_offset[offset])
        assert app.session_state.wl_metrics["max_2d"] == pytest.approx(offset, abs=0.05)
        assert app.session_state.wl_metrics["date"] == "2026-01-15 07:30"
        assert app.session_state.pdf_data.startswith(b"%PDF")
        shown = [e.value for e in (*app.success, *app.warning, *app.error)]
        assert any(message in text for text in shown)
        assert any("engineering intervention" in text for text in shown) == (offset == 2.0)
        add_to_trend(app)
    assert len(app.session_state.df_trend) == 4

    add_to_trend(app)
    assert len(app.session_state.df_trend) == 4


def test_images_with_the_same_name_are_all_analyzed(app, images_by_offset):
    analyze(app, images_by_offset[0.0], same_name=True)
    assert app.session_state.wl_metrics["n_images"] == 4
