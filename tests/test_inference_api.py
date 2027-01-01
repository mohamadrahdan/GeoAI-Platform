from __future__ import annotations
from types import SimpleNamespace
from unittest.mock import MagicMock
import httpx
import numpy as np
import pytest
from fastapi import FastAPI
from backend.api.inference import router
from core.models.contracts import ModelOutput, SpatialMetadata


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def api_app():
    "Create an isolated FastAPI application for inference tests"
    app = FastAPI()
    app.state.container = SimpleNamespace(
        plugin_registry=MagicMock(),
        logger=MagicMock(),
    )

    app.include_router(router)

    return app


@pytest.mark.anyio
async def test_inference_api_success(api_app, monkeypatch):
    "Verify successful inference and JSON serialization"
    # Arrange
    spatial = SpatialMetadata(
        crs="EPSG:32639",
        bbox=(561840.0, 3433430.0, 561860.0, 3433450.0),
        resolution=10.0,
    )

    model_output = ModelOutput(
        prediction=np.array(
            [[[0.25, 0.50], [0.75, 1.0]]],
            dtype=np.float32,
        ),
        spatial=spatial,
        extra={"prediction_type": "probability"},
    )
    executor = MagicMock()
    executor.run_with_timeout.return_value = {
        "model_name": "padena_model",
        "version": "1.0.0",
        "trace_id": "test-trace-001",
        "output": model_output,
    }

    monkeypatch.setattr(
        "backend.api.inference.PluginExecutor",
        MagicMock(return_value=executor),
    )

    payload = {
        "request": {
            "model_name": "padena_model",
            "version": {
                "strategy": "exact",
                "value": "1.0.0",
            },
            "input_payload": {
                "data": np.ones((4, 2, 2)).tolist(),
                "bands": ["B2", "B3", "B4", "B8"],
                "spatial": {
                    "crs": spatial.crs,
                    "bbox": list(spatial.bbox),
                    "resolution": spatial.resolution,
                },
                "extra": {
                    "input_encoding": "scaled_reflectance",
                },
            },
        },
        "timeout_seconds": 60,
    }

    # Act
    transport = httpx.ASGITransport(app=api_app)

    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://test",
    ) as client:
        response = await client.post("/inference", json=payload)

    # Assert
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["plugin"] == "model_adapter"
    result = body["result"]
    assert result["model_name"] == "padena_model"
    assert result["version"] == "1.0.0"
    assert result["trace_id"] == "test-trace-001"

    output = result["output"]

    assert output["prediction"] == model_output.prediction.tolist()
    assert output["spatial"]["crs"] == spatial.crs
    assert output["spatial"]["bbox"] == list(spatial.bbox)
    assert output["spatial"]["resolution"] == 10.0
    assert output["extra"] == model_output.extra
    executor.run_with_timeout.assert_called_once()
    kwargs = executor.run_with_timeout.call_args.kwargs
    assert kwargs["plugin_name"] == "model_adapter"
    assert kwargs["timeout_seconds"] == 60
    assert kwargs["payload"]["request"]["model_name"] == "padena_model"


@pytest.mark.anyio
async def test_inference_api_invalid_request(api_app, monkeypatch):
    "Reject an inference request without a model name"
    # Arrange
    executor_class = MagicMock()

    monkeypatch.setattr(
        "backend.api.inference.PluginExecutor",
        executor_class,
    )

    payload = {
        "request": {
            "input_payload": {},
        }
    }

    # Act
    transport = httpx.ASGITransport(app=api_app)

    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://test",
    ) as client:
        response = await client.post("/inference", json=payload)

    # Assert
    assert response.status_code == 422
    errors = response.json()["detail"]
    assert any(error["loc"] == ["body", "request", "model_name"] for error in errors)

    executor_class.assert_not_called()
