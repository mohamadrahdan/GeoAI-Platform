from __future__ import annotations
import os
from pathlib import Path
from time import perf_counter
import numpy as np
import requests
from dotenv import load_dotenv
import argparse
from core.models.contracts import ModelInput, ModelOutput, SpatialMetadata

API_URL = "http://127.0.0.1:8000"


def build_api_model_output(output: dict) -> ModelOutput:
    "Reconstruct a standardized ModelOutput from the API response"
    prediction = np.asarray(
        output["prediction"],
        dtype=np.float32,
    )

    spatial_raw = output["spatial"]

    spatial = SpatialMetadata(
        crs=spatial_raw["crs"],
        bbox=tuple(spatial_raw["bbox"]),
        resolution=float(spatial_raw["resolution"]),
    )

    return ModelOutput(
        prediction=prediction,
        spatial=spatial,
        extra=output["extra"],
    )


def verify_local_equivalence(
    model_input: ModelInput,
    api_output: ModelOutput,
    model_name: str,
    model_version: str,
) -> None:
    "Compare API predictions with direct local model inference"
    from core.services import get_container
    from scripts.run_padena_inference import (
        compare_inference_outputs,
        validate_model_output,
    )

    container = get_container()
    if container.config.padena_model_root is None:
        raise ValueError("PADENA_MODEL_ROOT is not configured.")

    version = container.registry.resolve_version(
        model_name,
        model_version,
    )

    model = container.model_provider.get(
        model_name,
        str(version),
    )
    print("\n--- Direct Local Model Verification ---")
    print("Model name:", model.metadata.name)
    print("Model version:", model.metadata.version)

    model.load()

    try:
        direct_output = model.predict(model_input)
        validate_model_output(
            direct_output,
            model_input,
        )

        print("\n--- Direct Model vs HTTP API ---")
        compare_inference_outputs(
            direct_output=direct_output,
            engine_output=api_output,
        )

    finally:
        model.release()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run Padena inference through the GeoAI API."
    )
    parser.add_argument(
        "--verify-local",
        action="store_true",
        help="Compare API predictions with direct local inference.",
    )
    args = parser.parse_args()

    # Load environment configuration before importing platform modules
    project_root = Path(__file__).resolve().parents[1]
    load_dotenv(project_root / ".env")

    from scripts.run_padena_inference import (
        build_inference_request,
        build_model_input,
        load_dataset_pair,
        read_raster_pair,
        validate_model_output,
    )

    # Load dataset configuration
    dataset_root_raw = os.getenv("PADENA_DATASET_ROOT")

    if not dataset_root_raw:
        raise RuntimeError("PADENA_DATASET_ROOT is not configured.")

    dataset_root = Path(dataset_root_raw).expanduser().resolve()

    model_name = "padena_model"
    model_version = os.getenv("PADENA_MODEL_VERSION", "1.0.0").strip()

    # Check API availability
    health_response = requests.get(
        f"{API_URL}/health",
        timeout=10,
    )
    health_response.raise_for_status()

    health = health_response.json()

    if health.get("status") != "ok" or not health.get("core_loaded"):
        raise RuntimeError(f"API is not ready: {health}")

    print("\n--- API Health ---")
    print("API URL:", API_URL)
    print("Status:", health["status"])
    print("Core loaded:", health["core_loaded"])

    # Load a real Padena image-mask pair
    image_path, mask_path = load_dataset_pair(
        dataset_root,
        split="test",
        index=0,
    )

    image, mask, spatial = read_raster_pair(
        image_path,
        mask_path,
    )

    # Build standardized model input
    model_input = build_model_input(
        image,
        spatial,
        dataset_root,
    )

    # Build the inference request
    inference_request = build_inference_request(
        model_input=model_input,
        model_name=model_name,
        model_version=model_version,
    )

    # Build the public API request body
    payload = {
        "request": inference_request.model_dump(
            mode="json",
            exclude_none=True,
        ),
        "timeout_seconds": 60,
    }

    print("\n--- API Inference Request ---")
    print("Model name:", model_name)
    print("Model version:", model_version)
    print("Input shape:", model_input.data.shape)
    print("Input bands:", model_input.bands)
    print("Input CRS:", model_input.spatial.crs)

    # Submit inference request via HTTP
    start = perf_counter()

    response = requests.post(
        f"{API_URL}/inference",
        json=payload,
        timeout=(10, 90),
    )

    elapsed_ms = (perf_counter() - start) * 1000

    print("\n--- HTTP Response ---")
    print("Status code:", response.status_code)
    print("Response size (bytes):", len(response.content))
    print(f"HTTP elapsed time: {elapsed_ms:.2f} ms")

    if response.status_code != 200:
        print("Error response:", response.text[:1000])
        raise RuntimeError("Padena API inference failed.")

    # Decode API response
    body = response.json()
    if body.get("status") != "ok":
        raise RuntimeError("Unexpected API response status.")

    result = body["result"]
    output = result["output"]

    print("\n--- API Inference Result ---")
    print("Plugin:", body.get("plugin"))
    print("Trace ID:", result["trace_id"])
    print("Model name:", result["model_name"])
    print("Model version:", result["version"])

    # Validate model identity
    if result["model_name"] != model_name:
        raise ValueError("Unexpected model name.")

    if result["version"] != model_version:
        raise ValueError("Unexpected model version.")

    # Display inference engine timings
    print("\n--- Engine Timings ---")

    for stage, duration in result["timings_ms"].items():
        print(f"{stage}: {duration:.4f} ms")

    # Reconstruct standardized model output
    api_output = build_api_model_output(output)

    # Validate the API output contract
    validate_model_output(api_output, model_input)

    prediction = api_output.prediction

    print("\n--- API Prediction Statistics ---")
    print("Shape:", prediction.shape)
    print("Dtype:", prediction.dtype)
    print("Min:", prediction.min())
    print("Max:", prediction.max())
    print("Mean:", prediction.mean())
    print("Std:", prediction.std())

    print("\n--- Spatial Metadata ---")
    print(output["spatial"])

    print("\n--- Model Provenance ---")
    print(output["extra"])

    # Optionally verify numerical equivalence
    if args.verify_local:
        verify_local_equivalence(
            model_input=model_input,
            api_output=api_output,
            model_name=model_name,
            model_version=model_version,
        )

    print("\nPadena API inference completed successfully.")


if __name__ == "__main__":
    main()
