"""Guard conditional trades before the model can split them into other commands."""

import re

from app.contracts import conditional_order, notification_only

EXTENDED = re.compile(
    r"杠杆|槓桿|倍|逐仓|全仓|逐倉|全倉|合约|合約|张|張|数量|數量|"
    r"\d\s*[xX×]|\b(?:leverage\w*|contracts?|lots?|quantity|units?|"
    r"isolated|cross margin)\b",
    re.I,
)
RESEARCH = re.compile(r"回测|回測|历史验证|模拟|\b(?:backtest\w*|simulate)\b", re.I)
ZH = "请确认这笔条件单"
EN = "Please confirm this conditional order"


def requested(text):
    return conditional_order(
        re.sub(r"(?:调|改|设|设置|调整)(?:到|至)\s*\d+\s*倍", "", text)
    ) and not (notification_only(text) or RESEARCH.search(text))


def extended(text):
    return requested(text) and EXTENDED.search(text)


def clarify(question):
    if re.search(r"[一-鿿]", question):
        return (
            ZH + "的 Hyperliquid Testnet 永续市场代码、"
            "每张对应的实际数量或明确的美元名义金额、"
            "中间价达到或高于还是达到或低于哪个价格、杠杆倍数及全仓或逐仓、有效期和检查频率。"
            "只触发一次，可以吗？尚未创建任务、调杠杆或下单。"
        )
    return (
        EN + ". Which Hyperliquid Testnet perp, actual base quantity per contract "
        "or USD notional, mid price at or above or at or below what level, leverage "
        "and cross or isolated margin, expiry and polling interval? Trigger once only? "
        "No task, leverage change or order has been made."
    )
