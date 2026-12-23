import type { components } from "./schema";

export type ModelProfile = components["schemas"]["ModelProfile"];
export type ModelProfileCreate = components["schemas"]["ModelProfileCreate"];
export type ModelProfilePatch = components["schemas"]["ModelProfilePatch"];
export type ModelProfileList = components["schemas"]["ModelProfileList"];
export type ModelProfileSummary = components["schemas"]["ModelProfileSummary"];
export type ModelProfileRuntimeConfig = components["schemas"]["ModelProfileRuntimeConfig"];
export type ProfileConnection = components["schemas"]["ProfileConnection"];
export type ProfileConnectionPatch = components["schemas"]["ProfileConnectionPatch"];
export type ModelType = components["schemas"]["ModelType"];
export type Protocol = components["schemas"]["Protocol"];
export type AuthType = components["schemas"]["AuthType"];
export type ErrorResponse = components["schemas"]["Error"];
export type HealthStatus = components["schemas"]["HealthStatus"];
export type ProbeMode = components["schemas"]["ProbeMode"];
export type ProfileHealthBrief = components["schemas"]["ProfileHealthBrief"];
export type HealthProbeResult = components["schemas"]["HealthProbeResult"];
export type HealthSummaryRead = components["schemas"]["HealthSummaryRead"];
export type HealthMonitorPatch = components["schemas"]["HealthMonitorPatch"];
export type HealthCheckRead = components["schemas"]["HealthCheckRead"];
export type HealthCheckList = components["schemas"]["HealthCheckList"];
export type HealthOverview = components["schemas"]["HealthOverview"];
export type DraftHealthCheckRequest = components["schemas"]["DraftHealthCheckRequest"];

export interface ModelProfileListParams {
  page?: number;
  page_size?: number;
  keyword?: string;
  enabled?: boolean;
  model_type?: ModelType;
  protocol?: Protocol;
}
