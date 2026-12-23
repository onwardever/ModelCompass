import { expect, test } from "@playwright/test";
import type { ModelProfileList } from "../src/api/types";

const MODELS = [
  ["multimodal_llm", "openai.responses", "example-vl"],
  ["embedding", "openai.embeddings", "example-embedding"],
  ["rerank", "jina.rerank", "example-rerank"],
  ["asr", "openai.audio_transcriptions", "example-asr"],
  ["tts", "openai.audio_speech", "example-tts"],
] as const;

const CONNECTION = {
  provider: "example",
  base_url: "https://api.example.com/v1",
  api_key: "sk-e2e-test",
  auth_type: "bearer",
};

test("creates and distributes self-contained model profiles", async ({ page, request }) => {
  page.on("pageerror", (error) => console.error("Browser page error:", error.message));
  await page.goto("/model-compass/model-profiles");
  await expect(page.getByRole("heading", { name: "模型配置", exact: true })).toBeVisible();

  await page.getByRole("button", { name: "新建模型配置" }).click();
  await page.getByLabel("配置名称").fill("E2E 对话配置");
  await page.getByLabel("上游模型 ID").fill("example-chat");
  await page.getByLabel("供应商").fill("example");
  await page.getByLabel("API Base URL").fill("http://fake-model:8080/v1");
  await page.locator("#api_key").fill("sk-e2e-test");
  await page.getByRole("button", { name: "测试模型健康" }).click();
  await expect(page.getByTestId("health-probe-result")).toContainText("模型调用：健康");
  await page.getByRole("button", { name: /保\s*存/ }).click();
  await expect(page.getByText("E2E 对话配置")).toBeVisible();

  const chatRow = page.getByRole("row").filter({ hasText: "E2E 对话配置" });
  await expect(chatRow.getByText("健康", { exact: true })).toBeVisible();
  await chatRow.getByRole("button", { name: /健\s*康/ }).click();
  await expect(page.getByText("健康监控 · E2E 对话配置")).toBeVisible();
  await page.getByRole("button", { name: /立即检查模型/ }).click();
  await expect(page.getByText(/本次检查完成：健康/)).toBeVisible();
  await page.locator(".ant-drawer-open .ant-drawer-close").click();
  await expect(page.locator(".ant-drawer-open")).toHaveCount(0);

  const metrics = await request.get("/model-compass/metrics");
  expect(metrics.status()).toBe(200);
  expect(await metrics.text()).toContain("modelcompass_profile_up{");

  await page.getByRole("button", { name: /预\s*览/ }).click();
  await expect(page.getByTestId("config-json")).toContainText("example-chat");
  await expect(page.getByTestId("config-json")).toContainText("sk-e2e-test");
  await expect(page.getByTestId("config-json")).toContainText('"revision": 1');
  await page.locator(".ant-drawer-open .ant-drawer-close").click();

  await page.getByRole("button", { name: /编\s*辑/ }).click();
  await expect(page.getByRole("dialog")).toContainText("编辑模型配置");
  await expect(page.getByLabel("配置名称")).toHaveValue("E2E 对话配置");
  await page.locator(".ant-modal-close").click();

  for (const [modelType, protocol, model] of MODELS) {
    const response = await request.post("/model-compass/api/v1/model-profiles", {
      data: {
        name: `E2E ${modelType}`,
        model,
        model_type: modelType,
        protocol,
        connection: CONNECTION,
        default_params: {},
      },
    });
    expect(response.status()).toBe(201);
  }

  const allProfilesResponse = await request.get(
    "/model-compass/api/v1/model-profiles?enabled=true",
  );
  const allProfiles = (await allProfilesResponse.json()) as ModelProfileList;
  expect(allProfiles.total).toBe(6);

  const row = page.getByRole("row").filter({ hasText: "E2E 对话配置" });
  await row.getByRole("switch").click();
  await expect(page.getByText("模型配置已停用")).toBeVisible();
  const profilesResponse = await request.get("/model-compass/api/v1/model-profiles");
  const profiles = (await profilesResponse.json()) as ModelProfileList;
  const chat = profiles.items.find((item) => item.model === "example-chat");
  if (!chat) throw new Error("Chat profile was not found");
  const disabled = await request.get(
    `/model-compass/api/v1/model-profiles/${chat.id}/runtime-config`,
  );
  expect(disabled.status()).toBe(404);
  const remainingResponse = await request.get("/model-compass/api/v1/model-profiles?enabled=true");
  const remaining = (await remainingResponse.json()) as ModelProfileList;
  expect(remaining.total).toBe(5);
});
