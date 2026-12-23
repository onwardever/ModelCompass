import { describe, expect, it } from "vitest";
import { formatJson, parseJsonObject, parseStringMap, validateJsonObject } from "./json";

describe("JSON object utilities", () => {
  it("round-trips objects", () => {
    expect(parseJsonObject(formatJson({ temperature: 0.2 }))).toEqual({ temperature: 0.2 });
  });

  it.each(["[]", "null", '"text"', "1"])("rejects non-object JSON: %s", (value) => {
    expect(() => parseJsonObject(value)).toThrow("必须是 JSON 对象");
  });

  it("returns validation messages", () => {
    expect(validateJsonObject("{}")).toBeNull();
    expect(validateJsonObject("[")).toBeTruthy();
  });

  it("requires string header values", () => {
    expect(parseStringMap('{"X-Test":"true"}')).toEqual({ "X-Test": "true" });
    expect(() => parseStringMap('{"X-Test":1}')).toThrow("请求头的值必须是字符串");
  });
});
