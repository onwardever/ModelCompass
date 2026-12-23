from enum import StrEnum

from app.core.errors import AppError


class ModelType(StrEnum):
    LLM = "llm"
    MULTIMODAL_LLM = "multimodal_llm"
    EMBEDDING = "embedding"
    RERANK = "rerank"
    ASR = "asr"
    TTS = "tts"


class ModelProtocol(StrEnum):
    CHAT_COMPLETIONS = "openai.chat_completions"
    RESPONSES = "openai.responses"
    EMBEDDINGS = "openai.embeddings"
    RERANK = "jina.rerank"
    AUDIO_TRANSCRIPTIONS = "openai.audio_transcriptions"
    AUDIO_SPEECH = "openai.audio_speech"


PROTOCOL_ENDPOINTS: dict[ModelProtocol, str] = {
    ModelProtocol.CHAT_COMPLETIONS: "/chat/completions",
    ModelProtocol.RESPONSES: "/responses",
    ModelProtocol.EMBEDDINGS: "/embeddings",
    ModelProtocol.RERANK: "/rerank",
    ModelProtocol.AUDIO_TRANSCRIPTIONS: "/audio/transcriptions",
    ModelProtocol.AUDIO_SPEECH: "/audio/speech",
}

ALLOWED_PROTOCOLS: dict[ModelType, tuple[ModelProtocol, ...]] = {
    ModelType.LLM: (ModelProtocol.CHAT_COMPLETIONS, ModelProtocol.RESPONSES),
    ModelType.MULTIMODAL_LLM: (ModelProtocol.CHAT_COMPLETIONS, ModelProtocol.RESPONSES),
    ModelType.EMBEDDING: (ModelProtocol.EMBEDDINGS,),
    ModelType.RERANK: (ModelProtocol.RERANK,),
    ModelType.ASR: (ModelProtocol.AUDIO_TRANSCRIPTIONS,),
    ModelType.TTS: (ModelProtocol.AUDIO_SPEECH,),
}


def endpoint_for(model_type: ModelType, protocol: ModelProtocol) -> str:
    if protocol not in ALLOWED_PROTOCOLS[model_type]:
        raise AppError(
            status_code=422,
            code="VALIDATION_ERROR",
            message="The model type and protocol combination is not supported.",
            details={"model_type": model_type.value, "protocol": protocol.value},
        )
    return PROTOCOL_ENDPOINTS[protocol]
