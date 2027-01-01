# GeoAI Platform roadmap

The backend runs a trained Padena U-Net on a real Sentinel-2 tile. The next milestone is a local React demo where a reviewer can select a tile, run inference and inspect the source image and probability map together.

[Project overview](../README.md) · [Padena setup and verification](padena-inference.md) · [Synthetic demo](demo-pipeline.md)

## What works today

| Capability | Verified scope |
| --- | --- |
| Local development | FastAPI, Docker Compose, PostgreSQL with PostGIS, and Alembic migrations |
| Model execution | Plugin discovery, version resolution, a shared model provider and an inference engine with trace events and timings |
| Synthetic demo | A small request exercises the API with DummyModel without Padena weights |
| Padena input | A local Python client reads a GeoTIFF tile, checks image and mask alignment, and sends four bands and spatial metadata as JSON |
| Padena output | The API returns a probability map, spatial metadata, model provenance and a trace ID |
| Persistence | The platform has dataset, run and result records. Saving a Padena probability raster automatically remains future work |
| Frontend | The React, TypeScript and Leaflet workspace provides the starting point for the Padena viewer |

### Evidence and limits

For the first test tile of `padena_dataset_v1.0.0`, direct inference with `padena_model` version `1.0.0` matched both the engine and the reconstructed HTTP output across all 65,536 float32 probabilities. The maximum absolute difference was zero. Spatial metadata, provenance and binary predictions at threshold 0.5 also agreed.

This comparison checks whether the platform preserves predictions. On the same tile, the model detected none of the 1,420 labelled positive pixels at threshold 0.5. Both predicted positives fell in the ignored region. The demo should show this limitation alongside the result. A single tile cannot establish performance across the dataset.

## Next milestone — local Padena demo

### 1. Connect the frontend

- Let the user select a sample tile from a configured local release.
- Define how the browser obtains the image preview and inference input. The current Python client reads GeoTIFF files locally and sends JSON to `POST /inference`.
- Use the registered model name and version. Keep filesystem paths, credentials and model class selection on the server.
- Show loading, success and error states. Clear stale predictions when the selected tile changes.

### 2. Display the result in its spatial context

- Show an RGB preview using B4, B3 and B2. Keep the model input in B2, B3, B4, B8 order.
- Display continuous probabilities with a labelled scale from 0 to 1. If a binary overlay is available, show the threshold used.
- Transform the source coordinates for the map display and check the overlay against the image extent. The verified sample uses EPSG:32639 and 10 m pixels.
- When showing reference labels, distinguish ignored pixels from labelled negatives.
- Expose the tile identifier, model version, trace ID and inference timing alongside the image.

### 3. Verify and document the demo

The local demo is ready for review when a user can follow the setup instructions, select a tile, run the registered model and inspect the aligned result. Verify that the displayed result belongs to the selected tile and that its trace ID can be found in the backend logs.

Record the setup, screenshots, required external artifacts and known limitations in the platform documentation. Cross-check the dataset and model release references with the dataset curation repository. Keep the synthetic demo available for reviewers without local artifacts.

## Later work

| Area | Planned work |
| --- | --- |
| Geospatial persistence | Store probability rasters or references to them and link each result to the input tile, dataset release, model version and run |
| Evaluation and governance | Report labelled and ignored pixel counts, threshold policy, precision, recall, IoU and F1 across a defined split. Compare versions on the same inputs |
| Raster processing | Support large-scene tiling, nodata and cloud handling, resampling, COG access and reconstruction of predictions across tile boundaries |
| Postprocessing | Explore mask cleanup, polygonisation, area summaries and geospatial export |
| Map interaction | Add area selection, run comparison and reviewer feedback as persisted outputs become available |
| Execution at scale | Measure workload size and latency before adding background workers, queues, retries or GPU scheduling |
| Deployment | Revisit cloud hosting after the local demo. Restrict dynamic imports and file access, add access controls and review operational requirements before exposing the service |

## Design principles

Keep model-specific preprocessing in the model integration layer. Use shared contracts for inputs, outputs and provenance. Preserve the ability to verify changes independently through direct execution, the inference engine and HTTP.
