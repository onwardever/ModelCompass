import type { HealthStatus, ProbeMode } from "../api/types";

export const HEALTH_STATUS_LABELS: Record<HealthStatus, string> = {
  unknown: "未知",
  healthy: "健康",
  degraded: "降级",
  unhealthy: "异常",
};

export const HEALTH_STATUS_COLORS: Record<HealthStatus, string> = {
  unknown: "default",
  healthy: "green",
  degraded: "orange",
  unhealthy: "red",
};

export const PROBE_MODE_LABELS: Record<ProbeMode, string> = {
  model: "模型调用",
  connectivity: "网络连通",
};

export const TRIGGER_TYPE_LABELS: Record<string, string> = {
  manual_profile: "手动检查",
  scheduled: "周期监控",
};

export function probeAlertType(status: HealthStatus): "success" | "warning" | "error" | "info" {
  if (status === "healthy") return "success";
  if (status === "degraded") return "warning";
  if (status === "unhealthy") return "error";
  return "info";
}

export function formatTime(value: string | null | undefined): string {
  if (!value) return "-";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString("zh-CN", { hour12: false });
}
