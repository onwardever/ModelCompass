import { describe, expect, it } from "vitest";
import { ALLOWED_PROTOCOLS, DEFAULT_PARAM_TEMPLATES, MODEL_TYPE_OPTIONS } from "./protocols";

describe("model protocol metadata", () => {
  it("covers all six model types", () => {
    expect(MODEL_TYPE_OPTIONS).toHaveLength(6);
    for (const { value } of MODEL_TYPE_OPTIONS) {
      expect(ALLOWED_PROTOCOLS[value].length).toBeGreaterThan(0);
      expect(DEFAULT_PARAM_TEMPLATES[value]).toBeTypeOf("object");
    }
  });

  it("supports both generation protocols for LLM and multimodal LLM", () => {
    expect(ALLOWED_PROTOCOLS.llm).toEqual(["openai.chat_completions", "openai.responses"]);
    expect(ALLOWED_PROTOCOLS.multimodal_llm).toEqual(ALLOWED_PROTOCOLS.llm);
  });

  it("uses one fixed protocol for non-generation models", () => {
    expect(ALLOWED_PROTOCOLS.embedding).toEqual(["openai.embeddings"]);
    expect(ALLOWED_PROTOCOLS.rerank).toEqual(["jina.rerank"]);
    expect(ALLOWED_PROTOCOLS.asr).toEqual(["openai.audio_transcriptions"]);
    expect(ALLOWED_PROTOCOLS.tts).toEqual(["openai.audio_speech"]);
  });
});
