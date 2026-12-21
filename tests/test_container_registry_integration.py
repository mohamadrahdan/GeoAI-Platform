from pathlib import Path
from core.services import ServiceContainer
from core.models.artifacts import LocalArtifactStore
import pytest
from core.config.loader import AppConfig
from core.models.metadata import ModelVersion


def test_registry_uses_local_artifact_store_root(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    container = ServiceContainer.build()

    store = container.registry.artifact_store

    assert isinstance(store, LocalArtifactStore)
    assert store.root_dir.name == "artifacts"
    assert store.root_dir == Path(tmp_path) / "artifacts"


def test_container_registers_configured_padena(tmp_path, monkeypatch):
    # Arrange
    monkeypatch.chdir(tmp_path)
    model_root = tmp_path / "padena"
    model_root.mkdir()
    (model_root / "model.pt").touch()
    (model_root / "model.json").touch()

    config = AppConfig(
        env="testing",
        data_root=tmp_path,
        log_level="INFO",
        padena_model_root=model_root,
        padena_model_version="1.0.0",
    )
    monkeypatch.setattr("core.services.load_config", lambda: config)

    # Act
    container = ServiceContainer.build()

    # Assert
    assert container.registry.resolve_version("padena_model", "1.0.0") == ModelVersion(
        1, 0, 0
    )

    assert container.registry.resolve_version("padena_model", "latest") == ModelVersion(
        1, 0, 0
    )


def test_container_rejects_missing_padena_artifact(tmp_path, monkeypatch):
    # Arrange
    monkeypatch.chdir(tmp_path)

    config = AppConfig(
        env="testing",
        data_root=tmp_path,
        log_level="INFO",
        padena_model_root=tmp_path / "missing_model",
        padena_model_version="1.0.0",
    )
    monkeypatch.setattr("core.services.load_config", lambda: config)

    # Act & Assert
    with pytest.raises(FileNotFoundError, match="Missing model artifact"):
        ServiceContainer.build()


@pytest.mark.parametrize(
    "invalid_version",
    ["1.0", "latest", "1.x.0", "01.0.0"],
)
def test_container_rejects_invalid_padena_version(
    tmp_path,
    monkeypatch,
    invalid_version,
):
    # Arrange
    monkeypatch.chdir(tmp_path)

    model_root = tmp_path / "padena"
    model_root.mkdir()

    (model_root / "model.pt").touch()
    (model_root / "model.json").touch()

    config = AppConfig(
        env="testing",
        data_root=tmp_path,
        log_level="INFO",
        padena_model_root=model_root,
        padena_model_version=invalid_version,
    )

    monkeypatch.setattr("core.services.load_config", lambda: config)

    # Act & Assert
    with pytest.raises(ValueError, match="Invalid Padena model version"):
        ServiceContainer.build()
