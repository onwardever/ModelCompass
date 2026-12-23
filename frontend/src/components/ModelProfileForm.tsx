import {
  App as AntApp,
  Alert,
  Button,
  Col,
  Divider,
  Form,
  Input,
  InputNumber,
  Modal,
  Row,
  Select,
  Space,
} from "antd";
import { useEffect, useState } from "react";
import { api, errorMessage } from "../api/client";
import type {
  AuthType,
  HealthProbeResult,
  ModelProfile,
  ModelProfileCreate,
  ModelType,
  ProbeMode,
} from "../api/types";
import {
  ALLOWED_PROTOCOLS,
  DEFAULT_PARAM_TEMPLATES,
  MODEL_TYPE_LABELS,
  MODEL_TYPE_OPTIONS,
  PROTOCOL_LABELS,
} from "../domain/protocols";
import { HEALTH_STATUS_LABELS, PROBE_MODE_LABELS, probeAlertType } from "../domain/health";
import { formatJson, parseJsonObject, parseStringMap, validateJsonObject } from "../utils/json";

function buildPayload(values: FormValues): ModelProfileCreate {
  return {
    name: values.name,
    description: values.description || null,
    model: values.model,
    model_type: values.model_type,
    protocol: values.protocol,
    connection: {
      provider: values.provider,
      base_url: values.base_url,
      api_key: values.api_key ?? "",
      auth_type: values.auth_type,
      headers: parseStringMap(values.headers),
      timeout_seconds: values.timeout_seconds,
      max_retries: values.max_retries,
    },
    default_params: parseJsonObject(values.default_params),
    capabilities: parseJsonObject(values.capabilities),
    metadata: parseJsonObject(values.metadata),
    enabled: true,
  };
}

interface ModelProfileFormProps {
  open: boolean;
  profile: ModelProfile | null;
  onClose: () => void;
  onSaved: () => void | Promise<void>;
}

interface FormValues {
  name: string;
  description?: string;
  model: string;
  model_type: ModelType;
  protocol: ModelProfileCreate["protocol"];
  provider: string;
  base_url: string;
  api_key?: string;
  auth_type: AuthType;
  headers: string;
  timeout_seconds: number;
  max_retries: number;
  default_params: string;
  capabilities: string;
  metadata: string;
}

export function ModelProfileForm({ open, profile, onClose, onSaved }: ModelProfileFormProps) {
  const [form] = Form.useForm<FormValues>();
  const [saving, setSaving] = useState(false);
  const [testingMode, setTestingMode] = useState<ProbeMode | null>(null);
  const [probeResult, setProbeResult] = useState<HealthProbeResult | null>(null);
  const [probeStale, setProbeStale] = useState(false);
  const { message } = AntApp.useApp();
  const selectedType = Form.useWatch("model_type", form) ?? profile?.model_type ?? "llm";

  useEffect(() => {
    if (!open) return;
    setProbeResult(null);
    setProbeStale(false);
    const modelType = profile?.model_type ?? "llm";
    form.setFieldsValue({
      name: profile?.name ?? "",
      description: profile?.description ?? "",
      model: profile?.model ?? "",
      model_type: modelType,
      protocol: profile?.protocol ?? ALLOWED_PROTOCOLS[modelType][0],
      provider: profile?.connection.provider ?? "custom",
      base_url: profile?.connection.base_url ?? "https://api.example.com/v1",
      api_key: profile?.connection.api_key ?? "",
      auth_type: profile?.connection.auth_type ?? "bearer",
      headers: formatJson(profile?.connection.headers ?? {}),
      timeout_seconds: profile?.connection.timeout_seconds ?? 60,
      max_retries: profile?.connection.max_retries ?? 2,
      default_params: formatJson(profile?.default_params ?? DEFAULT_PARAM_TEMPLATES[modelType]),
      capabilities: formatJson(profile?.capabilities ?? {}),
      metadata: formatJson(profile?.metadata ?? {}),
    });
  }, [profile, form, open]);

  const changeType = (modelType: ModelType) => {
    form.setFieldsValue({
      protocol: ALLOWED_PROTOCOLS[modelType][0],
      default_params: formatJson(DEFAULT_PARAM_TEMPLATES[modelType]),
    });
  };

  const testDraft = async (mode: ProbeMode) => {
    try {
      const values = await form.validateFields();
      setTestingMode(mode);
      const result = await api.testModelProfileDraft({
        config: { ...buildPayload(values), enabled: profile?.enabled ?? true },
        mode,
        timeout_seconds: Math.min(values.timeout_seconds, 30),
      });
      setProbeResult(result);
      setProbeStale(false);
    } catch (error) {
      if (typeof error === "object" && error !== null && "errorFields" in error) return;
      message.error(errorMessage(error));
    } finally {
      setTestingMode(null);
    }
  };

  const save = async () => {
    try {
      const values = await form.validateFields();
      setSaving(true);
      const payload = {
        ...buildPayload(values),
        enabled: profile?.enabled ?? true,
      };
      if (profile) {
        await api.updateModelProfile(profile.id, payload, profile.revision);
      } else {
        await api.createModelProfile(payload);
      }
      message.success(profile ? "模型配置已更新" : "模型配置已创建");
      await onSaved();
      onClose();
    } catch (error) {
      if (typeof error === "object" && error !== null && "errorFields" in error) return;
      message.error(errorMessage(error));
    } finally {
      setSaving(false);
    }
  };

  const jsonRule = {
    validator: (_: unknown, value: string) => {
      const error = validateJsonObject(value);
      return error ? Promise.reject(new Error(error)) : Promise.resolve();
    },
  };

  return (
    <Modal
      title={profile ? "编辑模型配置" : "新建模型配置"}
      open={open}
      onCancel={onClose}
      footer={
        <div className="modal-footer-split">
          <Space wrap>
            <Button
              loading={testingMode === "connectivity"}
              onClick={() => void testDraft("connectivity")}
            >
              仅测试连接
            </Button>
            <Button
              type="primary"
              ghost
              loading={testingMode === "model"}
              onClick={() => void testDraft("model")}
            >
              测试模型健康
            </Button>
          </Space>
          <Space>
            <Button onClick={onClose}>取消</Button>
            <Button type="primary" loading={saving} onClick={() => void save()}>
              保存
            </Button>
          </Space>
        </div>
      }
      width={840}
      destroyOnHidden
    >
      <Form
        form={form}
        layout="vertical"
        requiredMark="optional"
        onValuesChange={() => {
          if (probeResult) setProbeStale(true);
        }}
      >
        <Divider titlePlacement="left">模型信息</Divider>
        <Row gutter={16}>
          <Col span={12}>
            <Form.Item
              name="name"
              label="配置名称"
              rules={[{ required: true, message: "请输入配置名称" }]}
            >
              <Input maxLength={128} placeholder="例如：通用 DeepSeek 对话" />
            </Form.Item>
          </Col>
          <Col span={12}>
            <Form.Item
              name="model"
              label="上游模型 ID"
              rules={[{ required: true, message: "请输入模型 ID" }]}
            >
              <Input className="mono" maxLength={255} placeholder="deepseek-chat" />
            </Form.Item>
          </Col>
        </Row>
        <Row gutter={16}>
          <Col span={12}>
            <Form.Item name="model_type" label="模型类型" rules={[{ required: true }]}>
              <Select options={MODEL_TYPE_OPTIONS} onChange={changeType} />
            </Form.Item>
          </Col>
          <Col span={12}>
            <Form.Item name="protocol" label="调用协议" rules={[{ required: true }]}>
              <Select
                options={ALLOWED_PROTOCOLS[selectedType].map((value) => ({
                  value,
                  label: PROTOCOL_LABELS[value],
                }))}
              />
            </Form.Item>
          </Col>
        </Row>

        <Divider titlePlacement="left">连接信息</Divider>
        <Row gutter={16}>
          <Col span={12}>
            <Form.Item
              name="provider"
              label="供应商"
              rules={[{ required: true, message: "请输入供应商" }]}
            >
              <Input placeholder="openai / deepseek / custom" maxLength={64} />
            </Form.Item>
          </Col>
          <Col span={12}>
            <Form.Item name="auth_type" label="鉴权方式" rules={[{ required: true }]}>
              <Select
                options={[
                  { value: "bearer", label: "Bearer" },
                  { value: "none", label: "无鉴权" },
                ]}
              />
            </Form.Item>
          </Col>
        </Row>
        <Form.Item
          name="base_url"
          label="API Base URL"
          extra="包含 /v1 等版本前缀，不包含具体模型资源路径"
          rules={[{ required: true, message: "请输入 Base URL" }]}
        >
          <Input className="mono" placeholder="https://api.example.com/v1" />
        </Form.Item>
        <Row gutter={16}>
          <Col span={10}>
            <Form.Item
              name="api_key"
              label="API Key"
              dependencies={["auth_type"]}
              rules={[
                ({ getFieldValue }) => ({
                  validator: (_, value: string | undefined) =>
                    getFieldValue("auth_type") === "bearer" && !value?.trim()
                      ? Promise.reject(new Error("Bearer 鉴权需要 API Key"))
                      : Promise.resolve(),
                }),
              ]}
            >
              <Input.Password autoComplete="off" placeholder="sk-..." />
            </Form.Item>
          </Col>
          <Col span={7}>
            <Form.Item name="timeout_seconds" label="超时（秒）" rules={[{ required: true }]}>
              <InputNumber min={1} max={600} precision={0} className="w-full" />
            </Form.Item>
          </Col>
          <Col span={7}>
            <Form.Item name="max_retries" label="最大重试" rules={[{ required: true }]}>
              <InputNumber min={0} max={10} precision={0} className="w-full" />
            </Form.Item>
          </Col>
        </Row>
        <Form.Item name="headers" label="额外请求头（JSON 对象）" rules={[jsonRule]}>
          <Input.TextArea className="json-editor" rows={3} />
        </Form.Item>

        <Divider titlePlacement="left">
          默认参数与元数据 · {MODEL_TYPE_LABELS[selectedType]}
        </Divider>
        <Form.Item name="default_params" label="default_params" rules={[jsonRule]}>
          <Input.TextArea className="json-editor" rows={5} />
        </Form.Item>
        <Form.Item name="capabilities" label="capabilities（能力元数据）" rules={[jsonRule]}>
          <Input.TextArea className="json-editor" rows={3} />
        </Form.Item>
        <Form.Item name="metadata" label="metadata（扩展元数据）" rules={[jsonRule]}>
          <Input.TextArea className="json-editor" rows={3} />
        </Form.Item>
        <Form.Item name="description" label="备注">
          <Input.TextArea rows={2} maxLength={1000} />
        </Form.Item>
        {probeResult && (
          <Alert
            className="probe-result-alert"
            data-testid="health-probe-result"
            type={probeStale ? "warning" : probeAlertType(probeResult.status)}
            showIcon
            message={
              probeStale
                ? "配置已修改，以下测试结果已失效"
                : `${PROBE_MODE_LABELS[probeResult.mode]}：${HEALTH_STATUS_LABELS[probeResult.status]}`
            }
            description={
              <Space direction="vertical" size={2}>
                <span>
                  延迟 {probeResult.latency_ms} ms
                  {probeResult.http_status !== null && ` · HTTP ${probeResult.http_status}`}
                  {probeResult.error_code && ` · ${probeResult.error_code}`}
                </span>
                <span>{probeResult.message}</span>
              </Space>
            }
          />
        )}
      </Form>
    </Modal>
  );
}
