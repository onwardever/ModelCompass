import { Button, Layout, Menu, Space, Typography } from "antd";
import { Link, Navigate, Route, Routes, useNavigate } from "react-router-dom";
import { ModelProfilesPage } from "./pages/ModelProfilesPage";

export function ModelCompassApp() {
  const navigate = useNavigate();
  return (
    <Layout className="app-shell">
      <Layout.Sider width={232} theme="light" className="app-sider">
        <Link to="/model-profiles" className="brand" aria-label="ModelCompass 首页">
          <span className="brand-mark">M</span>
          <span>
            <strong>ModelCompass</strong>
            <small>模型配置中心</small>
          </span>
        </Link>
        <Menu
          mode="inline"
          selectedKeys={["model-profiles"]}
          items={[{ key: "model-profiles", label: "模型配置" }]}
          onClick={() => void navigate("/model-profiles")}
        />
        <div className="sider-footer">API First · v0.5.0</div>
      </Layout.Sider>
      <Layout>
        <Layout.Header className="app-header">
          <div>
            <Typography.Title level={4}>一份配置，多应用共用</Typography.Title>
            <Typography.Text type="secondary">按 Profile ID 获取完整运行时配置</Typography.Text>
          </div>
          <Space>
            <Button href="/model-compass/docs" target="_blank">
              Swagger API
            </Button>
            <Button href="/model-compass/openapi.json" target="_blank">
              OpenAPI
            </Button>
          </Space>
        </Layout.Header>
        <Layout.Content className="app-content">
          <Routes>
            <Route path="/" element={<Navigate to="/model-profiles" replace />} />
            <Route path="/model-profiles" element={<ModelProfilesPage />} />
            <Route path="*" element={<Navigate to="/model-profiles" replace />} />
          </Routes>
        </Layout.Content>
      </Layout>
    </Layout>
  );
}
