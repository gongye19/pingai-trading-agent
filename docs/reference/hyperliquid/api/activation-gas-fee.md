# Activation gas fee

> [官方原文](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/activation-gas-fee) · [项目文档](../../README.md) · 2026-12-25
> 本项目仅使用测试网。原文示例可能指向主网。

New HyperCore accounts require 1 quote token (e.g., 1 USDC, 1 USDT) of fees for the first transaction which has the new account as destination address. This applies regardless of the asset being transfered to the new account. 

Unactivated accounts cannot send CoreWriter actions. Contract deployers who do not want this one-time behavior could manually send an activation transaction to the EVM contract address on HyperCore. 
