"""The image fetches the files the program expects."""

from pathlib import Path

from appa.match import model as m


def test_the_dockerfile_and_the_program_agree_on_the_model():
    text = (Path(__file__).resolve().parents[2] / "Dockerfile").read_text()
    assert m.REVISION in text
    for name, digest in m.FILES.items():
        assert f"sha256:{digest}" in text and f"/{name} /model/" in text
