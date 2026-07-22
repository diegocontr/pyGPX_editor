"""GPX parsing and non-destructive stage editing helpers."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from math import asin, ceil, cos, radians, sin, sqrt
from xml.etree import ElementTree as ET

EARTH_RADIUS_METERS = 6_371_008.8


@dataclass(frozen=True)
class TrackPoint:
    """A track point with its distance from the beginning of the GPX file."""

    index: int
    latitude: float
    longitude: float
    elevation: float | None
    distance_m: float


class GPXDocument:
    """A GPX document that can create edited copies without changing its source."""

    def __init__(self, source: bytes) -> None:
        self.source = source
        try:
            self.root = ET.fromstring(source)
        except ET.ParseError as error:
            raise ValueError(f"The file is not valid XML: {error}") from error

        if _local_name(self.root.tag) != "gpx":
            raise ValueError("The file does not contain a GPX root element.")

        self.points = self._read_points()
        if not self.points:
            raise ValueError("The GPX file does not contain any track points.")

    def _read_points(self) -> list[TrackPoint]:
        points: list[TrackPoint] = []
        previous: TrackPoint | None = None
        distance_m = 0.0

        for element in self.root.iter():
            if _local_name(element.tag) != "trkpt":
                continue
            try:
                latitude = float(element.attrib["lat"])
                longitude = float(element.attrib["lon"])
            except (KeyError, ValueError) as error:
                raise ValueError("A track point has invalid latitude or longitude.") from error

            elevation = _child_float(element, "ele")
            if previous is not None:
                distance_m += _haversine_meters(
                    previous.latitude, previous.longitude, latitude, longitude
                )
            point = TrackPoint(len(points), latitude, longitude, elevation, distance_m)
            points.append(point)
            previous = point

        return points

    def preview(self, maximum_points: int = 5_000) -> dict[str, list[float | int | None]]:
        """Return evenly sampled points suitable for responsive Plotly charts."""
        indices = _sample_indices(len(self.points), maximum_points)
        selected = [self.points[index] for index in indices]
        return {
            "indices": [point.index for point in selected],
            "latitudes": [point.latitude for point in selected],
            "longitudes": [point.longitude for point in selected],
            "elevations": [point.elevation for point in selected],
            "distances_km": [round(point.distance_m / 1_000, 3) for point in selected],
        }

    def keep_range(self, start: int, end: int) -> bytes:
        """Return a valid GPX document containing points from `start` through `end`."""
        self._validate_range(start, end)
        return self._filtered_copy(set(range(start, end + 1)))

    def remove_range(self, start: int, end: int) -> bytes:
        """Return a GPX document with points from `start` through `end` removed."""
        self._validate_range(start, end)
        return self._filtered_copy(
            set(range(len(self.points))) - set(range(start, end + 1))
        )

    def _validate_range(self, start: int, end: int) -> None:
        if not 0 <= start <= end < len(self.points):
            raise ValueError("The selected point range is outside this GPX file.")

    def _filtered_copy(self, indexes_to_keep: set[int]) -> bytes:
        root = deepcopy(self.root)
        index = 0

        for parent in root.iter():
            track_points = [child for child in list(parent) if _local_name(child.tag) == "trkpt"]
            for point in track_points:
                if index not in indexes_to_keep:
                    parent.remove(point)
                index += 1

        # Empty segments are legal GPX but are not useful to GPS applications.
        for parent in root.iter():
            for child in list(parent):
                if _local_name(child.tag) == "trkseg" and not any(
                    _local_name(grandchild.tag) == "trkpt" for grandchild in child
                ):
                    parent.remove(child)

        _register_namespace_from_tag(root.tag)
        return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child_float(element: ET.Element, name: str) -> float | None:
    for child in element:
        if _local_name(child.tag) == name and child.text:
            try:
                return float(child.text)
            except ValueError:
                return None
    return None


def _haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    lat_delta = radians(lat2 - lat1)
    lon_delta = radians(lon2 - lon1)
    a = sin(lat_delta / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(lon_delta / 2) ** 2
    return 2 * EARTH_RADIUS_METERS * asin(sqrt(a))


def _sample_indices(count: int, maximum_points: int) -> list[int]:
    if count <= maximum_points:
        return list(range(count))
    step = ceil((count - 1) / (maximum_points - 1))
    indices = list(range(0, count, step))
    if indices[-1] != count - 1:
        indices.append(count - 1)
    return indices


def _register_namespace_from_tag(tag: str) -> None:
    if tag.startswith("{"):
        ET.register_namespace("", tag[1:].split("}", 1)[0])
