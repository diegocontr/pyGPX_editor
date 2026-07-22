from base64 import b64decode
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile
from xml.etree import ElementTree as ET

import gpxpy

from src.app import stages_download
from src.gpx_editor import GPXDocument


def count_track_points(content: bytes) -> int:
    root = ET.fromstring(content)
    return sum(element.tag.rsplit("}", 1)[-1] == "trkpt" for element in root.iter())


def count_elements(content: bytes, name: str) -> int:
    root = ET.fromstring(content)
    return sum(element.tag.rsplit("}", 1)[-1] == name for element in root.iter())


def track_coordinates(content: bytes) -> list[tuple[str, str]]:
    root = ET.fromstring(content)
    return [
        (element.attrib["lat"], element.attrib["lon"])
        for element in root.iter()
        if element.tag.rsplit("}", 1)[-1] == "trkpt"
    ]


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


def test_stage_cleanup_and_combined_stage_export() -> None:
        path = next(Path("data").glob("*.gpx"))
        document = GPXDocument(path.read_bytes())

        cleaned = document.without_stages()
        staged = document.with_stages([100, 200, 300, 400])

        assert count_track_points(cleaned) == len(document.points)
        assert count_elements(cleaned, "trk") == 1
        assert count_elements(cleaned, "trkseg") == 1
        assert count_elements(staged, "trk") == 1
        assert count_elements(staged, "trkseg") == 3
        assert count_track_points(staged) == 303
        assert gpxpy.parse(staged.decode("utf-8")).tracks[0].segments


def test_reversing_path_keeps_waypoints_and_reverses_track_points() -> None:
        source = b'''<?xml version="1.0" encoding="UTF-8"?>
        <gpx version="1.1" creator="test" xmlns="http://www.topografix.com/GPX/1/1">
            <wpt lat="10" lon="20"><name>Keep me</name></wpt>
            <trk><trkseg><trkpt lat="1" lon="1"/><trkpt lat="2" lon="2"/></trkseg></trk>
            <trk><trkseg><trkpt lat="3" lon="3"/><trkpt lat="4" lon="4"/></trkseg></trk>
        </gpx>'''

        reversed_gpx = GPXDocument(source).reversed_path()
        root = ET.fromstring(reversed_gpx)
        waypoints = [element for element in root if element.tag.rsplit("}", 1)[-1] == "wpt"]

        assert [(point.attrib["lat"], point.attrib["lon"]) for point in waypoints] == [("10", "20")]
        assert track_coordinates(reversed_gpx) == [("4", "4"), ("3", "3"), ("2", "2"), ("1", "1")]


def test_middle_points_create_one_file_per_stage() -> None:
    path = next(Path("data").glob("*.gpx"))
    document = GPXDocument(path.read_bytes())

    download = stages_download(
        document,
        {"start": 100, "end": 400, "middle": [200, 300]},
        "route",
    )

    with ZipFile(BytesIO(b64decode(download["content"]))) as archive:
        assert archive.namelist() == [
            "route_stage_01.gpx",
            "route_stage_02.gpx",
            "route_stage_03.gpx",
        ]
        assert count_track_points(archive.read("route_stage_01.gpx")) == 101
        assert count_track_points(archive.read("route_stage_02.gpx")) == 101
        assert count_track_points(archive.read("route_stage_03.gpx")) == 101
