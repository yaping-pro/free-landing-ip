# free-landing-ip

[English](./README.md) | 简体中文

**已有 VPS 的情况下，零成本接入分级免费落地 IP：省心自动更新、Fail-Closed 断线防漏、低内存常驻、绝不侵入你原有的入口与订阅。**

> 当前状态：**v1.1.0（Public 正式发布）** — 路线 A 已在 `1 GB` VPS 实测通过；路线 B 官方 API 拉取与假标签反例已实测记录；新增 3 层离线 ASN 验真金字塔（`residential-asn-dataset` / `openasn` / `IPQuality`）与 5 档出口状态契约。详见 [`docs/benchmarks.md`](./docs/benchmarks.md)。

---

## 推荐分流逻辑

保留你现有的 VPS 入口（Hy2 / VLESS / Reality）、证书和客户端订阅不动，只挂载本机回环出口（`127.0.0.1:<port>`）并按风险分级分流：

```text
你的设备 ──▶ 你的 VPS（现有入口：Hy2 / VLESS / Reality）
              ├── 日常流量                   ──▶ VPS 直出（速度优先）
              ├── AI / X / Google / 注册验证 ──▶ 路线 A（URnetwork，1 个账号够用）
              │                                  或 路线 B（志愿者隧道，全网通）
              │                                  └─ 全挂时 REJECT（fail-closed，绝不漏 VPS 机房 IP）
              └── CF 系高风控盾大量备用       ──▶ 路线 C（Xray + ProxyIP 小池）
                                                 └─ 绝不作为敏感登录的唯一出口
```

- **日常流量** → 你的 VPS 直出（**速度优先**）
- **AI / X / Google / 注册验证** → **路线 A（URnetwork，1 个账号够用）** 或 **路线 B（志愿者隧道）**，全网通用且省心
- **只针对 CF 系盾需要大量备用** → 再补一小池 **路线 C（Xray + ProxyIP）**，**别把它当敏感登录的唯一出口**

---

## 三条可插拔出口路线

| 路线 | 实现原理 | 适合场景 | 核心限制 / 边界 | 状态 | 最近核实 |
|---|---|---|---|---|---|
| **[路线 A](./routes/route-a-urnetwork/)** | URnetwork 免费档 HTTPS CONNECT 托管代理 | AI / X / Google / 注册验证、低配小鸡首选（`lite`） | **30 GiB/天**（UTC `00:00` 刷新不结转）；**1 账号同时仅 1 条活出口**；经 Operator 终结 TLS；端口非固定 `443`（实测如 `7119`） | `Live Verified` | `2026-12-23` |
| **[路线 B](./routes/route-b-vpngate-tunnel/)** | VPN Gate 志愿者 OpenVPN 隧道 + 连后验国门禁 | 全网通、免注册额外账号（`standard`，适合有 Docker / ≥1G VPS） | 公共池拥挤、英国/香港等小池常缺节点；**必须连上后实测验国与剔除机房** | `Ready · Pending Live Test` | `2026-12-23` |
| **[路线 C](./routes/route-c-xray-proxyip/)** | 公开 ProxyIP 池 + Xray `freedom redirect` | CF 系高风控站大池冗余备用（`full`，轻量 Xray sidecar） | **仅 TLS SNI 转发（Mihomo 握不上手，须用 Xray）**；公开节点安全性不可控 | `Ready · Experimental` | `2026-12-23` |

---

## 设计亮点

1. **单核优先、低内存友好**：专为已有服务的 `512MB–1GB` VPS 设计。路线 A **零额外代理内核**；只有启用路线 C 时才拉起轻量 `xray` sidecar。
2. **零侵入挂载**：不改写你的生产订阅、不抢占你原有端口与证书，只提供 `127.0.0.1` 出口锚点与可直接复制/引入的 `sing-box` / `mihomo` 片段。
3. **真正的 Fail-Closed**：敏感组末项强制 `REJECT`（严禁 `DIRECT`/机房回落），域名强制远端解析，并默认拦截 `UDP:443`（QUIC）防止静默漏直出。
4. **Adapter 解耦自动更新**：路线 A（稳现役 + 掉线重绑）、路线 B（`min_keep=1` 保护）、路线 C（去重 + 风险门禁）各自独立生命周期，不硬揉一团脚本。
5. **30 秒只读体检 `doctor.py`**：一键查看三组出站状态、ASN/是否机房、内存占用，自带 `--redact` 自动打码方便提 Issue 与晒基准。

---

## 快速开始

```bash
git clone https://github.com/<your-username>/free-landing-ip.git
cd free-landing-ip

# 1. 只读预览（不安装、不改动系统）
bash install.sh --dry-run

# 2. 按内存与需求初始化本地配置与 systemd 模板（lite | standard | full）
bash install.sh --profile lite

# 3. 校验分流模板是否严格满足 Fail-Closed 门禁
python3 automation/verify-fail-closed.py

# 4. 只读体检（加 --redact 可安全脱敏输出）
python3 automation/doctor.py --redact
```

延伸阅读：
- [`docs/architecture-and-risks.md`](./docs/architecture-and-risks.md) — 架构、内存分档、隐私边界与禁用场景
- [`docs/selection-gates.md`](./docs/selection-gates.md) — 出口准入门禁、0 分防误杀与测量纪律
- [`docs/benchmarks.md`](./docs/benchmarks.md) — 脱敏实测基准表（待压测完成后填充）
- [`templates/`](./templates/) — `sing-box` 与 `mihomo` 分流模板骨架

---

## 诚实边界与不做什么

- 志愿者与公开出口**一定会掉线、会漂移**。本项目优化的是**快发现、稳切换、断线不漏真实 IP**，而非承诺永久静态家宽 IP。
- **不要**把共享/公开出口用于重要支付、银行风控、高敏感通信或要求 IP 长期固定不变的核心业务。
- 本仓库**不提供**账号、节点、订阅或免费 PaaS 中转教程。

---

## 致谢与许可

- [MIT License](./LICENSE)
- 上游方法论致谢（两仓库均为 MIT 许可）：
  - [`Jonnyhlkw/free-home-line`](https://github.com/Jonnyhlkw/free-home-line) — URnetwork 出口筛选、分级纯净门禁与 Fail-Closed 订阅纪律。
  - [`erick-hj010/vpngate-auto-sub`](https://github.com/erick-hj010/vpngate-auto-sub) — 自动化 JP/KR VPN Gate 收割、危险 OpenVPN 指令过滤与质量分档（路线 B 标杆参考）。
  - [`free-dam-man/homeline-residential-exit-skill`](https://github.com/free-dam-man/homeline-residential-exit-skill) — VPN Gate 热备池、连后验国门禁与 VPS 非侵入接入思路。
  - [`@404jsh`](https://x.com/404jsh) — 异构出口池化与 Xray `freedom redirect` + ProxyIP 公开总结。
