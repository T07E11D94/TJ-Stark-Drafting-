# TJ-STARK DRAFTING

Experimental local AI drafting assistant for Rhino 8, developed by TJ / DD Associates.

The project explores an embedded architectural chat panel, local document retrieval,
voice input and restricted geometry tools. Its aim is to help independent architects
and small practices use local AI without per-request cloud API charges.

## Current status

Early prototype, not a production BIM authoring system. No public adoption or download
metrics are claimed. This repository contains project source, not a finished installer.

- Embedded Rhino panel with image and DWG/DXF import controls.
- Ollama or LM Studio loopback chat connections.
- SQLite FTS5 retrieval over user-supplied UTF-8 text documents (not vector RAG).
- Offline Vosk speech transcription and Windows speech output.
- Restricted dimensioned rectangular-room tools for 2D and 3D geometry.
- Experimental printed-image dimension extraction and approximate grey-wall tracing.
- Experimental plan perception and dimension-fitting modules under development.

### Limitations

Full arbitrary-image reconstruction, dimension-exact floor plans, furniture recognition,
material reconstruction, automated 4K rendering and complete BIM generation are not
verified capabilities. Valid solids alone do not prove architectural correctness.
Image wall tracing is approximate and requires visual review. Heights are separate
parameters. Inspect geometry, dimensions, CAD import warnings and source fidelity.
The source-specific furnished demonstration and its private reference image are excluded.

## Prerequisites

- Windows and an installed, licensed Rhino 8.
- Python with SQLite FTS5; Python 3.11+ is intended, but a complete version matrix is untested.
- Install Python packages with `python -m pip install -r requirements.txt`.
- Ollama at `http://127.0.0.1:11434`, or LM Studio at `http://127.0.0.1:1234`.
- Download appropriate local models separately. Image functions need a vision model;
  the current prototype uses the locally tested `gemma4:26b` model name.
- Tesseract OCR at `C:\Program Files\Tesseract-OCR\tesseract.exe` for image calibration.
- Vosk model `vosk-model-small-en-us-0.15` under `speech_models/` for offline voice.
- An installed McNeel Rhino MCP router at the path expected in `rhino_bridge.py`.
  The router must expose the live Rhino session. It is not bundled here.
- .NET SDK and compatible net7 reference packs to build the Rhino plugin against
  RhinoCommon.dll and Eto.dll in the installed Rhino 8 System directory.

Model weights, Rhino, OCR executables, third-party binaries, client documents and
proprietary block libraries are not distributed with this source repository.

## One Rhino command

Run **TJStarkDrafting** for chat, CAD import and the existing 2D and 3D tools in one panel. The optional launcher removes the old shortcuts that point to that same launcher. A previously loaded legacy plug-in build requires a Rhino restart before its old command disappears.

## Development setup

1. Install prerequisites and download local models independently.
2. Add only documents you are entitled to use under `documents/`.
3. Run `python app.py`; the service listens on `127.0.0.1:8795`.
4. For the web interface, open `http://127.0.0.1:8795/panel`.
5. Build with `dotnet build RhinoPlugin/TJDraftsman.csproj -c Release -o RhinoPlugin/release-stark`.
6. Load `RhinoPlugin/release-stark/TJLocalChat.rhp` in Rhino.
7. Run `TJStarkDrafting` to open the embedded panel. The optional OPEN_CHAT.py loader
   starts the service and sets up the single launcher; set TJ_PYTHON_EXE if Python is not on PATH.
8. Test in a separate millimetre document. Review all proposed dimensions before drafting.

These are development instructions; a clean-machine installation and the full microphone
and image-to-model workflow still require verification.

## Privacy and scope

The configured model endpoints are local loopback endpoints. Initial software and model
downloads require network access. Local deployment is not a security audit: the server
does not provide a hardened multi-user authentication boundary. Keep it on a trusted
single-user machine, never expose its port publicly, and review imported content.

Private documents, images, CAD, outputs, databases, logs and model weights are excluded.
Revit integration is outside this prototype. The project does not certify regulations,
construction readiness or an LOD designation.

### Facade image → trace & draft

1. Import or select a facade image, then click **Facade image → trace & draft**.
2. Compare the detected paths against the image. Click a path to include or exclude it. Use the drawing mode to add a closed silhouette, curved skin, openings, tower frontage or glazing bays. Unclassified edge candidates start deselected.
3. Enter the facade span (length), front-to-back depth (width) and overall height, all in millimetres. Use the same building extents as the reference. Select the open Rhino document and review the overlay. Click **Draft in this Rhino drawing** or press **Send** with the reviewed card ready. It adds geometry on a new layer group without saving or replacing the existing drawing. Use Undo to remove the addition.

The exporter keeps original pixel coordinates on hidden reference layers, maps reviewed traces to editable curves and curved mesh panels, and places an inferred rear surface on a separate layer. It verifies the saved visible geometry's envelope against the three input dimensions. It does not perform calibrated camera reconstruction or recover hidden elevations, true opening sizes, a cropped roof, or construction geometry. The input dimensions constrain the envelope only. Use orthographic views or CAD if individual dimensions must be verified.

Project-specific guides and customer images are local-only and are not included. For other photos the initial suggestions are unclassified image edges, not verified facade components. Install `rhino3dm` alongside the usual server dependencies.

Smoke test: `python -m unittest test_facade_pixel`
