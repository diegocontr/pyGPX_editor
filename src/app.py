"""Run a local browser application for cutting GPX stages."""

from __future__ import annotations

import base64
import hashlib
import io
import zipfile
from pathlib import Path

from dash import Dash, Input, Output, State, ctx, dcc, html, no_update
from dash.exceptions import PreventUpdate
import dash_leaflet as dl
import plotly.graph_objects as go

from src.gpx_editor import GPXDocument

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIRECTORY = PROJECT_ROOT / "data"
OUTPUT_DIRECTORY = PROJECT_ROOT / "output"
FILE_CACHE: dict[str, tuple[str, bytes]] = {}


def cache_document(filename: str, content: bytes) -> str:
    """Store a local document in memory and return its stable short identifier."""
    document = GPXDocument(content)  # Validate before presenting the file in the UI.
    key = hashlib.sha256(content).hexdigest()
    FILE_CACHE[key] = (filename, document.source)
    return key


def default_file() -> tuple[str, str]:
    files = sorted(DATA_DIRECTORY.glob("*.gpx"))
    if not files:
        raise FileNotFoundError("Place a .gpx file in the data directory first.")
    path = files[0]
    return cache_document(path.name, path.read_bytes()), path.name


def get_document(key: str) -> tuple[str, GPXDocument]:
    try:
        filename, content = FILE_CACHE[key]
    except KeyError as error:
        raise ValueError("The GPX file is no longer loaded. Upload it again.") from error
    return filename, GPXDocument(content)


def route_layers(document: GPXDocument, selection: dict[str, int] | None) -> list:
    """Create OpenStreetMap layers, including selected-stage endpoints."""
    preview = document.preview()
    positions = list(zip(preview["latitudes"], preview["longitudes"], strict=True))
    layers = [
        dl.TileLayer(
            url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",
            attribution="&copy; OpenStreetMap contributors",
        ),
        dl.Polyline(
            positions=positions,
            color="#1769aa",
            weight=4,
            children=dl.Tooltip("GPX route"),
        ),
    ]
    if selection:
        start = document.points[selection["start"]]
        end = document.points[selection["end"]]
        layers.extend(
            [
                dl.CircleMarker(
                    center=[start.latitude, start.longitude],
                    radius=8,
                    color="#16803c",
                    fill=True,
                    fillOpacity=1,
                    children=dl.Tooltip("Selected stage starts here"),
                ),
                dl.CircleMarker(
                    center=[end.latitude, end.longitude],
                    radius=8,
                    color="#c92a2a",
                    fill=True,
                    fillOpacity=1,
                    children=dl.Tooltip("Selected stage ends here"),
                ),
            ]
        )
    return layers


def route_bounds(document: GPXDocument) -> list[list[float]]:
    return [
        [min(point.latitude for point in document.points), min(point.longitude for point in document.points)],
        [max(point.latitude for point in document.points), max(point.longitude for point in document.points)],
    ]


def profile_figure(preview: dict[str, list[float | int | None]]) -> go.Figure:
    elevations = [value if value is not None else 0 for value in preview["elevations"]]
    figure = go.Figure(
        go.Scattergl(
            x=preview["distances_km"],
            y=elevations,
            mode="lines+markers",
            line={"width": 1.5, "color": "#e66a00"},
            marker={"size": 3, "color": "#e66a00"},
            customdata=preview["indices"],
            hovertemplate="%{x:.2f} km · %{y:.0f} m · point %{customdata}<extra></extra>",
        )
    )
    figure.update_layout(
        title="Elevation profile — drag across the range to select a stage",
        dragmode="select",
        height=300,
        margin={"l": 55, "r": 10, "t": 45, "b": 45},
        xaxis_title="Distance (km)",
        yaxis_title="Elevation (m)",
        paper_bgcolor="#ffffff",
    )
    return figure


def make_download(content: bytes, filename: str):
    return dcc.send_bytes(lambda stream: stream.write(content), filename)


def split_download(document: GPXDocument, start: int, end: int, stem: str):
    buffer = io.BytesIO()
    ranges = {
        "before": (0, start - 1),
        "stage": (start, end),
        "after": (end + 1, len(document.points) - 1),
    }
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for label, (range_start, range_end) in ranges.items():
            if range_start <= range_end:
                archive.writestr(
                    f"{stem}_{label}.gpx", document.keep_range(range_start, range_end)
                )
    return make_download(buffer.getvalue(), f"{stem}_split.zip")


def create_app() -> Dash:
    default_key, default_name = default_file()
    app = Dash(__name__, title="GPX Stage Editor")
    app.layout = html.Main(
        [
            html.H1("GPX Stage Editor"),
            html.P("Select a stage with two map clicks or by dragging across the elevation profile."),
            dcc.Upload(
                id="upload-gpx",
                children=html.Div(["Drop a GPX file here or ", html.Strong("choose a file")]),
                style={
                    "width": "100%", "height": "56px", "lineHeight": "56px",
                    "borderWidth": "1px", "borderStyle": "dashed", "borderRadius": "8px",
                    "textAlign": "center", "marginBottom": "12px",
                },
            ),
            html.Div(f"Loaded: {default_name}", id="file-status"),
            dcc.Store(id="file-store", data={"key": default_key}),
            dcc.Store(id="selection-store"),
            dcc.Store(id="map-start-store"),
            html.H2("Route map"),
            dl.Map(
                id="route-map",
                center=[0, 0],
                zoom=2,
                children=[],
                style={"height": "480px", "width": "100%", "marginBottom": "8px"},
            ),
            html.Div("Click the map twice to select the start and end of a stage.", id="map-status"),
            dcc.Graph(id="profile", config={"displaylogo": False}),
            html.Div("Drag across the profile to select a stage.", id="selection-status"),
            html.Div(
                [
                    html.Button("Download selected stage", id="keep-button", n_clicks=0),
                    html.Button("Download route without stage", id="remove-button", n_clicks=0),
                    html.Button("Download split files (.zip)", id="split-button", n_clicks=0),
                ],
                style={"display": "flex", "gap": "10px", "marginTop": "12px"},
            ),
            dcc.Download(id="download"),
        ],
        style={"maxWidth": "1100px", "margin": "24px auto", "fontFamily": "system-ui, sans-serif"},
    )

    @app.callback(
        Output("file-store", "data"),
        Output("file-status", "children"),
        Input("upload-gpx", "contents"),
        State("upload-gpx", "filename"),
        prevent_initial_call=True,
    )
    def load_upload(contents: str | None, filename: str | None):
        if not contents or not filename:
            raise PreventUpdate
        try:
            _, encoded = contents.split(",", 1)
            key = cache_document(filename, base64.b64decode(encoded))
            _, document = get_document(key)
        except (ValueError, base64.binascii.Error) as error:
            return no_update, f"Could not load file: {error}"
        return {"key": key}, f"Loaded: {filename} ({len(document.points):,} track points)"

    @app.callback(
        Output("profile", "figure"),
        Output("selection-store", "data"),
        Output("map-start-store", "data"),
        Input("file-store", "data"),
    )
    def render_document(file_data: dict[str, str]):
        _, document = get_document(file_data["key"])
        preview = document.preview()
        return profile_figure(preview), None, None

    @app.callback(
        Output("route-map", "children"),
        Output("route-map", "bounds"),
        Input("file-store", "data"),
        Input("selection-store", "data"),
    )
    def render_route_map(file_data: dict[str, str], selection: dict[str, int] | None):
        _, document = get_document(file_data["key"])
        return route_layers(document, selection), route_bounds(document)

    @app.callback(
        Output("selection-store", "data", allow_duplicate=True),
        Output("map-start-store", "data", allow_duplicate=True),
        Output("selection-status", "children"),
        Input("profile", "selectedData"),
        State("file-store", "data"),
        prevent_initial_call=True,
    )
    def record_selection(selected_data: dict | None, file_data: dict[str, str]):
        points = (selected_data or {}).get("points", [])
        indexes = [point.get("customdata") for point in points if point.get("customdata") is not None]
        if not indexes:
            return no_update, no_update, "Drag across the profile to select a stage."
        start, end = int(min(indexes)), int(max(indexes))
        _, document = get_document(file_data["key"])
        selected_distance = document.points[end].distance_m - document.points[start].distance_m
        return {"start": start, "end": end}, None, (
            f"Selected points {start:,}–{end:,} · {selected_distance / 1_000:.2f} km"
        )

    @app.callback(
        Output("map-start-store", "data", allow_duplicate=True),
        Output("selection-store", "data", allow_duplicate=True),
        Output("map-status", "children"),
        Input("route-map", "clickData"),
        State("file-store", "data"),
        State("map-start-store", "data"),
        prevent_initial_call=True,
    )
    def select_from_map(
        click_data: dict | None,
        file_data: dict[str, str],
        map_start: dict[str, int] | None,
    ):
        latlng = (click_data or {}).get("latlng")
        if not latlng:
            raise PreventUpdate
        latitude, longitude = latlng["lat"], latlng["lng"]
        _, document = get_document(file_data["key"])
        nearest = min(
            document.points,
            key=lambda point: (point.latitude - latitude) ** 2 + (point.longitude - longitude) ** 2,
        )
        if map_start is None:
            return {"index": nearest.index}, no_update, (
                f"Start set at point {nearest.index:,} · {nearest.distance_m / 1_000:.2f} km. "
                "Click the end of the stage."
            )
        start, end = sorted((map_start["index"], nearest.index))
        distance_m = document.points[end].distance_m - document.points[start].distance_m
        return None, {"start": start, "end": end}, (
            f"Map selection: points {start:,}–{end:,} · {distance_m / 1_000:.2f} km."
        )

    @app.callback(
        Output("download", "data"),
        Input("keep-button", "n_clicks"),
        Input("remove-button", "n_clicks"),
        Input("split-button", "n_clicks"),
        State("file-store", "data"),
        State("selection-store", "data"),
        prevent_initial_call=True,
    )
    def download_edit(
        _keep_clicks: int,
        _remove_clicks: int,
        _split_clicks: int,
        file_data: dict[str, str],
        selection: dict[str, int] | None,
    ):
        if not selection:
            raise PreventUpdate
        filename, document = get_document(file_data["key"])
        start, end = selection["start"], selection["end"]
        stem = Path(filename).stem
        if ctx.triggered_id == "keep-button":
            return make_download(document.keep_range(start, end), f"{stem}_stage.gpx")
        if ctx.triggered_id == "remove-button":
            return make_download(document.remove_range(start, end), f"{stem}_without_stage.gpx")
        return split_download(document, start, end, stem)

    return app


if __name__ == "__main__":
    OUTPUT_DIRECTORY.mkdir(exist_ok=True)
    create_app().run(debug=True)
