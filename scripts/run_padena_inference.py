"Run reproducible inference using the Padena model"

from __future__ import annotations
import json
import os
from pathlib import Path
from typing import TYPE_CHECKING
import matplotlib.pyplot as plt
import numpy as np
import rasterio
from dotenv import load_dotenv
from matplotlib.colors import BoundaryNorm, ListedColormap
from matplotlib.patches import Patch
from core.models.contracts import ModelInput, ModelOutput, SpatialMetadata
from geoai_dataset_curation.model_preprocessing import BAND_ORDER

if TYPE_CHECKING:
    from core.inference.schemas import InferenceRequest, InferenceResponse


def load_dataset_pair(
    dataset_root: Path,
    split: str = "test",
    index: int = 0,
) -> tuple[Path, Path]:
    "Load an image-mask pair from a dataset split"
    split_path = dataset_root / "splits" / f"{split}.json"
    with split_path.open(encoding="utf-8") as file:
        catalog = json.load(file)

    pairs = catalog["pairs"]

    if not 0 <= index < len(pairs):
        raise IndexError("Dataset index out of range.")

    pair = pairs[index]

    image_path = dataset_root / pair["image_path"]
    mask_path = dataset_root / pair["mask_path"]

    for path in (image_path, mask_path):
        if not path.is_file():
            raise FileNotFoundError(f"Missing dataset file: {path}")

    print("Dataset split:", split)
    print("Total pairs:", len(pairs))
    print("Label class:", pair["label_class"])
    print("Tile ID:", pair["tile_id"])

    return image_path, mask_path


def read_raster_pair(
    image_path: Path,
    mask_path: Path,
) -> tuple[np.ndarray, np.ndarray, dict]:
    "Read raster data and validate spatial alignment"
    with rasterio.open(image_path) as src:
        image = src.read()

        spatial = {
            "crs": src.crs,
            "bounds": src.bounds,
            "resolution": src.res,
            "transform": src.transform,
            "bands": src.descriptions,
            "nodata": src.nodata,
        }

    with rasterio.open(mask_path) as src:
        if src.count != 1:
            raise ValueError("Expected a single-band mask.")

        mask = src.read(1)

        if spatial["crs"] is None or spatial["crs"] != src.crs:
            raise ValueError("Invalid or mismatched CRS.")

        if spatial["transform"] != src.transform:
            raise ValueError("Transform mismatch.")

        if image.shape[1:] != mask.shape:
            raise ValueError("Image and mask dimensions mismatch.")

    return image, mask, spatial


def inspect_raster_pair(
    image: np.ndarray,
    mask: np.ndarray,
    spatial: dict,
) -> None:
    "Display image and mask diagnostics"
    print("\n--- Image Information ---")
    print("Shape:", image.shape)
    print("Dtype:", image.dtype)
    print("CRS:", spatial["crs"])
    print("Bounds:", spatial["bounds"])
    print("Resolution:", spatial["resolution"])
    print("Bands:", spatial["bands"])
    print("NoData:", spatial["nodata"])
    print("Min:", image.min())
    print("Max:", image.max())

    print("\n--- Mask Information ---")
    print("Shape:", mask.shape)
    print("Dtype:", mask.dtype)

    values, counts = np.unique(mask, return_counts=True)

    for value, count in zip(values, counts):
        print(f"Label {value}: {count} pixels")

    print("\nSpatial alignment verified.")


def build_model_input(
    image: np.ndarray,
    spatial: dict,
    dataset_root: Path,
) -> ModelInput:
    "Build a standardized model input for the Padena dataset"
    # Validate image dimensions
    if image.ndim != 3 or image.shape[0] != len(BAND_ORDER):
        raise ValueError("Expected a four-band CHW image.")

    # Validate pixel values
    if not np.isfinite(image).all():
        raise ValueError("Image contains non-finite values.")

    # Validate spatial resolution
    resolution_x, resolution_y = spatial["resolution"]
    if resolution_x <= 0 or not np.isclose(resolution_x, resolution_y):
        raise ValueError("Expected square pixels.")

    # Validate the dataset identity
    manifest_path = dataset_root / "manifest.json"
    with manifest_path.open(encoding="utf-8") as file:
        manifest = json.load(file)

    if manifest["dataset_version"] != "padena_dataset_v1.0.0":
        raise ValueError("Unsupported Padena dataset version.")

    # Validate available band descriptions
    bands = spatial["bands"]

    if all(band is None for band in bands):
        bands = BAND_ORDER
    elif tuple(bands) != BAND_ORDER:
        raise ValueError("Unexpected band order.")

    # Build spatial metadata
    spatial_metadata = SpatialMetadata(
        crs=spatial["crs"].to_string(),
        bbox=tuple(spatial["bounds"]),
        resolution=float(resolution_x),
    )

    # Build standardized model input
    return ModelInput(
        data=image,
        bands=list(bands),
        spatial=spatial_metadata,
        extra={
            "input_encoding": "scaled_reflectance",
        },
    )


def build_inference_request(
    model_input: ModelInput,
    model_name: str,
    model_version: str,
) -> InferenceRequest:
    "Build an inference request from a standardized model input"
    from core.inference.schemas import InferenceRequest, VersionSpec

    return InferenceRequest(
        model_name=model_name,
        version=VersionSpec(
            strategy="exact",
            value=model_version,
        ),
        input_payload={
            "data": model_input.data.tolist(),
            "bands": model_input.bands,
            "spatial": {
                "crs": model_input.spatial.crs,
                "bbox": list(model_input.spatial.bbox),
                "resolution": model_input.spatial.resolution,
            },
            "extra": model_input.extra,
        },
        parameters={},
        tags={
            "source": "padena-integration",
        },
    )


def validate_model_output(
    model_output: ModelOutput,
    model_input: ModelInput,
) -> None:
    "Validate the model output contract"
    prediction = model_output.prediction

    expected_shape = (1, *model_input.data.shape[1:])

    if prediction.shape != expected_shape:
        raise ValueError("Unexpected prediction shape.")
    if not np.isfinite(prediction).all():
        raise ValueError("Prediction contains non-finite values.")
    if prediction.min() < 0.0 or prediction.max() > 1.0:
        raise ValueError("Prediction outside probability range.")
    if model_output.spatial != model_input.spatial:
        raise ValueError("Spatial metadata mismatch.")

    print("\nModel output validation passed.")


def inspect_model_output(
    model_output: ModelOutput,
    mask: np.ndarray,
) -> None:
    "Display prediction statistics and reference label counts"
    prediction = model_output.prediction[0]
    print("\n--- Model Output ---")
    print("Output type:", type(model_output))
    print("Shape:", model_output.prediction.shape)
    print("Dtype:", prediction.dtype)
    print("\n--- Probability Statistics ---")
    print("Min:", prediction.min())
    print("Max:", prediction.max())
    print("Mean:", prediction.mean())
    print("Std:", prediction.std())
    print("\n--- Threshold Analysis ---")

    threshold = 0.5
    predicted_positive = prediction >= threshold
    valid_pixels = mask != 255

    print("Threshold:", threshold)
    print("Total pixels:", prediction.size)
    print("Valid pixels:", np.count_nonzero(valid_pixels))
    print("Ignored pixels:", np.count_nonzero(~valid_pixels))
    print("Ground truth positive:", np.count_nonzero(mask == 1))
    print(
        "Predicted positive (all):",
        np.count_nonzero(predicted_positive),
    )
    print(
        "Predicted positive (valid):",
        np.count_nonzero(predicted_positive & valid_pixels),
    )
    print("\n--- Model Provenance ---")
    print(model_output.extra)


def inspect_inference_response(
    response: InferenceResponse,
) -> None:
    "Display inference engine execution details"
    print("\n--- Inference Engine Response ---")
    print("Trace ID:", response.trace_id)
    print("Model name:", response.model_name)
    print("Model version:", response.version)
    print("Output type:", type(response.output))
    print("Tags:", response.tags)

    print("\n--- Execution Timings ---")

    for stage, duration in response.timings_ms.items():
        print(f"{stage}: {duration:.4f} ms")

    print("\n--- Trace Events ---")

    for event in response.events:
        print(
            f"Stage: {event.name} | "
            f"Success: {bool(event.ok)} | "
            f"Duration: {event.ms:.4f} ms"
        )


def compare_inference_outputs(
    direct_output: ModelOutput,
    engine_output: ModelOutput,
) -> None:
    "Verify numerical equivalence between both inference paths"
    direct = direct_output.prediction
    engine = engine_output.prediction

    # Validate output structure
    if direct.shape != engine.shape:
        raise ValueError("Prediction shape mismatch.")
    if direct.dtype != engine.dtype:
        raise ValueError("Prediction dtype mismatch.")

    # Calculate numerical differences
    difference = np.abs(direct - engine)
    exact_match = np.array_equal(direct, engine)
    numerical_match = np.allclose(
        direct,
        engine,
        rtol=1e-5,
        atol=1e-7,
    )

    spatial_match = direct_output.spatial == engine_output.spatial
    provenance_match = direct_output.extra == engine_output.extra
    binary_match = np.array_equal(
        direct >= 0.5,
        engine >= 0.5,
    )

    print("\n--- Inference Equivalence Report ---")
    print("Total pixels:", direct.size)
    print("Exact numerical match:", exact_match)
    print("Numerically close:", numerical_match)
    print("Maximum absolute difference:", difference.max())
    print("Mean absolute difference:", difference.mean())
    print("Different pixels:", np.count_nonzero(difference))
    print("Spatial metadata match:", spatial_match)
    print("Provenance match:", provenance_match)
    print("Binary prediction match:", binary_match)

    if not numerical_match:
        raise ValueError("Numerical equivalence check failed.")
    if not spatial_match:
        raise ValueError("Spatial equivalence check failed.")
    if not provenance_match:
        raise ValueError("Provenance equivalence check failed.")
    if not binary_match:
        raise ValueError("Binary prediction mismatch.")

    print("\nInference equivalence verification passed.")


def visualize_inference(
    image: np.ndarray,
    mask: np.ndarray,
    model_output: ModelOutput,
    output_dir: Path,
    tile_id: str,
) -> None:
    "Visualize and save Padena inference results"
    output_dir.mkdir(parents=True, exist_ok=True)

    # Create natural-color RGB composite
    rgb = image[[2, 1, 0]].transpose(1, 2, 0)

    # Percentile stretch for visualization only
    low, high = np.percentile(rgb, [2, 98], axis=(0, 1))
    rgb = np.clip(
        (rgb - low) / np.maximum(high - low, 1e-8),
        0,
        1,
    )

    prediction = model_output.prediction[0]
    binary = prediction >= 0.5

    # Reference mask colors
    mask_cmap = ListedColormap(["#202020", "#ef4444", "#d1d5db"])
    mask_norm = BoundaryNorm(
        [-0.5, 0.5, 1.5, 255.5],
        mask_cmap.N,
    )

    fig, axes = plt.subplots(
        2,
        2,
        figsize=(12, 10),
        constrained_layout=True,
    )

    fig.suptitle(
        "Padena Landslide Segmentation",
        fontsize=17,
        fontweight="bold",
    )

    # 1. Satellite image
    axes[0, 0].imshow(rgb)
    axes[0, 0].set_title("Sentinel-2 RGB")

    # 2. Ground truth
    axes[0, 1].imshow(
        mask,
        cmap=mask_cmap,
        norm=mask_norm,
        interpolation="nearest",
    )
    axes[0, 1].set_title("Ground Truth")

    axes[0, 1].legend(
        handles=[
            Patch(color="#202020", label="Negative"),
            Patch(color="#ef4444", label="Landslide"),
            Patch(color="#d1d5db", label="Ignore"),
        ],
        loc="lower right",
        fontsize=8,
    )

    # 3. Probability map
    probability_map = axes[1, 0].imshow(
        prediction,
        cmap="inferno",
        vmin=0,
        vmax=1,
        interpolation="nearest",
    )

    axes[1, 0].set_title("Predicted Probability")
    fig.colorbar(
        probability_map,
        ax=axes[1, 0],
        label="Landslide Probability",
        shrink=0.8,
    )

    # 4. Binary prediction
    axes[1, 1].imshow(
        binary,
        cmap="gray",
        vmin=0,
        vmax=1,
        interpolation="nearest",
    )
    axes[1, 1].set_title(f"Binary Prediction (threshold=0.5, n={binary.sum()})")

    for ax in axes.flat:
        ax.axis("off")
    output_path = output_dir / f"{tile_id}_inference.png"
    fig.savefig(
        output_path,
        dpi=200,
        bbox_inches="tight",
    )
    plt.close(fig)

    print("\nVisualization saved:", output_path)


def main() -> None:
    # Load local environment configuration
    project_root = Path(__file__).resolve().parents[1]
    load_dotenv(project_root / ".env")

    # Import configuration-dependent modules after loading .env
    from core.services import get_container
    from core.inference.engine import InferenceContext, InferenceEngine

    container = get_container()

    # Validate model configuration
    if container.config.padena_model_root is None:
        raise ValueError("PADENA_MODEL_ROOT is not configured.")

    # Validate dataset configuration
    dataset_root_raw = os.getenv("PADENA_DATASET_ROOT")

    if not dataset_root_raw or not dataset_root_raw.strip():
        raise ValueError("PADENA_DATASET_ROOT is not configured.")

    dataset_root = Path(dataset_root_raw).expanduser().resolve()

    if not dataset_root.is_dir():
        raise FileNotFoundError(f"Dataset not found: {dataset_root}")

    # Resolve the registered model version
    model_name = "padena_model"

    version = container.registry.resolve_version(
        model_name,
        container.config.padena_model_version,
    )

    # Retrieve and load the model
    model = container.model_provider.get(model_name, str(version))

    print("Model name:", model.metadata.name)
    print("Model version:", model.metadata.version)
    print("Dataset root:", dataset_root)
    print("Loaded before:", model.is_loaded)

    model.load()
    try:
        print("Loaded after:", model.is_loaded)
        print("Model loading completed successfully.")

        image_path, mask_path = load_dataset_pair(dataset_root)
        image, mask, spatial = read_raster_pair(image_path, mask_path)

        inspect_raster_pair(image, mask, spatial)
        model_input = build_model_input(image, spatial, dataset_root)

        print("\n--- Model Input ---")
        print("Input type:", type(model_input))
        print("Data shape:", model_input.data.shape)
        print("Data dtype:", model_input.data.dtype)
        print("Bands:", model_input.bands)
        print("CRS:", model_input.spatial.crs)
        print("BBox:", model_input.spatial.bbox)
        print("Resolution:", model_input.spatial.resolution)
        print("Extra:", model_input.extra)

        # Execute real model inference
        model_output = model.predict(model_input)

        # Validate output contract
        validate_model_output(model_output, model_input)

        # Inspect prediction statistics
        inspect_model_output(model_output, mask)

        # Build the inference engine context
        context = InferenceContext(
            registry=container.registry,
            model_provider=container.model_provider,
            data_manager=container.data_manager,
            logger=container.logger,
        )

        # Initialize the inference engine
        engine = InferenceEngine(context)

        # Build the standardized inference request
        request = build_inference_request(
            model_input=model_input,
            model_name=model_name,
            model_version=str(version),
        )

        # Execute inference through the platform engine
        response = engine.execute(request)

        # Inspect execution details
        inspect_inference_response(response)

        # Validate the resolved model identity
        if response.model_name != model_name:
            raise ValueError("Unexpected model name.")

        if response.version != str(version):
            raise ValueError("Unexpected model version.")

        # Validate the engine output
        engine_output = response.output

        validate_model_output(engine_output, model_input)

        print("\n--- Engine Prediction Results ---")
        inspect_model_output(engine_output, mask)

        # Verify equivalence between both inference paths
        compare_inference_outputs(
            direct_output=model_output,
            engine_output=engine_output,
        )

        # Visualize and save inference results
        output_dir = project_root / "artifacts" / "inference"
        visualize_inference(
            image=image,
            mask=mask,
            # model_output=model_output,
            model_output=engine_output,
            output_dir=output_dir,
            tile_id=image_path.stem,
        )

    finally:
        model.release()


if __name__ == "__main__":
    main()
