"""Interpretación multimodal de diagramas técnicos extraídos de documentos."""

import logging
from dataclasses import dataclass
from typing import Any

from google import genai
from google.genai import types
from google.genai.errors import APIError

from app.core.config import settings
from app.services.document_ingestion import ExtractedImage

logger = logging.getLogger(__name__)

_DIAGRAM_PROMPT = (
    "Describe este diagrama técnico de forma precisa. "
    "Identifica componentes, relaciones, etiquetas, flujo y "
    "cualquier información técnica relevante. Devuelve "
    "únicamente la descripción del diagrama."
)


class DiagramInterpretationError(Exception):
    """Error al interpretar una imagen mediante el modelo multimodal."""


@dataclass(frozen=True)
class InterpretedDiagram:
    """Descripción textual de un diagrama y su posición de origen."""

    description: str
    page_number: int
    image_index: int
    image_name: str


class DiagramInterpretationService:
    """Convierte imágenes extraídas de documentos en descripciones textuales."""

    def __init__(
        self,
        api_key: str | None = None,
        model_name: str | None = None,
        client: Any | None = None,
        fallback_model_name: str | None = None,
    ) -> None:
        self.model_name = model_name or settings.GEMINI_MODEL_NAME
        self.fallback_model_name = self._resolve_fallback(fallback_model_name)
        if client is not None:
            self.client = client
            return

        key = settings.GEMINI_API_KEY if api_key is None else api_key
        self.client = (
            genai.Client(
                api_key=key,
                http_options=types.HttpOptions(
                    timeout=max(1, round(settings.GEMINI_TIMEOUT_SECONDS * 1000)),
                ),
            )
            if key
            else None
        )

    def interpret(self, image: ExtractedImage) -> InterpretedDiagram:
        """Genera una descripción técnica y preserva la posición de origen."""
        if not image.data:
            raise DiagramInterpretationError("La imagen extraída no contiene datos.")
        if self.client is None:
            raise DiagramInterpretationError("No se configuró GEMINI_API_KEY.")

        try:
            response = self._generate_with_fallback(image)
            description = (response.text or "").strip()
            if not description:
                raise DiagramInterpretationError(
                    "Gemini no devolvió una descripción del diagrama."
                )
            return InterpretedDiagram(
                description=description,
                page_number=image.page_number,
                image_index=image.image_index,
                image_name=image.name,
            )
        except DiagramInterpretationError:
            raise
        except Exception as exc:
            raise DiagramInterpretationError(
                "No se pudo interpretar el diagrama."
            ) from exc

    def _resolve_fallback(self, fallback_model_name: str | None) -> str:
        """Devuelve el modelo de respaldo efectivo, o vacío si no hay uno válido."""
        fallback = (
            settings.GEMINI_FALLBACK_MODEL_NAME
            if fallback_model_name is None
            else fallback_model_name
        ).strip()
        if fallback and fallback == self.model_name:
            # A diferencia de GeminiProvider, no lanza: este servicio se crea en cada
            # extracción y una configuración errónea del respaldo no debe romperla.
            logger.warning(
                "El modelo de respaldo de diagramas coincide con el principal (%s); "
                "se ignora.",
                fallback,
            )
            return ""
        return fallback

    def _generate_with_fallback(self, image: ExtractedImage) -> Any:
        """Usa el respaldo solo si el principal falla por cuota o indisponibilidad."""
        try:
            return self._generate(self.model_name, image)
        except APIError as exc:
            if not self.fallback_model_name or not self._allows_fallback(exc):
                raise
            logger.warning(
                "Gemini usa modelo de respaldo para diagramas "
                "principal=%s respaldo=%s motivo=%s",
                self.model_name,
                self.fallback_model_name,
                f"{exc.code}/{exc.status}",
            )
            return self._generate(self.fallback_model_name, image)

    def _generate(self, model_name: str, image: ExtractedImage) -> Any:
        return self.client.models.generate_content(
            model=model_name,
            contents=[
                types.Part.from_text(text=_DIAGRAM_PROMPT),
                types.Part.from_bytes(
                    data=image.data,
                    mime_type=image.mime_type,
                ),
            ],
        )

    @staticmethod
    def _allows_fallback(exc: APIError) -> bool:
        # Mismo criterio que GeminiProvider (NM-40): solo cuota o indisponibilidad.
        return exc.code in (429, 503) or exc.status in (
            "RESOURCE_EXHAUSTED",
            "UNAVAILABLE",
        )


def get_diagram_interpretation_service() -> DiagramInterpretationService:
    """Crea el servicio utilizado para interpretar diagramas técnicos."""
    return DiagramInterpretationService()
