# Hyperliquid 接口与测试网

[文档首页](../README.md) · [任务摘要](brief.md)

**只在 Hyperliquid 测试网执行交易。** 测试网不支持的资产可以模拟，界面须明确标注。下方官方文档和 OpenAPI 文件保留了上游的主网示例，使用时请核对域名。不要把私钥、助记词或令牌写进 Git、日志或 AI 会话。

[Testnet 能力与验收对照](../modules/execution.md#testnet-能力与验收对照)列出 PingAI 当前可用范围、隔离测试证据及缺口。下表用于查找上游接口。

## 按开发任务查找

| 要做的事 | 本地文档 | 关键字段或操作 |
| --- | --- | --- |
| 确认网络和账户条件 | [API 总览](hyperliquid/api.md) · [测试币领取条件](hyperliquid/onboarding/testnet-faucet.md) · [账户激活](hyperliquid/api/activation-gas-fee.md) | 公开行情无需钱包。官方领币页要求同地址有主网入金记录，未注明最低金额。 |
| 识别可交易资产 | [永续合约](hyperliquid/api/info-endpoint/perpetuals.md) · [现货](hyperliquid/api/info-endpoint/spot.md) · [资产 ID](hyperliquid/api/asset-ids.md) | 从测试网的 `meta` 和 `spotMeta` 读取映射。 |
| 获取报价和历史数据 | [Info 查询](hyperliquid/api/info-endpoint.md) · [K 线](hyperliquid/api/info-endpoint.md#candle-snapshot) | `allMids`、`l2Book`、`candleSnapshot` |
| 监听价格、订单和成交 | [WebSocket 连接](hyperliquid/api/websocket.md) · [订阅](hyperliquid/api/websocket/subscriptions.md) · [心跳](hyperliquid/api/websocket/timeouts-and-heartbeats.md) | `trades`、`orderUpdates`、`userFills`。断线重连后用 Info 补查。 |
| 校验订单并签名 | [术语](hyperliquid/api/notation.md) · [价格与数量精度](hyperliquid/api/tick-and-lot-size.md) · [签名](hyperliquid/api/signing.md) · [Nonce 与 API 钱包](hyperliquid/api/nonces-and-api-wallets.md) | 查询用户数据用实际账户地址，注意区分签名地址。 |
| 下单、撤单和核实成交 | [Exchange](hyperliquid/api/exchange-endpoint.md) · [订单状态](hyperliquid/api/info-endpoint.md#query-order-status-by-oid-or-cloid) · [WebSocket 请求](hyperliquid/api/websocket/post-requests.md) | 区分挂单和成交。请求超时后，先用 `oid` 或 `cloid` 查状态再决定是否重试。 |
| 排查失败 | [错误响应](hyperliquid/api/error-responses.md) · [频率与用户限制](hyperliquid/api/rate-limits-and-user-limits.md) | 检查响应体中的每笔订单结果，HTTP 200 也可能包含拒单。 |

### 测试网命令行示例

| 用途 | 测试网地址 |
| --- | --- |
| 公开行情及账户查询 | `POST https://api.hyperliquid-testnet.xyz/info` |
| 签名交易操作 | `POST https://api.hyperliquid-testnet.xyz/exchange` |
| 实时数据 | `wss://api.hyperliquid-testnet.xyz/ws` |

用 curl 读取测试网中间价，无需密钥，也不会提交订单。

```sh
curl -fsS https://api.hyperliquid-testnet.xyz/info \
  -H 'Content-Type: application/json' \
  --data '{"type":"allMids"}'
```

用已安装的 wscat 连接测试网，连接成功后在交互提示符下粘贴下一段 JSON。

```sh
wscat -c wss://api.hyperliquid-testnet.xyz/ws
```

```json
{"method":"subscribe","subscription":{"type":"trades","coin":"ETH"}}
```

**30 天回测**可先取 1 小时 K 线，30 天共 720 根。官方接口只保留最近 5,000 根，5 分钟粒度需要 8,640 根，单靠这个接口无法覆盖整段时间。请求时间戳用毫秒，按时间窗口分批取数，去重并检查缺口，只用已收盘的 K 线。

## SDK 与接口定义

[官方 Python SDK 使用说明](hyperliquid/python-sdk/README.md) · [MIT 许可](hyperliquid/python-sdk/LICENSE.md) · [固定版本源码与示例](https://github.com/hyperliquid-dex/hyperliquid-python-sdk/tree/8d8e554faf30b53be91deb69679aba4ee8cdf626)

SDK 仓库中的 OpenAPI YAML 只覆盖部分查询，默认服务器为主网。下列文件保留了原始相对路径，便于工具解析引用。

[中间价](hyperliquid/python-sdk/api/info/allmids.yaml) · [资产行情](hyperliquid/python-sdk/api/info/assetctxs.yaml) · [K 线](hyperliquid/python-sdk/api/info/candle.yaml) · [订单簿](hyperliquid/python-sdk/api/info/l2book.yaml) · [用户状态](hyperliquid/python-sdk/api/info/userstate.yaml) · [公共类型](hyperliquid/python-sdk/api/components.yaml)

## 其他官方参考

[Core 接口](hyperliquid/api/core-endpoint.md) · [延迟优化](hyperliquid/api/optimizing-latency.md) · [优先费](hyperliquid/api/priority-fees.md) · [USDC](hyperliquid/api/usdc.md) · [HIP-1/2](hyperliquid/api/deploying-hip-1-and-hip-2-assets.md) · [HIP-3](hyperliquid/api/hip-3-deployer-actions.md) · [HIP-4](hyperliquid/api/hip-4-deployer-actions.md)

资料于 2026-12-25 从 [Hyperliquid 官方目录](https://hyperliquid.gitbook.io/hyperliquid-docs/llms.txt) 的 API 分支及测试网领币页归档。各页顶部可回到官方原文。离线版将 GitBook 标签页展开为普通 Markdown，调整了内部链接。接入前请核对上游变更。
