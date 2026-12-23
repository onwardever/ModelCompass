import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import type { ModelProfileSummary } from "../api/types";
import { HealthDrawer } from "./HealthDrawer";

const SUMMARY = {
  profile_id: "p-1",
  monitor_enabled: true,
  interval_seconds: 300,
  timeout_seconds: 10,
  failure_threshold: 2,
  params_override: {},
  status: "healthy" as const,
  last_checked_at: "2026-12-23T00:00:00Z",
  last_success_at: "2026-12-23T00:00:00Z",
  next_check_at: "2026-12-23T00:05:00Z",
  last_checked_revision: 2,
  last_latency_ms: 35,
  last_http_status: 200,
  last_error_code: null,
  last_error_message: null,
  consecutive_failures: 0,
  consecutive_successes: 3,
  health_revision: 4,
  stale: false,
  revision_outdated: false,
  created_at: "2026-12-23T00:00:00Z",
  updated_at: "2026-12-23T00:00:00Z",
};

const PROFILE: ModelProfileSummary = {
  id: "p-1",
  name: "测试对话配置",
  model: "demo-chat",
  model_type: "llm",
  protocol: "openai.chat_completions",
  endpoint: "/chat/completions",
  provider: "custom",
  enabled: true,
  revision: 2,
  created_at: "2026-12-23T00:00:00Z",
  updated_at: "2026-12-23T00:00:00Z",
  health: {
    status: "healthy",
    checked_at: "2026-12-23T00:00:00Z",
    latency_ms: 35,
    stale: false,
    revision_outdated: false,
    monitor_enabled: true,
  },
};

describe("HealthDrawer", () => {
  it("loads health detail, runs manual checks and saves policy with If-Match", async () => {
    vi.spyOn(api, "getModelProfileHealth").mockResolvedValue(SUMMARY);
    vi.spyOn(api, "listModelProfileHealthChecks").mockResolvedValue({
      items: [
        {
          id: "c-1",
          profile_id: "p-1",
          trigger_type: "scheduled",
          mode: "model",
          profile_revision: 2,
          status: "healthy",
          started_at: "2026-12-23T00:00:00Z",
          finished_at: "2026-12-23T00:00:01Z",
          latency_ms: 35,
          http_status: 200,
          error_code: null,
          error_message: null,
        },
      ],
      total: 1,
      page: 1,
      page_size: 10,
    });
    const checkSpy = vi.spyOn(api, "runModelProfileHealthCheck").mockResolvedValue({
      id: "c-2",
      profile_id: "p-1",
      trigger_type: "manual_profile",
      mode: "model",
      profile_revision: 2,
      status: "degraded",
      started_at: "2026-12-23T00:01:00Z",
      finished_at: "2026-12-23T00:01:01Z",
      latency_ms: 60,
      http_status: 429,
      error_code: "RATE_LIMITED",
      error_message: "Upstream is rate limited or temporarily busy",
    });
    const policySpy = vi
      .spyOn(api, "updateModelHealthMonitor")
      .mockResolvedValue({ ...SUMMARY, interval_seconds: 120, health_revision: 5 });

    const user = userEvent.setup();
    render(<HealthDrawer profile={PROFILE} onClose={vi.fn()} onChanged={vi.fn()} />);

    await screen.findByText("上次延迟");
    await user.click(screen.getByRole("button", { name: /立即检查模型/ }));
    await waitFor(() => expect(checkSpy).toHaveBeenCalledWith("p-1", "model"));
    expect(await screen.findByText(/本次检查完成：降级/)).toBeInTheDocument();

    const intervalInput = await screen.findByDisplayValue("300");
    await user.clear(intervalInput);
    await user.type(intervalInput, "120");
    await user.click(screen.getByRole("button", { name: /保存监控策略/ }));
    await waitFor(() =>
      expect(policySpy).toHaveBeenCalledWith(
        "p-1",
        expect.objectContaining({ interval_seconds: 120 }),
        4,
      ),
    );
    expect(await screen.findByText("监控策略已保存")).toBeInTheDocument();
  });
});
