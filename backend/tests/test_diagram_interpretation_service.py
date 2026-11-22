import logging
from types import SimpleNamespace

import pytest
from google.genai.errors import APIError

from app.core.config import settings
from app.services.diagram_interpretation_service import (
    DiagramInterpretationError,
    DiagramInterpretationService,
)
from app.services.document_ingestion import ExtractedImage


class FakeModels:
    def generate_content(self, model, contents):
        return SimpleNamespace(
            text="El diagrama muestra un cliente conectado a una API."
        )


class FakeClient:
    def __init__(self):
        self.models = FakeModels()


def test_interprets_diagram_and_preserves_origin():
    image = ExtractedImage(
        data=b"fake-image-data",
        name="diagram.png",
        page_number=3,
        image_index=2,
        mime_type="image/png",
    )
    service = DiagramInterpretationService(
        model_name="fake-multimodal-model",
        client=FakeClient(),
    )

    result = service.interpret(image)

    assert "cliente conectado a una API" in result.description
    assert result.page_number == 3
    assert result.image_index == 2
    assert result.image_name == "diagram.png"


def test_configures_multimodal_client_timeout_in_milliseconds(monkeypatch):
    observed = {}
    fake_client = FakeClient()

    def client_factory(*, api_key, http_options):
        observed["api_key"] = api_key
        observed["timeout"] = http_options.timeout
        return fake_client

    monkeypatch.setattr(
        "app.services.diagram_interpretation_service.genai.Client",
        client_factory,
    )
    monkeypatch.setattr(settings, "GEMINI_TIMEOUT_SECONDS", 12.5)

    service = DiagramInterpretationService(api_key="test-key")

    assert service.client is fake_client
    assert observed == {"api_key": "test-key", "timeout": 12_500}


LOGGER_NAME = "app.services.diagram_interpretation_service"


def _image() -> ExtractedImage:
    return ExtractedImage(
        data=b"fake-image-data",
        name="diagram.png",
        page_number=3,
        image_index=2,
        mime_type="image/png",
    )


def _api_error(code: int, status: str) -> APIError:
    return APIError(code, {"error": {"status": status, "message": "fallo simulado"}})


class ScriptedModels:
    """Responde según el modelo pedido: devuelve un texto o lanza la excepción."""

    def __init__(self, outcomes):
        self.outcomes = outcomes
        self.calls = []

    def generate_content(self, model, contents):
        self.calls.append(model)
        outcome = self.outcomes[model]
        if isinstance(outcome, Exception):
            raise outcome
        return SimpleNamespace(text=outcome)


class ScriptedClient:
    def __init__(self, outcomes):
        self.models = ScriptedModels(outcomes)


def _service(outcomes, fallback="respaldo"):
    client = ScriptedClient(outcomes)
    service = DiagramInterpretationService(
        model_name="principal",
        client=client,
        fallback_model_name=fallback,
    )
    return service, client.models


@pytest.mark.parametrize(
    ("code", "status"),
    [(429, "RESOURCE_EXHAUSTED"), (503, "UNAVAILABLE")],
)
def test_uses_fallback_model_on_quota_or_unavailability(caplog, code, status):
    service, models = _service(
        {
            "principal": _api_error(code, status),
            "respaldo": "Un cliente que llama a una API.",
        }
    )

    with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
        result = service.interpret(_image())

    assert result.description == "Un cliente que llama a una API."
    assert (result.page_number, result.image_index, result.image_name) == (
        3,
        2,
        "diagram.png",
    )
    assert models.calls == ["principal", "respaldo"]
    assert f"principal=principal respaldo=respaldo motivo={code}/{status}" in caplog.text
    assert "fallo simulado" not in caplog.text


def test_does_not_call_fallback_when_primary_answers():
    service, models = _service(
        {"principal": "Descripción principal.", "respaldo": "No debe usarse."}
    )

    result = service.interpret(_image())

    assert result.description == "Descripción principal."
    assert models.calls == ["principal"]


@pytest.mark.parametrize(
    "error",
    [
        _api_error(400, "INVALID_ARGUMENT"),
        _api_error(401, "UNAUTHENTICATED"),
        TimeoutError("timeout"),
    ],
)
def test_other_errors_do_not_use_fallback(error):
    service, models = _service({"principal": error, "respaldo": "No debe usarse."})

    with pytest.raises(DiagramInterpretationError):
        service.interpret(_image())

    assert models.calls == ["principal"]


def test_without_fallback_configured_keeps_the_error():
    service, models = _service(
        {"principal": _api_error(429, "RESOURCE_EXHAUSTED")}, fallback=""
    )

    with pytest.raises(DiagramInterpretationError):
        service.interpret(_image())

    assert models.calls == ["principal"]


def test_reports_interpretation_error_when_fallback_also_fails():
    service, models = _service(
        {
            "principal": _api_error(429, "RESOURCE_EXHAUSTED"),
            "respaldo": _api_error(503, "UNAVAILABLE"),
        }
    )

    with pytest.raises(
        DiagramInterpretationError, match="No se pudo interpretar el diagrama"
    ):
        service.interpret(_image())

    assert models.calls == ["principal", "respaldo"]


def test_empty_description_from_fallback_is_an_error():
    service, models = _service(
        {"principal": _api_error(503, "UNAVAILABLE"), "respaldo": "   "}
    )

    with pytest.raises(DiagramInterpretationError, match="no devolvió una descripción"):
        service.interpret(_image())

    assert models.calls == ["principal", "respaldo"]


def test_fallback_equal_to_primary_is_ignored_with_a_warning(caplog):
    with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
        service, models = _service(
            {"principal": _api_error(429, "RESOURCE_EXHAUSTED")}, fallback="principal"
        )

    assert service.fallback_model_name == ""
    assert "coincide con el principal" in caplog.text
    with pytest.raises(DiagramInterpretationError):
        service.interpret(_image())
    assert models.calls == ["principal"]


def test_fallback_defaults_to_configuration_and_can_be_disabled(monkeypatch):
    monkeypatch.setattr(settings, "GEMINI_FALLBACK_MODEL_NAME", "respaldo-config")

    configured = DiagramInterpretationService(
        model_name="principal", client=FakeClient()
    )
    disabled = DiagramInterpretationService(
        model_name="principal", client=FakeClient(), fallback_model_name=""
    )

    assert configured.fallback_model_name == "respaldo-config"
    assert disabled.fallback_model_name == ""
