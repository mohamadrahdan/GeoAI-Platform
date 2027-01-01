from __future__ import annotations
import numpy as np
import pytest
from core.models.contracts import (
    ModelInput,
    ModelOutput,
    SpatialMetadata,
)
from scripts.run_padena_api_inference import build_api_model_output
from scripts.run_padena_inference import validate_model_output


@pytest.fixture
def api_output_payload() -> dict:
    "Provide a representative API model output"
    return {
        "prediction": [
            [
                [0.10, 0.20],
                [0.80, 0.90],
            ]
        ],
        "spatial": {
            "crs": "EPSG:32639",
            "bbox": [561840.0, 3433430.0, 561860.0, 3433450.0],
            "resolution": 10.0,
        },
        "extra": {
            "prediction_type": "probability",
            "model_version": "1.0.0",
            "dataset_version": "padena_dataset_v1.0.0",
        },
    }


def test_build_api_model_output(api_output_payload: dict) -> None:
    "Verify reconstruction of the standardized model output"
    # Act
    result = build_api_model_output(api_output_payload)

    # Assert
    assert isinstance(result, ModelOutput)
    assert isinstance(result.prediction, np.ndarray)
    assert result.prediction.shape == (1, 2, 2)
    assert result.prediction.dtype == np.float32

    expected_prediction = np.array(
        [[[0.10, 0.20], [0.80, 0.90]]],
        dtype=np.float32,
    )

    np.testing.assert_array_equal(
        result.prediction,
        expected_prediction,
    )

    assert isinstance(result.spatial, SpatialMetadata)
    assert result.spatial.crs == "EPSG:32639"
    assert result.spatial.resolution == 10.0
    assert result.spatial.bbox == (
        561840.0,
        3433430.0,
        561860.0,
        3433450.0,
    )

    assert result.extra == api_output_payload["extra"]


def test_api_output_spatial_mismatch(api_output_payload: dict) -> None:
    "Reject predictions with inconsistent spatial metadata"
    # Arrange
    model_input = ModelInput(
        data=np.ones((4, 2, 2), dtype=np.float32),
        bands=["B2", "B3", "B4", "B8"],
        spatial=SpatialMetadata(
            crs="EPSG:32639",
            bbox=(561840.0, 3433430.0, 561860.0, 3433450.0),
            resolution=10.0,
        ),
    )

    api_output_payload["spatial"]["crs"] = "EPSG:4326"
    api_output = build_api_model_output(api_output_payload)

    # Act & Assert
    with pytest.raises(ValueError, match="Spatial metadata mismatch"):
        validate_model_output(api_output, model_input)
