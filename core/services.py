from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from core.config.loader import AppConfig, load_config
from core.logging.logger import get_logger, Logger
from core.plugins.registry import PluginRegistry
from core.plugins.discovery import discover_plugins
from core.data_manager.local_fs import LocalFileSystemDataManager
from core.data_manager.cache import SimpleCache
from core.data_manager.base import BaseDataManager
from core.llm.engine import BaseLLMEngine, NullLLMEngine
from core.models.registry import ModelRegistry
from core.models.artifacts import LocalArtifactStore
from core.models.metadata import ModelVersion
from core.inference.providers import BaseModelProvider, InMemoryModelProvider


def register_configured_models(
    config: AppConfig,
    model_provider: BaseModelProvider,
) -> None:
    if config.padena_model_root is None:
        return

    model_root = config.padena_model_root

    for filename in ("model.pt", "model.json"):
        if not (model_root / filename).is_file():
            raise FileNotFoundError(f"Missing model artifact: {model_root / filename}")

    parts = config.padena_model_version.split(".")

    if len(parts) != 3 or not all(
        part.isascii() and part.isdecimal() for part in parts
    ):
        raise ValueError("Invalid Padena model version.")

    version = ModelVersion(
        major=int(parts[0]),
        minor=int(parts[1]),
        patch=int(parts[2]),
    )
    if str(version) != config.padena_model_version:
        raise ValueError("Invalid Padena model version.")

    from plugins.model_adapter.padena_model import PadenaModelAdapter

    adapter = PadenaModelAdapter(
        model_root=model_root,
        version=version,
    )

    # registry.register_model(adapter.metadata)
    # registry.add_version(adapter.metadata.name, version)
    model_provider.register(adapter)


@dataclass
class ServiceContainer:
    """
    A lightweight dependency container for core services.
    - Keeps initialization in one place
    - Makes testing easier (swap services)
    - Avoids circular imports across core/backends
    """

    config: AppConfig
    logger: Logger
    # Placeholders for Phase 2+ components
    data_manager: BaseDataManager
    cache: SimpleCache
    # llm_engin: Optional[object] = None
    llm_engine: BaseLLMEngine
    registry: ModelRegistry  # model registry
    model_provider: BaseModelProvider
    plugin_registry: Optional[PluginRegistry] = None

    @classmethod
    def build(cls) -> "ServiceContainer":
        config = load_config()
        logger = get_logger(config)
        llm_engine = NullLLMEngine()
        # Plugin registry (rename to avoid confusion)
        plugin_registry = PluginRegistry()
        discover_plugins("plugins", plugin_registry)

        data_manager = LocalFileSystemDataManager(config.data_root)
        cache = SimpleCache()

        # Model registry
        artifact_store = LocalArtifactStore(root_dir=Path("artifacts"))
        model_registry = ModelRegistry(artifact_store=artifact_store)
        model_provider = InMemoryModelProvider(registry=model_registry)

        register_configured_models(config, model_provider)

        logger.info("ServiceContainer initialized.")
        logger.info("Plugins discovered: %s", plugin_registry.list())
        logger.info("DataManager initialized at %s", config.data_root)

        return cls(
            model_provider=model_provider,
            config=config,
            logger=logger,
            plugin_registry=plugin_registry,
            data_manager=data_manager,
            cache=cache,
            llm_engine=llm_engine,
            registry=model_registry,
        )


# singleton_style accessor
_container: Optional[ServiceContainer] = None


def get_container() -> ServiceContainer:
    """
    Returns a global singleton container.
    In production you can switch to more advanced DI later.
    """
    global _container
    if _container is None:
        _container = ServiceContainer.build()
    return _container
