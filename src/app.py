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


def route_layers(document: GPXDocument, cuts: dict[str, int | list[int] | None]) -> list:
    """Create OpenStreetMap layers, including the configured stage boundaries."""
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
    start_index = cuts.get("start")
    end_index = cuts.get("end")
    if isinstance(start_index, int):
        start = document.points[start_index]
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
            ]
        )
    if isinstance(end_index, int):
        end = document.points[end_index]
        layers.extend(
            [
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
    for number, index in enumerate(cuts.get("middle", []), start=1):
        point = document.points[index]
        layers.append(
            dl.CircleMarker(
                center=[point.latitude, point.longitude],
                radius=7,
                color="#6f42c1",
                fill=True,
                fillOpacity=1,
                children=dl.Tooltip(f"Stage split {number}"),
            )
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


def stages_download(document: GPXDocument, cuts: dict[str, int | list[int] | None], stem: str):
    """Return one GPX file per interval between the start, middle, and end points."""
    start = cuts.get("start")
    end = cuts.get("end")
    if not isinstance(start, int) or not isinstance(end, int):
        raise ValueError("Set a stage start and end point first.")
    boundaries = sorted({start, *cuts.get("middle", []), end})
    if len(boundaries) < 2:
        raise ValueError("At least two distinct stage boundaries are required.")

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for number, (stage_start, stage_end) in enumerate(zip(boundaries, boundaries[1:]), start=1):
            archive.writestr(
                f"{stem}_stage_{number:02d}.gpx",
                document.keep_range(stage_start, stage_end),
            )
    return make_download(buffer.getvalue(), f"{stem}_stages.zip")


def stage_boundaries(cuts: dict[str, int | list[int] | None]) -> list[int]:
    start, end = cuts.get("start"), cuts.get("end")
    if not isinstance(start, int) or not isinstance(end, int):
        raise ValueError("Set a stage start and end point first.")
    return sorted({start, *cuts.get("middle", []), end})


def empty_cuts() -> dict[str, int | list[int] | None]:
    return {"start": None, "end": None, "middle": []}


def ordered_cuts(cuts: dict[str, int | list[int] | None]) -> dict[str, int | list[int] | None]:
    """Order boundaries along the route and keep middle points inside the stage."""
    start, end = cuts.get("start"), cuts.get("end")
    middle = sorted(set(cuts.get("middle", [])))
    if isinstance(start, int) and isinstance(end, int):
        start, end = sorted((start, end))
        middle = [index for index in middle if start < index < end]
    return {"start": start, "end": end, "middle": middle}


def cut_summary(document: GPXDocument, cuts: dict[str, int | list[int] | None]) -> str:
    start, end = cuts.get("start"), cuts.get("end")
    middle_count = len(cuts.get("middle", []))
    if not isinstance(start, int):
        return "Choose “Set stage start”, then click the map."
    if not isinstance(end, int):
        return "Start set. Choose “Set stage end”, then click the map."
    distance_km = (document.points[end].distance_m - document.points[start].distance_m) / 1_000
    stage_count = middle_count + 1
    return f"Stage range: points {start:,}–{end:,} · {distance_km:.2f} km · {stage_count} output stage(s)."


def create_app() -> Dash:
    default_key, default_name = default_file()
    app = Dash(__name__, title="GPX Stage Editor")
    app.layout = html.Main(
        [
            html.H1("GPX Stage Editor"),
            html.P("Set stage boundaries on the map, add optional split points, then download one GPX per stage."),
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
            dcc.Store(id="cut-store", data=empty_cuts()),
            dcc.Store(id="map-mode-store"),
            html.H2("Route map"),
            dl.Map(
                id="route-map",
                center=[0, 0],
                zoom=2,
                children=[],
                style={"height": "480px", "width": "100%", "marginBottom": "8px"},
            ),
            html.Div(
                [
                    html.Button("Set stage start", id="start-button", n_clicks=0),
                    html.Button("Set stage end", id="end-button", n_clicks=0),
                    html.Button("Add middle split", id="middle-button", n_clicks=0),
                    html.Button("Undo last point", id="undo-button", n_clicks=0),
                    html.Button("Reset points", id="reset-button", n_clicks=0),
                    html.Button("Clean existing stages", id="clean-button", n_clicks=0),
                    html.Button("Reverse path", id="reverse-button", n_clicks=0),
                ],
                style={"display": "flex", "flexWrap": "wrap", "gap": "10px", "marginBottom": "8px"},
            ),
            html.Div("Choose what to position, then click the map.", id="map-status"),
            dcc.Graph(id="profile", config={"displaylogo": False}),
            html.Div("Or drag across the profile to set the complete stage range.", id="selection-status"),
            html.Div(
                [
                    html.Button("Download selected stage", id="keep-button", n_clicks=0),
                    html.Button("Download all stages (.zip)", id="stages-button", n_clicks=0),
                    html.Button("Download one GPX with stages", id="staged-gpx-button", n_clicks=0),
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
        Output("file-store", "data", allow_duplicate=True),
        Output("file-status", "children", allow_duplicate=True),
        Input("clean-button", "n_clicks"),
        Input("reverse-button", "n_clicks"),
        State("file-store", "data"),
        prevent_initial_call=True,
    )
    def edit_loaded_route(
        _clean_clicks: int,
        _reverse_clicks: int,
        file_data: dict[str, str],
    ):
        filename, document = get_document(file_data["key"])
        if ctx.triggered_id == "clean-button":
            edited_content = document.without_stages()
            action = "Existing stages removed"
        else:
            edited_content = document.reversed_path()
            action = "Path reversed"
        key = cache_document(filename, edited_content)
        _, edited_document = get_document(key)
        return {"key": key}, f"{action}: {filename} ({len(edited_document.points):,} track points)"

    @app.callback(
        Output("profile", "figure"),
        Input("file-store", "data"),
    )
    def render_document(file_data: dict[str, str]):
        _, document = get_document(file_data["key"])
        preview = document.preview()
        return profile_figure(preview)

    @app.callback(
        Output("route-map", "children"),
        Output("route-map", "bounds"),
        Input("file-store", "data"),
        Input("cut-store", "data"),
    )
    def render_route_map(file_data: dict[str, str], cuts: dict[str, int | list[int] | None]):
        _, document = get_document(file_data["key"])
        return route_layers(document, cuts), route_bounds(document)

    @app.callback(
        Output("cut-store", "data"),
        Output("map-mode-store", "data"),
        Output("map-status", "children"),
        Output("selection-status", "children"),
        Input("profile", "selectedData"),
        Input("route-map", "clickData"),
        Input("start-button", "n_clicks"),
        Input("end-button", "n_clicks"),
        Input("middle-button", "n_clicks"),
        Input("undo-button", "n_clicks"),
        Input("reset-button", "n_clicks"),
        Input("file-store", "data"),
        State("cut-store", "data"),
        State("map-mode-store", "data"),
    )
    def configure_cuts(
        selected_data: dict | None,
        click_data: dict | None,
        _start_clicks: int,
        _end_clicks: int,
        _middle_clicks: int,
        _undo_clicks: int,
        _reset_clicks: int,
        file_data: dict[str, str],
        current_cuts: dict[str, int | list[int] | None],
        map_mode: str | None,
    ):
        trigger = ctx.triggered_id
        _, document = get_document(file_data["key"])
        cuts = ordered_cuts(current_cuts or empty_cuts())
        if trigger == "file-store":
            return empty_cuts(), None, "Choose what to position, then click the map.", "Or drag across the profile to set the complete stage range."
        if trigger == "start-button":
            return cuts, "start", "Map mode: click the stage start point.", cut_summary(document, cuts)
        if trigger == "end-button":
            return cuts, "end", "Map mode: click the stage end point.", cut_summary(document, cuts)
        if trigger == "middle-button":
            if not isinstance(cuts.get("start"), int) or not isinstance(cuts.get("end"), int):
                return cuts, None, "Set the stage start and end before adding middle splits.", cut_summary(document, cuts)
            return cuts, "middle", "Map mode: click every additional split point.", cut_summary(document, cuts)
        if trigger == "undo-button":
            if cuts["middle"]:
                cuts["middle"] = cuts["middle"][:-1]
            elif cuts["end"] is not None:
                cuts["end"] = None
            elif cuts["start"] is not None:
                cuts["start"] = None
            return cuts, None, "Removed the last configured point.", cut_summary(document, cuts)
        if trigger == "reset-button":
            return empty_cuts(), None, "All stage points were reset.", "Choose “Set stage start”, then click the map."
        if trigger == "profile":
            indexes = [point.get("customdata") for point in (selected_data or {}).get("points", []) if point.get("customdata") is not None]
            if not indexes:
                raise PreventUpdate
            cuts = {"start": int(min(indexes)), "end": int(max(indexes)), "middle": []}
            return cuts, None, "Stage range set from the elevation profile.", cut_summary(document, cuts)
        if trigger == "route-map":
            latlng = (click_data or {}).get("latlng")
            if not latlng or map_mode is None:
                return cuts, map_mode, "Choose a point type before clicking the map.", cut_summary(document, cuts)
            nearest = min(
                document.points,
                key=lambda point: (point.latitude - latlng["lat"]) ** 2 + (point.longitude - latlng["lng"]) ** 2,
            )
            if map_mode == "start":
                cuts["start"] = nearest.index
            elif map_mode == "end":
                cuts["end"] = nearest.index
            else:
                cuts["middle"] = [*cuts["middle"], nearest.index]
            cuts = ordered_cuts(cuts)
            next_mode = "middle" if map_mode == "middle" else None
            return cuts, next_mode, f"Set {map_mode} at point {nearest.index:,}.", cut_summary(document, cuts)
        raise PreventUpdate

    @app.callback(
        Output("download", "data"),
        Input("keep-button", "n_clicks"),
        Input("stages-button", "n_clicks"),
        Input("staged-gpx-button", "n_clicks"),
        State("file-store", "data"),
        State("cut-store", "data"),
        prevent_initial_call=True,
    )
    def download_edit(
        _keep_clicks: int,
        _stages_clicks: int,
        _staged_gpx_clicks: int,
        file_data: dict[str, str],
        cuts: dict[str, int | list[int] | None],
    ):
        filename, document = get_document(file_data["key"])
        stem = Path(filename).stem
        try:
            boundaries = stage_boundaries(cuts)
        except ValueError:
            raise PreventUpdate
        start, end = boundaries[0], boundaries[-1]
        if ctx.triggered_id == "keep-button":
            return make_download(document.keep_range(start, end), f"{stem}_stage.gpx")
        if ctx.triggered_id == "stages-button":
            return stages_download(document, cuts, stem)
        if ctx.triggered_id == "staged-gpx-button":
            return make_download(document.with_stages(boundaries), f"{stem}_with_stages.gpx")
        raise PreventUpdate

    return app


if __name__ == "__main__":
    OUTPUT_DIRECTORY.mkdir(exist_ok=True)
    create_app().run(debug=True)
