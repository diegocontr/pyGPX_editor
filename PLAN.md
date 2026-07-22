# GPX Editor — Simple Plan

## Goal

Create a small local Python tool to load a GPX route, select a section interactively, cut or keep it, and save the result.

## Technology

- **Dash + Plotly** for the local browser interface
- **gpxpy** for reading and writing GPX files

## First version

1. Load a GPX file.
2. Display the route on a map and a distance/elevation profile.
3. Select a range on the profile.
4. Choose an action:
   - keep the selected section;
   - remove the selected section;
   - split at the selection boundaries.
5. Preview the edited route.
6. Save it as a new GPX file without overwriting the original.

## Implementation steps

1. Add project dependencies and a simple application entry point.
2. Implement GPX loading and flatten track points into an ordered list.
3. Build the map and elevation profile.
4. Connect profile selection to the corresponding GPX point indexes.
5. Implement keep, remove, split, reset, and save actions.
6. Test with GPX files containing one or multiple track segments.

## Out of scope initially

- Route drawing or moving individual points
- User accounts or online hosting
- Mobile-specific interface
- Advanced undo history
