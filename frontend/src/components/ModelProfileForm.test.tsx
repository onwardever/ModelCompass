import { App as AntApp } from "antd";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import { ModelProfileForm } from "./ModelProfileForm";

describe("ModelProfileForm", () => {
  it("changes protocol and defaults when model type changes", async () => {
    const user = userEvent.setup();
    render(
      <AntApp>
        <ModelProfileForm open profile={null} onClose={vi.fn()} onSaved={vi.fn()} />
      </AntApp>,
    );

    await user.click(screen.getByLabelText("模型类型"));
    await user.click(await screen.findByTitle("Embedding"));

    expect(screen.getByText("OpenAI Embeddings")).toBeInTheDocument();
    expect((document.getElementById("default_params") as HTMLTextAreaElement).value).toContain(
      '"dimensions": 1024',
    );
    expect(screen.getByLabelText("API Base URL")).toBeInTheDocument();
  });

  it("runs draft health probes and marks results stale after edits", async () => {
    const probeSpy = vi
      .spyOn(api, "testModelProfileDraft")
      .mockResolvedValueOnce({
        mode: "model",
        status: "healthy",
        latency_ms: 42,
        http_status: 200,
        error_code: null,
        message: "Model probe succeeded",
        checked_at: "2026-12-23T00:00:00Z",
      })
      .mockResolvedValueOnce({
        mode: "connectivity",
        status: "unhealthy",
        latency_ms: 1000,
        http_status: null,
        error_code: "CONNECTIVITY_FAILED",
        message: "Connection failed",
        checked_at: "2026-12-23T00:00:01Z",
      });
    const user = userEvent.setup();
    render(
      <AntApp>
        <ModelProfileForm open profile={null} onClose={vi.fn()} onSaved={vi.fn()} />
      </AntApp>,
    );

    await user.type(screen.getByLabelText("配置名称"), "健康探针测试");
    await user.type(screen.getByLabelText("上游模型 ID"), "demo-model");
    await user.type(document.getElementById("api_key") as HTMLElement, "sk-test-key");
    await user.click(screen.getByRole("button", { name: "测试模型健康" }));

    expect(await screen.findByText("模型调用：健康")).toBeInTheDocument();
    expect(screen.getByText(/延迟 42 ms/)).toBeInTheDocument();

    await user.type(screen.getByLabelText("配置名称"), "已修改");
    expect(await screen.findByText("配置已修改，以下测试结果已失效")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "仅测试连接" }));
    await waitFor(() => expect(probeSpy).toHaveBeenCalledTimes(2));
    expect(await screen.findByText("网络连通：异常")).toBeInTheDocument();
    expect(probeSpy.mock.calls[0][0].mode).toBe("model");
    expect(probeSpy.mock.calls[1][0].mode).toBe("connectivity");
  });
});
