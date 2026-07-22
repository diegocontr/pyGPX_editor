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
        """Return a stage-free GPX document containing points from `start` through `end`."""
        self._validate_range(start, end)
        return self._document_with_segments([(start, end)])

    def remove_range(self, start: int, end: int) -> bytes:
        """Return a stage-free GPX document with points from `start` through `end` removed."""
        self._validate_range(start, end)
        ranges = [(0, start - 1), (end + 1, len(self.points) - 1)]
        return self._document_with_segments(ranges)

    def without_stages(self) -> bytes:
        """Return every track point in a single track segment, keeping waypoints intact."""
        return self._document_with_segments([(0, len(self.points) - 1)])

    def with_stages(self, boundaries: list[int]) -> bytes:
        """Return one GPX track whose segments are defined by ordered stage boundaries."""
        ordered_boundaries = sorted(set(boundaries))
        if len(ordered_boundaries) < 2:
            raise ValueError("At least two distinct stage boundaries are required.")
        for index in ordered_boundaries:
            self._validate_range(index, index)
        return self._document_with_segments(
            list(zip(ordered_boundaries, ordered_boundaries[1:]))
        )

    def reversed_path(self) -> bytes:
        """Reverse track and segment order without modifying GPX waypoints."""
        root = deepcopy(self.root)
        tracks = [child for child in root if _local_name(child.tag) == "trk"]
        for track in tracks:
            root.remove(track)

        for track in reversed(tracks):
            segments = [child for child in track if _local_name(child.tag) == "trkseg"]
            for segment in segments:
                track.remove(segment)
            for segment in reversed(segments):
                track_points = [child for child in segment if _local_name(child.tag) == "trkpt"]
                for point in track_points:
                    segment.remove(point)
                segment.extend(reversed(track_points))
                track.append(segment)
            root.append(track)

        _register_namespace_from_tag(root.tag)
        return ET.tostring(root, encoding="utf-8", xml_declaration=True)

    def _validate_range(self, start: int, end: int) -> None:
        if not 0 <= start <= end < len(self.points):
            raise ValueError("The selected point range is outside this GPX file.")

    def _document_with_segments(self, ranges: list[tuple[int, int]]) -> bytes:
        """Build a GPX copy with one track and a segment for each requested point range."""
        root = deepcopy(self.root)
        source_points = [element for element in root.iter() if _local_name(element.tag) == "trkpt"]
        for track in [child for child in root if _local_name(child.tag) == "trk"]:
            root.remove(track)

        namespace = _namespace(root.tag)
        track = ET.Element(f"{namespace}trk")
        for start, end in ranges:
            if start > end:
                continue
            self._validate_range(start, end)
            segment = ET.SubElement(track, f"{namespace}trkseg")
            segment.extend(deepcopy(source_points[start : end + 1]))
        if list(track):
            root.append(track)

        _register_namespace_from_tag(root.tag)
        return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _namespace(tag: str) -> str:
    return tag.rsplit("}", 1)[0] + "}" if tag.startswith("{") else ""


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
