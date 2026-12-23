import pytest

from app.core.errors import AppError
from app.domain.protocols import (
    ALLOWED_PROTOCOLS,
    ModelProtocol,
    ModelType,
    endpoint_for,
)


@pytest.mark.parametrize(
    ("model_type", "protocol", "endpoint"),
    [
        (ModelType.LLM, ModelProtocol.CHAT_COMPLETIONS, "/chat/completions"),
        (ModelType.LLM, ModelProtocol.RESPONSES, "/responses"),
        (ModelType.MULTIMODAL_LLM, ModelProtocol.CHAT_COMPLETIONS, "/chat/completions"),
        (ModelType.MULTIMODAL_LLM, ModelProtocol.RESPONSES, "/responses"),
        (ModelType.EMBEDDING, ModelProtocol.EMBEDDINGS, "/embeddings"),
        (ModelType.RERANK, ModelProtocol.RERANK, "/rerank"),
        (ModelType.ASR, ModelProtocol.AUDIO_TRANSCRIPTIONS, "/audio/transcriptions"),
        (ModelType.TTS, ModelProtocol.AUDIO_SPEECH, "/audio/speech"),
    ],
)
def test_protocol_mapping(model_type: ModelType, protocol: ModelProtocol, endpoint: str) -> None:
    assert protocol in ALLOWED_PROTOCOLS[model_type]
    assert endpoint_for(model_type, protocol) == endpoint


@pytest.mark.parametrize("protocol", [ModelProtocol.RESPONSES, ModelProtocol.CHAT_COMPLETIONS])
def test_invalid_type_protocol_combination(protocol: ModelProtocol) -> None:
    with pytest.raises(AppError) as error:
        endpoint_for(ModelType.EMBEDDING, protocol)
    assert error.value.status_code == 422
    assert error.value.code == "VALIDATION_ERROR"
