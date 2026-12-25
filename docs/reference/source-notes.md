# 数据源核查记录

[文档首页](../README.md) · [数据源配置](../modules/sources/README.md)

本地参考项目以各自仓库为根记录相对路径，便于核对。只参考架构和行为，未复制原项目代码、企业资料或凭据。

| 参考项目 | 已核对的文件 | 借鉴与注意事项 |
| --- | --- | --- |
| alpha-skills / quantdinger | `examples/us_data_yfinance.py`、`backend_api_python/app/data_sources/us_stock.py` | 前者批量下载并显式设置 auto_adjust，后者调用 Ticker.history。统一层需要明确原始价与复权价 |
| digital-oracle | `digital_oracle/providers/{prices,yahoo,stooq,edgar,treasury}.py` | 统一价格查询与返回值。StooqProvider 实际委托 Yahoo，不能作为独立灾备或第二份证据 |
| OpenAlice | `src/domain/news/config.ts` | 参考按来源开关和 RSS 轮询。政策案例收窄到美联储货币政策分类 |
| us-equity-data-platform | `src/us_equity_data_platform/vintage.py` | ALFRED 按当时数据修订回放。日级修订时间仍不能证明小时级可用性 |
| ir-intelligence | `docs/DATA_SOURCES.md`、`backend/src/index.ts`、`backend/src/gateway/mock-research-adapter.ts` | 借鉴研究工作流。其入口使用 createMockResearchAdapters，不能据此判定实际连通性 |
| ir-intelligence | `backend/src/planning/source-policy.ts`、`backend/src/gateway/source-gateway.ts` | 参考来源授权、主备和交叉核验、按权限隔离缓存、幂等与任务合并。当前项目默认付费集合为空 |

**只读抽查（2026-12-25，香港）**　Hyperliquid 测试网 ETH 从 11 月 25 日 15:00 至 12 月 25 日 15:00 的左闭右开区间返回 720 个不同的完整小时起点，缺口 0。Fed 货币政策 RSS 可解析，返回 15 个条目。财政部 2025 年收益率 XML 样本返回 249 条记录。只证明这些请求当时可用，不保证未来覆盖或生产稳定性。未发单，未访问用户钱包，未发起付费研究、Yahoo 抓取、SEC 或 FRED 实际请求。
