export function formatJson(value: object): string {
  return JSON.stringify(value, null, 2);
}

export function parseJsonObject(value: string): Record<string, unknown> {
  const parsed: unknown = JSON.parse(value || "{}");
  if (parsed === null || Array.isArray(parsed) || typeof parsed !== "object") {
    throw new Error("必须是 JSON 对象");
  }
  return parsed as Record<string, unknown>;
}

export function parseStringMap(value: string): Record<string, string> {
  const parsed = parseJsonObject(value);
  if (Object.values(parsed).some((item) => typeof item !== "string")) {
    throw new Error("请求头的值必须是字符串");
  }
  return parsed as Record<string, string>;
}

export function validateJsonObject(value: string): string | null {
  try {
    parseJsonObject(value);
    return null;
  } catch (error) {
    return error instanceof Error ? error.message : "JSON 格式无效";
  }
}
