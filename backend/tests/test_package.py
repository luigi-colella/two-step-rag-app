"""The package and its service entry packages are importable."""

import importlib

import pytest


@pytest.mark.parametrize("service", ["api", "worker", "scheduler"])
def test_service_package_is_importable(service: str) -> None:
    module = importlib.import_module(f"base_langchain_rag.{service}")

    assert module.__doc__
