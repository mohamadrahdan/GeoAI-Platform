from core.config import loader
from core.config.settings import get_settings


def test_padena_model_config_default(monkeypatch, tmp_path):
    # Arrange
    monkeypatch.delenv("PADENA_MODEL_ROOT", raising=False)
    monkeypatch.delenv("PADENA_MODEL_VERSION", raising=False)
    monkeypatch.setenv("DATA_ROOT", str(tmp_path))
    monkeypatch.setattr(loader, "settings", get_settings())

    # Act
    config = loader.load_config()

    # Assert
    assert config.padena_model_root is None
    assert config.padena_model_version == "1.0.0"


def test_padena_model_config_custom(monkeypatch, tmp_path):
    # Arrange
    model_root = tmp_path / "padena_model"
    monkeypatch.setenv("PADENA_MODEL_ROOT", str(model_root))
    monkeypatch.setenv("PADENA_MODEL_VERSION", "2.0.0")
    monkeypatch.setenv("DATA_ROOT", str(tmp_path))
    monkeypatch.setattr(loader, "settings", get_settings())

    # Act
    config = loader.load_config()

    # Assert
    assert config.padena_model_root == model_root.resolve()
    assert config.padena_model_version == "2.0.0"
    assert not model_root.exists()
