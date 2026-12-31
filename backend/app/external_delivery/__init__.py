"""外部投递通道（4.22.0）：真实 SMTP 发信与签名 HTTPS 网关。

拆分：channels（目录/配置校验/就绪/通道存取）、transports（SMTP/HTTPS）、
packets（附件与 CSV）、delivery（幂等投递编排）；本文件作为稳定导入门面。

边界：
- SMTP 只证明邮件服务器受理，不证明对方已读；状态用 `accepted`，不用 `delivered`。
- 签名网关只证明对端返回 2xx 并给出回执；税局/银行是否真正入账，以持牌通道
  的官方回执为准，本系统不伪造申报成功或支付成功。
- 没有密钥、没有启用、没有服务商地址时一律 fail-closed，不静默降级成本地成功。
"""

from __future__ import annotations

from .channels import (
    CHANNEL_SPECS,
    channel_list,
    delete_channel,
    list_channels,
    normalize_config,
    normalize_secret,
    readiness,
    save_channel,
)
from .delivery import deliver
from .transports import test_channel

__all__ = [
    "CHANNEL_SPECS",
    "channel_list",
    "delete_channel",
    "deliver",
    "list_channels",
    "normalize_config",
    "normalize_secret",
    "readiness",
    "save_channel",
    "test_channel",
]
