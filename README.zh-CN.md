# free-landing-ip

[English](./README.md) | 简体中文

**已有 VPS 的情况下，不用折腾 3 套仓库、也不怕漏出机房 IP：原订阅链接不变，零成本接入美 / 日 / 韩真家宽落地出口。**

> 当前状态：**v1.2.0（Public 正式发布）** — 控制面/数据面分离、`IPPure` 四步门禁、粘性 `fallback`、SHA256 幂等重启与 CI Fail-Closed 断言均已实测通过。以下数据均已脱敏（`--redact`）。

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="./docs/assets/architecture-dark.svg">
  <img alt="free-landing-ip v1.2.0 架构图" src="./docs/assets/architecture-light.svg" width="100%">
</picture>

---

## 实测脱敏战果（`2026-12-27`）

| 出口 | 路线 | ASN / 运营商 | **`IPPure` 欺诈分** | 真家宽 / 广播 | 占用 / 延迟 |
|---|---|---|---|---|---|
| 日常流量 | VPS 直出 | 机房 | `51` | `false` / `false` | **`0.085s`**（`204`） |
| **🇺🇸 美国** | 路线 A（URnetwork） | `AS12271` Charter Communications | **`5`** | **`true` / `false`** | `0.62s`（`204`），额外内核 `0 MB` |
| **🇯🇵 日本** | 路线 B（VPN Gate） | `AS4713` NTT OCN | **`0`（满分）** | **`true` / `false`** | 内网直连 `1.01s` / 公网 `3.36s` |
| **🇰🇷 韩国** | 路线 B（VPN Gate） | `AS4766` Korea Telecom (KT) | **`1`** | **`true` / `false`** | 容器总内存 **`24.23 MiB`**（JP+KR） |

*(幂等验收：配置无变化时日志输出 `NO_CHANGE_SKIP_RESTART`，容器 `StartedAt` 不变、零断连。详见 [`docs/benchmarks.md`](./docs/benchmarks.md)。)*

---

## 生态定位与竞品对比

| 项目 | 最适合谁 | 核心差异 |
|---|---|---|
| [`Jonnyhlkw/free-home-line`](https://github.com/Jonnyhlkw/free-home-line) | 没有 VPS 的 0 预算玩家 | 免费 PaaS 中转 + URnetwork 多账号抽卡 |
| [`erick-hj010/vpngate-auto-sub`](https://github.com/erick-hj010/vpngate-auto-sub) | 专攻日韩 VPN Gate 收割 | 最成熟的粗筛与 OpenVPN 危险指令过滤 |
| [`0xkaka/home-egress-skill`](https://github.com/0xkaka/home-egress-skill) | 需要独立出口体检 CLI | 零依赖 `check-ip` 与漂移账本 |
| **`free-landing-ip`（本仓）** | **已有 VPS 的开发者** | **原订阅不变、三路线统一编排、控制/数据面分离、`IPPure` 排位、粘性 `fallback`、CI Fail-Closed 门禁** |

---

## 推荐分流逻辑

保留你现有的 VPS 入口、TLS 证书与客户端订阅 URL，仅通过独立 UUID / 本机回环锚点（`127.0.0.1:<port>`）按风险分级分流：

- **日常流量** → 你的 VPS 直出（**速度优先**，实测 `0.085s`）
- **AI / X / Google / 注册验证** → **路线 A**（URnetwork，1 个免费账号 = `30 GiB/天`）或 **路线 B**（VPN Gate 日韩粘性 `fallback` 池），全挂时 **`REJECT`**（绝不漏机房 IP）
- **只针对 CF 系盾需要大量备用** → 再补一小池 **路线 C**（`Xray + ProxyIP`），**别把它当敏感登录的唯一出口**

### 新应用场景：便宜机场前置 + 互斥双活落地

手里已经有带宽不错的便宜订阅、但落地 IP 太脏？不用改任何原订阅，只需给第三方订阅绑一份 **Profile 级 Mihomo JS 覆写脚本**（[`templates/mihomo/byo-airport-extend.example.js`](./templates/mihomo/byo-airport-extend.example.js)），用 `dialer-proxy` 拼接干净出口：

- **日韩 IP 严格互斥（防单志愿者下线全挂）**：同一控制面 Top 5 按奇偶切分为 **Primary（`#1, #3, #5`）** 供 VPS 原订阅、**ALT（`#2, #4`）** 供独立 UUID 供机场前置链式接入——单 `mihomo` 进程（仅 **`33.5 MiB`**）承载 4 个回环监听，实测 `ASSERT_JP_DISJOINT=True`、`ASSERT_KR_DISJOINT=True`（`IPPure` 欺诈分 `2–7`）。
- **防回环 & Fail-Closed**：绝不把干净落地组塞回前置 `select` 组（避免自环）；落地组只放 `REJECT` 兜底，不混入机场直出。
- **诚实边界**：单免费 URnetwork 账号仍受 `1` 活出口限制（US 为入口双活、出口共享，想互斥需第 2 个账号）；接入前请确认前置节点放行非 `443` 端口（如 `7143`）与 `4443`。

---

## 还没有 VPS？

一台免费入门级小鸡（例如 **Google Cloud Always Free `e2-micro`** 级别节点）即可跑通 **`lite` 配置**（路线 A + 无 Docker 的静态路线 B 旁路）。账号注册与绑卡验证需自行完成，可自行查阅官方文档或到 X 搜索申请教程，并注意免费额度的出站流量限制。

---

## 30 秒免环境 Demo

克隆后无需任何凭据或改动 VPS，直接跑通离线门禁与只读预览：

```bash
git clone https://github.com/yaping-pro/free-landing-ip.git
cd free-landing-ip
python3 automation/verify-fail-closed.py && python3 routes/route-b-vpngate-tunnel/fetch-vpngate.py --dry-run --countries US,JP,KR
```

完整上手：

```bash
bash install.sh --dry-run              # 仅预览
bash install.sh --profile lite         # lite | standard | full
python3 automation/doctor.py --redact  # 只读出口与内存体检
```

---

## 三条可插拔出口路线

| 路线 | 实现原理 | 适合场景 | 核心限制 / 边界 | 状态 |
|---|---|---|---|---|
| **[路线 A](./routes/route-a-urnetwork/)** | URnetwork 免费 HTTPS 托管代理 | 美国家宽、低配小鸡首选（`lite`） | **`30 GiB/天`**（UTC `00:00` 刷新）；**1 账号同时 1 活出口**；经 Operator 终结 TLS；非 `443` 端口（如 `7119`） | `Live Verified` |
| **[路线 B](./routes/route-b-vpngate-tunnel/)** | VPN Gate OpenVPN + Mihomo `v1.19.36` | 日韩粘性 `fallback` 池 | 宿主机有 `fake-ip` 时 DNS 须走 `#upstream` DoH；**连后必须实测验国** | `Live Verified` |
| **[路线 C](./routes/route-c-xray-proxyip/)** | ProxyIP 池 + Xray `freedom redirect` | CF 系盾备用池（`full`，**`5.29 MiB` 内存**） | **仅 TLS SNI 转发（CF `0.73–1.37s`，非 CF `CODE:000`）**；公开节点安全性不可控 | `Live Verified (CF-Only)` |

---

## 诚实边界与不做什么

- 志愿者与公开出口**一定会掉线、会漂移**。本项目优化的是**粘性稳定、快发现、零断连幂等与断线防漏**，不承诺永久静态家宽 IP。
- **不要**把共享/公开出口用于重要支付、银行风控或高敏感通信。
- 本仓库**不提供**账号、节点或现成订阅。

## 致谢与许可

- [MIT License](./LICENSE)
- 上游方法论致谢（均为 MIT 许可）：[`Jonnyhlkw/free-home-line`](https://github.com/Jonnyhlkw/free-home-line)、[`erick-hj010/vpngate-auto-sub`](https://github.com/erick-hj010/vpngate-auto-sub)、[`free-dam-man/homeline-residential-exit-skill`](https://github.com/free-dam-man/homeline-residential-exit-skill)、[`0xkaka/home-egress-skill`](https://github.com/0xkaka/home-egress-skill) 与 [`@404jsh`](https://x.com/404jsh)。
