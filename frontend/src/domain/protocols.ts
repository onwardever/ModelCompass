import type { ModelType, Protocol } from "../api/types";

export const MODEL_TYPE_LABELS: Record<ModelType, string> = {
  llm: "大语言模型",
  multimodal_llm: "多模态大模型",
  embedding: "Embedding",
  rerank: "Rerank",
  asr: "语音识别",
  tts: "文字转语音",
};

export const PROTOCOL_LABELS: Record<Protocol, string> = {
  "openai.chat_completions": "OpenAI Chat Completions",
  "openai.responses": "OpenAI Responses",
  "openai.embeddings": "OpenAI Embeddings",
  "jina.rerank": "Jina Rerank",
  "openai.audio_transcriptions": "OpenAI Audio Transcriptions",
  "openai.audio_speech": "OpenAI Audio Speech",
};

const GENERATION_PROTOCOLS: Protocol[] = ["openai.chat_completions", "openai.responses"];

export const ALLOWED_PROTOCOLS: Record<ModelType, Protocol[]> = {
  llm: GENERATION_PROTOCOLS,
  multimodal_llm: GENERATION_PROTOCOLS,
  embedding: ["openai.embeddings"],
  rerank: ["jina.rerank"],
  asr: ["openai.audio_transcriptions"],
  tts: ["openai.audio_speech"],
};

export const MODEL_TYPE_OPTIONS = Object.entries(MODEL_TYPE_LABELS).map(([value, label]) => ({
  value: value as ModelType,
  label,
}));

export const DEFAULT_PARAM_TEMPLATES: Record<ModelType, object> = {
  llm: { temperature: 0.2, max_tokens: 4096 },
  multimodal_llm: { temperature: 0.5, max_output_tokens: 4096 },
  embedding: { dimensions: 1024, encoding_format: "float" },
  rerank: { top_n: 10, return_documents: false },
  asr: { language: "zh", response_format: "json" },
  tts: { voice: "alloy", response_format: "mp3", speed: 1 },
};
