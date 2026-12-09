"Padena landslide segmentation model adapter"
from pathlib import Path
import numpy as np
import torch
from core.models.base import BaseModel
from core.models.contracts import ModelInput, ModelOutput
from core.models.metadata import ModelMetadata, ModelVersion
from geoai_dataset_curation.model_artifacts import load_model_artifact
from geoai_dataset_curation.model_preprocessing import (
    BAND_ORDER,
    REFLECTANCE_SCALE,
    preprocess_image,
)


class PadenaModelAdapter(BaseModel):
    def __init__(
        self,
        model_root: Path,
        version: ModelVersion,
    ) -> None:

        self._model_root = model_root.resolve()
        self._model: torch.nn.Module | None = None
        self._artifact_provenance: dict[str, str] = {}

        metadata = ModelMetadata(
            name="padena_model",
            task="segmentation",
            framework="pytorch",
            version=version,
            schema_version="v1",
            artifact_uri=(
                self._model_root / "model.pt"
            ).as_uri(),
        )

        super().__init__(metadata=metadata)

    def on_load(self) -> None:
        model, metadata, weights_hash = load_model_artifact(self._model_root)
        expected_version = (f"padena_model_v{self.metadata.version}")

        if metadata.get("model_version") != expected_version:
            raise ValueError("Model version mismatch.")
        expected_preprocessing = {
            "band_order": list(BAND_ORDER),
            "scale_divisor": REFLECTANCE_SCALE,
            "clipping": False,
            "layout": "CHW",
        }

        if metadata.get("preprocessing") != expected_preprocessing:
            raise ValueError("Unsupported preprocessing contract.")
        expected_labels = {
            "negative": 0,
            "positive": 1,
            "ignore": 255,
        }

        if metadata.get("label_values") != expected_labels:
            raise ValueError("Unsupported label semantics.")

        # Validate required artifact provenance
        required_fields = (
            "model_version",
            "architecture",
            "dataset_version",
            "dataset_manifest_sha256",
            "pair_catalog_id",
        )

        for field in required_fields:
            value = metadata.get(field)

            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"Missing or invalid provenance field: {field}")

        # Store artifact provenance
        self._artifact_provenance = {
            "artifact_model_version": metadata["model_version"],
            "architecture": metadata["architecture"],
            "weights_sha256": weights_hash,
            "dataset_version": metadata["dataset_version"],
            "dataset_manifest_sha256": metadata["dataset_manifest_sha256"],
            "pair_catalog_id": metadata["pair_catalog_id"],
        }

        self._model = model

    def on_predict(self, x: ModelInput) -> ModelOutput:
        if self._model is None:
            raise RuntimeError("Model is not loaded.")
        
        # 1. Validate input encoding
        if (x.extra or {}).get("input_encoding") != "scaled_reflectance":
            raise ValueError("Expected unnormalized scaled reflectance input.")
        
        # 2. Normalize band names
        band_aliases = {
            "B02": "B2",
            "B03": "B3",
            "B04": "B4",
            "B08": "B8",
        }
        bands = tuple(
            band_aliases.get(band, band)
            for band in x.bands
        )
        if bands != BAND_ORDER:
            raise ValueError("Unexpected input band order.")
        
        # 3. Apply shared preprocessing
        processed = preprocess_image(x.data)
        if not np.isfinite(processed).all():
            raise ValueError("Non-finite preprocessed image.")
        image = torch.from_numpy(
            np.ascontiguousarray(processed)
        ).unsqueeze(0)

        # 4. Execute model inference
        with torch.inference_mode():
            logits = self._model(image)
            expected_shape = (1, 1, *processed.shape[1:])
            if tuple(logits.shape) != expected_shape:
                raise ValueError("Unexpected model output shape.")
            if not torch.isfinite(logits).all().item():
                raise ValueError("Non-finite model output.")
            probabilities = torch.sigmoid(logits)

        # 5. Convert output to platform contract
        prediction = probabilities[0].cpu().numpy()
        return ModelOutput(
            prediction=prediction,
            spatial=x.spatial,
            extra={
                "prediction_type": "probability",
                "model_version": str(self.metadata.version),
                **self._artifact_provenance,
            },
        )
    
    def on_release(self) -> None:
        self._model = None
        self._artifact_provenance = {}