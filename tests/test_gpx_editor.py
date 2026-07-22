from pathlib import Path
from xml.etree import ElementTree as ET

import gpxpy

from src.gpx_editor import GPXDocument


def count_track_points(content: bytes) -> int:
    root = ET.fromstring(content)
    return sum(element.tag.rsplit("}", 1)[-1] == "trkpt" for element in root.iter())


def test_sample_file_can_be_kept_removed_and_read_again() -> None:
    path = next(Path("data").glob("*.gpx"))
    document = GPXDocument(path.read_bytes())

    assert len(document.points) == 75_187
    assert len(document.preview()["indices"]) <= 5_000

    selected = document.keep_range(10, 20)
    remaining = document.remove_range(10, 20)

    assert count_track_points(selected) == 11
    assert count_track_points(remaining) == len(document.points) - 11
    assert gpxpy.parse(selected.decode("utf-8")).tracks
    assert gpxpy.parse(remaining.decode("utf-8")).tracks
