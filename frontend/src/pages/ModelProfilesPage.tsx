import {
  App as AntApp,
  Button,
  Card,
  Input,
  Popconfirm,
  Select,
  Space,
  Switch,
  Table,
  Tag,
  Tooltip,
  Typography,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import { useCallback, useEffect, useState } from "react";
import { api, errorMessage } from "../api/client";
import type { ModelProfile, ModelProfileSummary, ModelType, Protocol } from "../api/types";
import { ConfigPreview } from "../components/ConfigPreview";
import { HealthDrawer } from "../components/HealthDrawer";
import { ModelProfileForm } from "../components/ModelProfileForm";
import { HEALTH_STATUS_COLORS, HEALTH_STATUS_LABELS } from "../domain/health";
import { MODEL_TYPE_LABELS, MODEL_TYPE_OPTIONS, PROTOCOL_LABELS } from "../domain/protocols";

export function ModelProfilesPage() {
  const [items, setItems] = useState<ModelProfileSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [keyword, setKeyword] = useState("");
  const [enabled, setEnabled] = useState<boolean | undefined>();
  const [modelType, setModelType] = useState<ModelType | undefined>();
  const [protocol, setProtocol] = useState<Protocol | undefined>();
  const [loading, setLoading] = useState(false);
  const [formOpen, setFormOpen] = useState(false);
  const [editing, setEditing] = useState<ModelProfile | null>(null);
  const [preview, setPreview] = useState<ModelProfileSummary | null>(null);
  const [healthProfile, setHealthProfile] = useState<ModelProfileSummary | null>(null);
  const { message } = AntApp.useApp();

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await api.listModelProfiles({
        page,
        page_size: pageSize,
        keyword,
        enabled,
        model_type: modelType,
        protocol,
      });
      setItems(data.items);
      setTotal(data.total);
    } catch (error) {
      message.error(errorMessage(error));
    } finally {
      setLoading(false);
    }
  }, [enabled, keyword, message, modelType, page, pageSize, protocol]);

  useEffect(() => {
    void load();
  }, [load]);

  const toggle = async (record: ModelProfileSummary, value: boolean) => {
    try {
      await api.updateModelProfile(record.id, { enabled: value }, record.revision);
      message.success(value ? "模型配置已启用" : "模型配置已停用");
      await load();
    } catch (error) {
      message.error(errorMessage(error));
    }
  };

  const remove = async (record: ModelProfileSummary) => {
    try {
      await api.deleteModelProfile(record.id, record.revision);
      message.success("模型配置已删除");
      await load();
    } catch (error) {
      message.error(errorMessage(error));
    }
  };

  const edit = async (record: ModelProfileSummary) => {
    try {
      const profile = await api.getModelProfile(record.id);
      setEditing(profile);
      setFormOpen(true);
    } catch (error) {
      message.error(errorMessage(error));
    }
  };

  const columns: ColumnsType<ModelProfileSummary> = [
    {
      title: "模型配置",
      dataIndex: "name",
      width: 240,
      render: (value: string, record) => (
        <Space direction="vertical" size={2}>
          <Typography.Text strong>{value}</Typography.Text>
          <span className="mono">{record.model}</span>
        </Space>
      ),
    },
    {
      title: "供应商",
      dataIndex: "provider",
      width: 120,
      render: (value: string) => <Tag>{value}</Tag>,
    },
    {
      title: "类型",
      dataIndex: "model_type",
      width: 150,
      render: (value: ModelType) => <Tag color="geekblue">{MODEL_TYPE_LABELS[value]}</Tag>,
    },
    {
      title: "协议 / 端点",
      dataIndex: "protocol",
      width: 270,
      render: (value: Protocol, record) => (
        <Space direction="vertical" size={2}>
          <span>{PROTOCOL_LABELS[value]}</span>
          <span className="mono">{record.endpoint}</span>
        </Space>
      ),
    },
    {
      title: "健康状态",
      dataIndex: "health",
      width: 150,
      render: (_, record) => {
        const brief = record.health;
        return (
          <Space direction="vertical" size={0}>
            <Tag color={HEALTH_STATUS_COLORS[brief.status]}>
              {HEALTH_STATUS_LABELS[brief.status]}
            </Tag>
            {brief.revision_outdated ? (
              <Typography.Text type="warning" className="health-hint">
                配置已变更
              </Typography.Text>
            ) : brief.stale ? (
              <Typography.Text type="secondary" className="health-hint">
                数据待更新
              </Typography.Text>
            ) : null}
          </Space>
        );
      },
    },
    { title: "版本", dataIndex: "revision", width: 80, render: (value: number) => `r${value}` },
    {
      title: "启用",
      dataIndex: "enabled",
      width: 90,
      render: (value: boolean, record) => (
        <Switch checked={value} onChange={(checked) => void toggle(record, checked)} />
      ),
    },
    {
      title: "操作",
      key: "actions",
      width: 300,
      render: (_, record) => (
        <Space>
          <Tooltip title={record.enabled ? "查看应用实际获取的完整配置" : "停用配置不可分发"}>
            <Button type="link" disabled={!record.enabled} onClick={() => setPreview(record)}>
              预览
            </Button>
          </Tooltip>
          <Button type="link" onClick={() => setHealthProfile(record)}>
            健康
          </Button>
          <Button type="link" onClick={() => void edit(record)}>
            编辑
          </Button>
          <Popconfirm
            title="删除此模型配置？"
            description="所有引用此配置 ID 的应用将无法再获取配置"
            okText="删除"
            cancelText="取消"
            onConfirm={() => void remove(record)}
          >
            <Button type="link" danger>
              删除
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  return (
    <>
      <div className="page-heading">
        <div>
          <Typography.Title level={2}>模型配置</Typography.Title>
          <Typography.Text type="secondary">
            自包含的模型与连接配置，一张配置可被多个 AI 应用共同引用
          </Typography.Text>
        </div>
        <Button
          type="primary"
          size="large"
          onClick={() => {
            setEditing(null);
            setFormOpen(true);
          }}
        >
          新建模型配置
        </Button>
      </div>
      <Card className="page-profile">
        <div className="table-toolbar">
          <Input.Search
            placeholder="搜索配置、模型或供应商"
            allowClear
            onSearch={(value) => {
              setKeyword(value);
              setPage(1);
            }}
          />
          <Select
            placeholder="全部类型"
            allowClear
            style={{ width: 170 }}
            options={MODEL_TYPE_OPTIONS}
            onChange={(value: ModelType | undefined) => {
              setModelType(value);
              setPage(1);
            }}
          />
          <Select
            placeholder="全部协议"
            allowClear
            style={{ width: 230 }}
            options={Object.entries(PROTOCOL_LABELS).map(([value, label]) => ({ value, label }))}
            onChange={(value: Protocol | undefined) => {
              setProtocol(value);
              setPage(1);
            }}
          />
          <Select
            placeholder="全部状态"
            allowClear
            style={{ width: 130 }}
            options={[
              { value: true, label: "已启用" },
              { value: false, label: "已停用" },
            ]}
            onChange={(value: boolean | undefined) => {
              setEnabled(value);
              setPage(1);
            }}
          />
        </div>
        <Table
          rowKey="id"
          loading={loading}
          columns={columns}
          dataSource={items}
          scroll={{ x: 1400 }}
          pagination={{
            current: page,
            pageSize,
            total,
            showSizeChanger: true,
            showTotal: (count) => `共 ${count} 条`,
            onChange: (nextPage, nextSize) => {
              setPage(nextPage);
              setPageSize(nextSize);
            },
          }}
        />
      </Card>
      <ModelProfileForm
        open={formOpen}
        profile={editing}
        onClose={() => setFormOpen(false)}
        onSaved={load}
      />
      <ConfigPreview profile={preview} onClose={() => setPreview(null)} />
      <HealthDrawer
        profile={healthProfile}
        onClose={() => setHealthProfile(null)}
        onChanged={load}
      />
    </>
  );
}
