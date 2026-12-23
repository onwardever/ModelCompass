import { Alert, Button, Drawer, Spin, Typography } from "antd";
import { useEffect, useState } from "react";
import { api, errorMessage } from "../api/client";
import type { ModelProfileRuntimeConfig, ModelProfileSummary } from "../api/types";

interface ConfigPreviewProps {
  profile: ModelProfileSummary | null;
  onClose: () => void;
}

export function ConfigPreview({ profile, onClose }: ConfigPreviewProps) {
  const [config, setConfig] = useState<ModelProfileRuntimeConfig | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const json = config ? JSON.stringify(config, null, 2) : "";

  useEffect(() => {
    if (!profile) return;
    let active = true;
    setLoading(true);
    setError(null);
    setConfig(null);
    api
      .getModelProfileRuntimeConfig(profile.id)
      .then((value) => {
        if (active) setConfig(value);
      })
      .catch((reason: unknown) => {
        if (active) setError(errorMessage(reason));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [profile]);

  return (
    <Drawer title="模型配置配置预览" open={Boolean(profile)} onClose={onClose} width={680}>
      {loading && <Spin />}
      {error && <Alert type="warning" showIcon message="当前配置不可分发" description={error} />}
      {config && (
        <>
          <div className="preview-toolbar">
            <Typography.Text copyable={{ text: json }}>复制完整 JSON</Typography.Text>
          </div>
          <pre className="json-preview" data-testid="config-json">
            {json}
          </pre>
        </>
      )}
      {!loading && !error && !config && <Button onClick={onClose}>关闭</Button>}
    </Drawer>
  );
}
