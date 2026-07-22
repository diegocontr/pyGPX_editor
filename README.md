# GPX Stage Editor

A small local Python web application for selecting a stage from a GPX route and downloading an edited copy.

## Use

1. Install the project dependencies.
2. Start the application with `python -m src.app`.
3. Open the local URL shown in the terminal.
4. Before defining your stages, optionally use **Clean existing stages** to merge any input-track stages into one continuous path, or **Reverse path** to edit the loaded route. Both actions update the displayed route and reset any selected boundaries; GPX waypoints are preserved.
5. Click **Set stage start** and click the map; repeat with **Set stage end**. Use **Add middle split** for every extra stage boundary. **Undo last point** and **Reset points** correct mistakes.
6. **Download all stages** produces one clean GPX file per user-defined interval inside a ZIP. **Download one GPX with stages** puts those same intervals in one GPX as track segments.

The initial route is the first `.gpx` file in `data/`. Use the upload area to edit a different local GPX file. Original files are never overwritten.
