# Padena inference and verification

Use this workflow to compare a direct prediction with the platform engine and HTTP API on the same Sentinel-2 tile. For a first run without Padena artifacts, use the [synthetic demo](../README.md#reproducible-demo).

## Install dependencies

Run these commands from the repository root in a Python 3.13 virtual environment. The CPU installation follows the project CI configuration. Skip the PyTorch installation if a compatible build is already installed.

```powershell
python -m pip install -r requirements.txt
python -m pip install "torch==2.14.1+cpu" --index-url https://download.pytorch.org/whl/cpu
python -m pip install -r requirements-inference.txt
python -m pip install -r requirements-geo.txt -r requirements-visualization.txt
python -m pip install -r requirements-dev.txt
python -m pip check
```

For automated checks, run `python -m pytest tests/`. The API tests use an isolated router with a simulated plugin executor. The real model comparison below requires local artifacts and a running server.

## Configure local artifacts

Obtain the matching Padena model and dataset releases from the dataset curation workflow. Keep the complete directory structure, including model weights, metadata, dataset manifests and paired test images and masks. Installing the Python package alone does not supply these files.

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Keep your existing application settings, including the required database configuration. Set these entries in the local `.env` file, replacing the example paths with actual directories.

```dotenv
PADENA_MODEL_ROOT=D:/artifacts/models/padena_model_v1.0.0
PADENA_MODEL_VERSION=1.0.0
PADENA_DATASET_ROOT=D:/artifacts/releases/padena_dataset_v1.0.0
```

Keep credentials and artifacts out of Git. Load the environment before importing configuration-dependent modules. Restart the server after changing model settings.

## Compare direct and engine predictions

```powershell
python -m scripts.run_padena_inference
```

The script selects the first test pair, checks spatial alignment, runs the model directly and through the engine, compares outputs and writes a figure under `artifacts/inference/`.

## Run the HTTP comparison

Use two terminals in the same environment. Free port 8000 first if a Docker backend is already listening there. Keep this development server on loopback. The plugin interface supports dynamic model loading and should only receive trusted requests.

**Terminal 1** starts the API with the local configuration.

```powershell
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --env-file .env
```

**Terminal 2** checks the server and runs the client. The final command also loads the reference model in the client process.

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8000/health"
python -m scripts.run_padena_api_inference
python -m scripts.run_padena_api_inference --verify-local
```

A healthy response confirms that the container is available. The inference request verifies the configured model. The client sends an exact model version and inline data through `POST /inference`. The server resolves the registered model via `model_adapter` and the shared provider. No runtime class path is needed.

| Field | Verified example |
|---|---|
| Source | First test pair from `padena_dataset_v1.0.0` |
| Tile ID | `sha256:8a72d0ac4119b8421cb20625aae18800fa3375b366b4bcad8dca17e28e8b5c2d` |
| Model | `padena_model` version `1.0.0`, architecture `small_unet_v1` |
| Input | 4 × 256 × 256, bands B2, B3, B4, B8 in that order |
| Encoding | `scaled_reflectance`, with normalisation handled by the model pipeline |
| Spatial reference | EPSG:32639, 10 m pixels |
| Output | 1 × 256 × 256 probability map reconstructed as float32 |

The client reads the GeoTIFF locally. The HTTP endpoint receives JSON. The mask stays local and provides reference labels.

## Interpret the comparison

For the example tile, the direct, engine and reconstructed API results agreed across all 65,536 pixels. Maximum and mean absolute differences were zero. Spatial metadata, provenance and binary predictions at threshold 0.5 matched.

The verifier checks shape and dtype, numerical closeness with `rtol=1e-5` and `atol=1e-7`, spatial metadata, provenance and binary predictions. For exact equality, also check `Exact numerical match: True` and `Different pixels: 0` in the report.

**Model quality requires separate evaluation.** On this tile, all 1,420 labelled pixels were positive. The remaining 64,116 pixels had ignore label 255. Neither of the two predicted positives at threshold 0.5 fell on a labelled pixel. Agreement between execution paths does not establish detection accuracy.

## Troubleshooting

- **Model not registered** — Check the model root and version in the server environment. Restart Uvicorn with `--env-file .env`.
- **Missing dataset** — Check the client dataset root and the test split files.
- **Unexpected prediction differences** — Compare the tile ID, band order, input encoding, weights hash and dataset manifest hash before changing tolerances.
- **Request failed** — Inspect `logs/geoai_platform.log`. If a trace ID is available, search for it with `Select-String -Path logs/geoai_platform.log -SimpleMatch "YOUR_TRACE_ID"`.
