# Railway 部署准备

[启动说明](../../README.md) · [开发规范](../../AGENTS.md)

当前已提交部署配置，尚未创建云服务。首次上线只需从同一 GitHub 仓库建立两个独立服务。配置文件路径从仓库根目录填写，详见 [Railway 单仓库部署](https://docs.railway.com/guides/monorepo)和[配置文件说明](https://docs.railway.com/reference/config-as-code)。

| 服务 | Root Directory | Config File | 环境变量 | 健康检查 |
| --- | --- | --- | --- | --- |
| api | `/backend` | [`/backend/railway.toml`](../../backend/railway.toml) | `PORT=8000` | `/api/v1/status` |
| web | `/frontend` | [`/frontend/railway.toml`](../../frontend/railway.toml) | `API_BASE_URL=http://api.railway.internal:8000` | `/` |

1. 两个服务均使用 Railpack。先部署 api，开启[私有网络](https://docs.railway.com/guides/private-networking)，核实实际域名与端口。若名称不同，调整 web 的服务端变量。只有 web 生成公开域名。
2. 选择已通过 CI 的提交。首次准备阶段关闭自动部署，避免推送直接改变在线演示。部署前核对环境和费用，禁止配置主网钱包或把敏感变量暴露给浏览器。
3. 在 Demo mode 中检查 API status、API network 和 Order routing 依次为 Connected、Testnet 和 Disabled。web 的 HTTP 200 仅代表页面可用，必须再核对 API 联通。异常时回退到前一个验证过的部署并复查状态。
4. 有持久化功能后再接入 PostgreSQL、迁移及备份。有订阅和对账任务后再从后端代码单独启动 Worker，保持单一调度归属。当前没有这两个运行依赖。
