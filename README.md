# GPX Stage Editor

A small local Python web application for selecting a stage from a GPX route and downloading an edited copy.

## Use

1. Install the project dependencies.
2. Start the application with `python -m src.app`.
3. Open the local URL shown in the terminal.
4. Click twice on the OpenStreetMap route view to select a stage, or drag across the elevation profile. The map marks the start and end of the selected stage.
5. Download the selected stage, the route without it, or a ZIP containing the parts.

The initial route is the first `.gpx` file in `data/`. Use the upload area to edit a different local GPX file. Original files are never overwritten.
