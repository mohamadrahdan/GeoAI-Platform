"Tests for the Padena model adapter"

import hashlib
import json
from dataclasses import replace
import numpy as np
import pytest
import torch
from core.models.contracts import ModelInput, SpatialMetadata
from core.models.metadata import ModelVersion
from geoai_dataset_curation.baseline_model import SmallUNet
from plugins.model_adapter.padena_model import PadenaModelAdapter
from core.models.artifacts import LocalArtifactStore
from core.models.registry import ModelRegistry
from core.inference.providers import InMemoryModelProvider


@pytest.fixture
def model_artifact(tmp_path):
    model = SmallUNet(
        in_channels=4,
        base_channels=8,
        activation="leaky_relu",
    )
    model.eval()
    weights_path = tmp_path / "model.pt"
    torch.save(model.state_dict(), weights_path)
    weights_hash = hashlib.sha256(weights_path.read_bytes()).hexdigest()

    metadata = {
        "model_version": "padena_model_v1.0.0",
        "architecture": "small_unet_v1",
        "activation": "leaky_relu",
        "base_channels": 8,
        "in_channels": 4,
        "out_channels": 1,
        "weights_sha256": weights_hash,
        "dataset_version": "test_dataset_v1.0.0",
        "dataset_manifest_sha256": "a" * 64,
        "pair_catalog_id": "sha256:" + "b" * 64,
        "preprocessing": {
            "band_order": ["B2", "B3", "B4", "B8"],
            "scale_divisor": 10000.0,
            "clipping": False,
            "layout": "CHW",
        },
        "label_values": {
            "negative": 0,
            "positive": 1,
            "ignore": 255,
        },
    }

    (tmp_path / "model.json").write_text(
        json.dumps(metadata),
        encoding="utf-8",
    )
    return tmp_path, model, metadata


@pytest.fixture
def model_input():
    data = np.stack(
        [
            np.full((32, 32), value, dtype=np.uint16)
            for value in (1000, 2000, 3000, 4000)
        ]
    )
    return ModelInput(
        data=data,
        bands=["B02", "B03", "B04", "B08"],
        spatial=SpatialMetadata(
            crs="EPSG:32639",
            bbox=(500000, 3500000, 500320, 3500320),
            resolution=10.0,
        ),
        extra={"input_encoding": "scaled_reflectance"},
    )


def test_adapter_prediction(model_artifact, model_input):
    # Arrange
    model_root, reference_model, metadata = model_artifact
    adapter = PadenaModelAdapter(
        model_root=model_root,
        version=ModelVersion(1, 0, 0),
    )
    assert not adapter.is_loaded
    reference_input = torch.from_numpy(
        model_input.data.astype(np.float32) / 10000.0
    ).unsqueeze(0)
    with torch.inference_mode():
        expected = torch.sigmoid(reference_model(reference_input))[0].numpy()

    # Act
    actual = adapter.predict(model_input)

    # Assert
    assert adapter.is_loaded
    assert actual.prediction.shape == (1, 32, 32)
    assert actual.prediction.dtype == np.float32
    assert np.isfinite(actual.prediction).all()
    assert actual.prediction.min() >= 0.0
    assert actual.prediction.max() <= 1.0

    np.testing.assert_allclose(
        actual.prediction,
        expected,
        rtol=1e-5,
        atol=1e-8,
    )

    assert actual.spatial == model_input.spatial
    assert actual.extra == {
        "prediction_type": "probability",
        "model_version": "1.0.0",
        "artifact_model_version": metadata["model_version"],
        "architecture": metadata["architecture"],
        "weights_sha256": metadata["weights_sha256"],
        "dataset_version": metadata["dataset_version"],
        "dataset_manifest_sha256": metadata["dataset_manifest_sha256"],
        "pair_catalog_id": metadata["pair_catalog_id"],
    }

    adapter.release()
    assert not adapter.is_loaded


@pytest.mark.parametrize(
    "field,value,message",
    [
        (
            "bands",
            ["B03", "B02", "B04", "B08"],
            "Unexpected input band order",
        ),
        (
            "extra",
            None,
            "Expected unnormalized scaled reflectance",
        ),
        (
            "data",
            np.zeros((3, 32, 32), dtype=np.float32),
            "Expected 4 bands",
        ),
        (
            "data",
            np.full((4, 32, 32), np.nan),
            "Image values must be finite and numeric",
        ),
    ],
)
def test_adapter_invalid_input(
    model_artifact,
    model_input,
    field,
    value,
    message,
):
    model_root, _, _ = model_artifact

    adapter = PadenaModelAdapter(
        model_root=model_root,
        version=ModelVersion(1, 0, 0),
    )

    invalid_input = replace(
        model_input,
        **{field: value},
    )

    with pytest.raises(ValueError, match=message):
        adapter.predict(invalid_input)


@pytest.mark.parametrize(
    "field,value,message",
    [
        (
            "model_version",
            "padena_model_v2.0.0",
            "Model version mismatch",
        ),
        (
            "preprocessing",
            {},
            "Unsupported preprocessing contract",
        ),
        (
            "dataset_version",
            "",
            "Missing or invalid provenance field",
        ),
    ],
)
def test_adapter_invalid_metadata(
    model_artifact,
    field,
    value,
    message,
):
    model_root, _, metadata = model_artifact

    metadata[field] = value

    (model_root / "model.json").write_text(
        json.dumps(metadata),
        encoding="utf-8",
    )

    adapter = PadenaModelAdapter(
        model_root=model_root,
        version=ModelVersion(1, 0, 0),
    )

    with pytest.raises(ValueError, match=message):
        adapter.load()
    assert not adapter.is_loaded


def test_padena_registration_and_resolution(model_artifact, tmp_path):
    # Arrange
    model_root, _, _ = model_artifact
    store = LocalArtifactStore(root_dir=tmp_path / "artifacts")
    registry = ModelRegistry(artifact_store=store)
    provider = InMemoryModelProvider(registry=registry)

    adapter = PadenaModelAdapter(
        model_root=model_root,
        version=ModelVersion(1, 0, 0),
    )

    # Act
    provider.register(adapter)
    exact_version = registry.resolve_version("padena_model", "1.0.0")
    latest_version = registry.resolve_version("padena_model", "latest")
    resolved_model = provider.get("padena_model", str(exact_version))

    # Assert
    assert str(exact_version) == "1.0.0"
    assert str(latest_version) == "1.0.0"
    assert resolved_model is adapter
    assert not resolved_model.is_loaded
