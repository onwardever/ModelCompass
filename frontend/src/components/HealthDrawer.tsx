import {
  Alert,
  Button,
  Descriptions,
  Divider,
  Drawer,
  Form,
  InputNumber,
  Space,
  Spin,
  Switch,
  Table,
  Tag,
  Tooltip,
  Typography,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import { useCallback, useEffect, useState } from "react";
import { api, errorMessage } from "../api/client";
import type {
  HealthCheckRead,
  HealthSummaryRead,
  ModelProfileSummary,
  ProbeMode,
} from "../api/types";
import {
  formatTime,
  HEALTH_STATUS_COLORS,
  HEALTH_STATUS_LABELS,
  PROBE_MODE_LABELS,
  TRIGGER_TYPE_LABELS,
} from "../domain/health";

interface HealthDrawerProps {
  profile: ModelProfileSummary | null;
  onClose: () => void;
  onChanged: () => void | Promise<void>;
}

interface PolicyValues {
  monitor_enabled: boolean;
  interval_seconds: number;
  timeout_seconds: number;
  failure_threshold: number;
}

export function HealthDrawer({ profile, onClose, onChanged }: HealthDrawerProps) {
  const [policyForm] = Form.useForm<PolicyValues>();
  const [summary, setSummary] = useState<HealthSummaryRead | null>(null);
  const [checks, setChecks] = useState<HealthCheckRead[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const [loading, setLoading] = useState(false);
  const [checkingMode, setCheckingMode] = useState<ProbeMode | null>(null);
  const [savingPolicy, setSavingPolicy] = useState(false);
  const [notice, setNotice] = useState<{ type: "success" | "error"; text: string } | null>(null);

  const loadSummary = useCallback(
    async (profileId: string) => {
      const value = await api.getModelProfileHealth(profileId);
      setSummary(value);
      policyForm.setFieldsValue({
        monitor_enabled: value.monitor_enabled,
        interval_seconds: value.interval_seconds,
        timeout_seconds: value.timeout_seconds,
        failure_threshold: value.failure_threshold,
      });
    },
    [policyForm],
  );

  const loadChecks = useCallback(async (profileId: string, targetPage: number, size: number) => {
    const value = await api.listModelProfileHealthChecks(profileId, {
      page: targetPage,
      page_size: size,
    });
    setChecks(value.items);
    setTotal(value.total);
  }, []);

  useEffect(() => {
    if (!profile) return;
    setSummary(null);
    setChecks([]);
    setNotice(null);
    setPage(1);
    setPageSize(10);
    setLoading(true);
    Promise.all([loadSummary(profile.id), loadChecks(profile.id, 1, 10)])
      .catch((error: unknown) => setNotice({ type: "error", text: errorMessage(error) }))
      .finally(() => setLoading(false));
  }, [profile, loadSummary, loadChecks]);

  const runCheck = async (mode: ProbeMode) => {
    if (!profile) return;
    setCheckingMode(mode);
    setNotice(null);
    try {
      const record = await api.runModelProfileHealthCheck(profile.id, mode);
      setNotice({
        type: record.status === "healthy" ? "success" : "error",
        text: `本次检查完成：${HEALTH_STATUS_LABELS[record.status]}（${record.latency_ms} ms）`,
      });
      await Promise.all([
        loadSummary(profile.id),
        loadChecks(profile.id, page, pageSize),
        onChanged(),
      ]);
    } catch (error) {
      setNotice({ type: "error", text: errorMessage(error) });
    } finally {
      setCheckingMode(null);
    }
  };

  const savePolicy = async () => {
    if (!profile || !summary) return;
    const values = await policyForm.validateFields();
    setSavingPolicy(true);
    setNotice(null);
    try {
      const updated = await api.updateModelHealthMonitor(
        profile.id,
        values,
        summary.health_revision,
      );
      setSummary(updated);
      policyForm.setFieldsValue({
        monitor_enabled: updated.monitor_enabled,
        interval_seconds: updated.interval_seconds,
        timeout_seconds: updated.timeout_seconds,
        failure_threshold: updated.failure_threshold,
      });
      setNotice({ type: "success", text: "监控策略已保存" });
      await onChanged();
    } catch (error) {
      setNotice({ type: "error", text: errorMessage(error) });
      await loadSummary(profile.id).catch(() => undefined);
    } finally {
      setSavingPolicy(false);
    }
  };

  const columns: ColumnsType<HealthCheckRead> = [
    {
      title: "时间",
      dataIndex: "started_at",
      width: 170,
      render: (value: string) => formatTime(value),
    },
    {
      title: "触发",
      dataIndex: "trigger_type",
      width: 95,
      render: (value: string) => TRIGGER_TYPE_LABELS[value] ?? value,
    },
    {
      title: "方式",
      dataIndex: "mode",
      width: 95,
      render: (value: ProbeMode) => PROBE_MODE_LABELS[value],
    },
    {
      title: "状态",
      dataIndex: "status",
      width: 85,
      render: (value: HealthCheckRead["status"]) => (
        <Tag color={HEALTH_STATUS_COLORS[value]}>{HEALTH_STATUS_LABELS[value]}</Tag>
      ),
    },
    {
      title: "延迟",
      dataIndex: "latency_ms",
      width: 90,
      render: (value: number) => `${value} ms`,
    },
    {
      title: "详情",
      key: "detail",
      render: (_, record) => {
        const text = record.error_message
          ? `${record.error_code ?? ""} ${record.error_message}`.trim()
          : record.http_status !== null
            ? `HTTP ${record.http_status}`
            : "-";
        return (
          <Tooltip title={text}>
            <Typography.Text ellipsis className="mono health-detail-cell">
              {text}
            </Typography.Text>
          </Tooltip>
        );
      },
    },
  ];

  return (
    <Drawer
      title={profile ? `健康监控 · ${profile.name}` : "健康监控"}
      open={Boolean(profile)}
      onClose={onClose}
      width={820}
    >
      {notice && (
        <Alert
          className="health-notice"
          type={notice.type}
          showIcon
          closable
          message={notice.text}
          onClose={() => setNotice(null)}
        />
      )}
      {loading && !summary ? (
        <Spin />
      ) : summary ? (
        <>
          <Space wrap className="health-actions">
            <Button
              type="primary"
              loading={checkingMode === "model"}
              onClick={() => void runCheck("model")}
            >
              立即检查模型
            </Button>
            <Button
              loading={checkingMode === "connectivity"}
              onClick={() => void runCheck("connectivity")}
            >
              测试网络连通
            </Button>
            <Button
              onClick={() =>
                profile &&
                void Promise.all([loadSummary(profile.id), loadChecks(profile.id, page, pageSize)])
              }
            >
              刷新
            </Button>
          </Space>
          {(summary.stale || summary.revision_outdated) && (
            <Alert
              className="health-notice"
              type="warning"
              showIcon
              message={[
                summary.revision_outdated ? "模型配置已修改，最近一次模型检查结果可能过期。" : "",
                summary.stale ? "健康数据长时间未更新或从未检查。" : "",
              ]
                .filter(Boolean)
                .join(" ")}
            />
          )}
          <Descriptions bordered size="small" column={2}>
            <Descriptions.Item label="健康状态">
              <Tag color={HEALTH_STATUS_COLORS[summary.status]}>
                {HEALTH_STATUS_LABELS[summary.status]}
              </Tag>
            </Descriptions.Item>
            <Descriptions.Item label="上次延迟">
              {summary.last_latency_ms !== null ? `${summary.last_latency_ms} ms` : "-"}
            </Descriptions.Item>
            <Descriptions.Item label="最近检查">
              {formatTime(summary.last_checked_at)}
            </Descriptions.Item>
            <Descriptions.Item label="最近成功">
              {formatTime(summary.last_success_at)}
            </Descriptions.Item>
            <Descriptions.Item label="下次计划检查">
              {formatTime(summary.next_check_at)}
            </Descriptions.Item>
            <Descriptions.Item label="连续失败 / 成功">
              {summary.consecutive_failures} / {summary.consecutive_successes}
            </Descriptions.Item>
          </Descriptions>
          {summary.last_error_message && (
            <Alert
              className="health-notice"
              type="error"
              showIcon
              message={`${summary.last_error_code ?? "PROBE_ERROR"}: ${summary.last_error_message}`}
            />
          )}

          <Divider titlePlacement="left">监控策略</Divider>
          <Form form={policyForm} layout="inline" className="health-policy-form">
            <Form.Item name="monitor_enabled" label="启用监控" valuePropName="checked">
              <Switch />
            </Form.Item>
            <Form.Item
              name="interval_seconds"
              label="间隔（秒）"
              rules={[{ required: true, message: "必填" }]}
            >
              <InputNumber min={30} max={86400} precision={0} />
            </Form.Item>
            <Form.Item
              name="timeout_seconds"
              label="超时（秒）"
              rules={[{ required: true, message: "必填" }]}
            >
              <InputNumber min={1} max={30} precision={0} />
            </Form.Item>
            <Form.Item
              name="failure_threshold"
              label="失败阈值"
              rules={[{ required: true, message: "必填" }]}
            >
              <InputNumber min={1} max={10} precision={0} />
            </Form.Item>
          </Form>
          <div className="health-policy-footer">
            <Typography.Text type="secondary">
              监控异常不会自动停用模型配置；启用开关与上游健康相互独立。
            </Typography.Text>
            <Button type="primary" loading={savingPolicy} onClick={() => void savePolicy()}>
              保存监控策略
            </Button>
          </div>

          <Divider titlePlacement="left">检查历史</Divider>
          <Table
            rowKey="id"
            size="small"
            columns={columns}
            dataSource={checks}
            pagination={{
              current: page,
              pageSize,
              total,
              showSizeChanger: true,
              showTotal: (count) => `共 ${count} 次`,
              onChange: (nextPage, nextSize) => {
                setPage(nextPage);
                setPageSize(nextSize);
                if (profile) void loadChecks(profile.id, nextPage, nextSize);
              },
            }}
          />
        </>
      ) : null}
    </Drawer>
  );
}
