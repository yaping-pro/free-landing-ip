# free-landing-ip

[English](./README.md) | 简体中文

**别再让机房 IP 搞废你的 AI / 社媒账号了——不动现有订阅链接，给你的 VPS 或机场接上干净、免费、断线防漏的美 / 日 / 韩真家宽落地。**

* **仓库真实定位**：这是一套**非侵入式架构蓝图、路由模板、防漏校验门禁与脱敏实测基准**——不是一键托管代理，也不提供现成节点或订阅。
* **三条硬承诺**：原订阅链接不变 · 宁可断网绝不偷跑回机房 IP（Fail-Closed） · 专为 `512 MB–1 GB` 小鸡优化（**无需 Docker**）。

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="./docs/assets/architecture-dark.zh-CN.svg">
  <img alt="free-landing-ip 无 Docker 架构图" src="./docs/assets/architecture-light.zh-CN.svg" width="100%">
</picture>

---

## 1. 你是不是也踩过这 4 个坑？

| 真实痛点 | `free-landing-ip` 怎么解 | 直达入口 |
|---|---|---|
| **AI / X / Google 对机房 IP 风控、降智、弹验证** | 日常流量仍走 VPS 直出保速度，敏感域名切到经过四步验真的真家宽落地（`isRes=true`、`isBroadcast=false`、低欺诈分）。 | [3 分钟选型](#3-3-分钟选型我该抄哪份作业) |
| **免费节点一挂，客户端悄悄回漏脏机房 IP** | 三层防漏闸：出口组末尾锁死 `REJECT`（禁用 `DIRECT`）、远程 DNS 隔离、拦截 `UDP:443`（QUIC）。 | [`automation/verify-fail-closed.py`](./automation/verify-fail-closed.py) |
| **1 GB 小鸡装 Docker 或跑多套脚本直接 OOM** | 重活（筛选/打分）放到后台控制面；VPS 只留轻量回环锚点——`lite` 零额外内核，`standard` 仅 1 个静态 `mihomo`（`33.5–50.9 MiB`）。 | [`docs/architecture-and-risks.md`](./docs/architecture-and-risks.md) |
| **手里已有 VPS 或便宜机场，不想推倒重来** | 原订阅完全不动。通过独立 UUID 或 Profile 级 Mihomo JS 覆写脚本（`dialer-proxy`）链式接入，日韩主备 IP 物理互斥。 | [`byo-airport-extend.example.js`](./templates/mihomo/byo-airport-extend.example.js) |

> **还没有 VPS？** 一台免费入门级小鸡（如 **Google Cloud Always Free `e2-micro`** 级别节点）即可跑通 `lite` 方案。账号注册、绑卡与出站流量额度需自行把控。

---

## 2. 30 秒免环境体验

无需任何凭据、也不会改动你的 VPS，直接跑通离线防漏校验与路线 B 只读预览：

```bash
git clone https://github.com/yaping-pro/free-landing-ip.git
cd free-landing-ip
python3 automation/verify-fail-closed.py && python3 routes/route-b-vpngate-tunnel/fetch-vpngate.py --dry-run --countries US,JP,KR
```

预期输出：

```text
PASS: all templates satisfy fail-closed, DNS isolation, health-check IP literal, and QUIC block gates.
{
  "dry_run": true,
  "countries": ["US", "JP", "KR"],
  "limit_per_country": 8,
  "reminder": "Verify actual exit country & hosting=false AFTER connecting through the tunnel."
}
```

**从本地体验到真正用上（只需 3 步）：**
1. 运行 `bash install.sh --profile lite` 初始化 `~/.config/free-landing-ip/env`（**说明**：`install.sh` 仅创建本地配置与状态目录，不会自动部署代理内核）。
2. 按你的场景从 [`routes/`](./routes/) 与 [`templates/`](./templates/) 套用对应路线和路由模板。
3. 运行 `python3 automation/doctor.py --redact` 生成脱敏的出口与内存体检报告。

---

## 3. 3 分钟选型：我该抄哪份作业？

| 方案 / 组合 | 你能得到什么 | VPS 额外内存开销 | 关键边界 / 注意事项 | 文档入口 |
|---|---|---|---|---|
| **`lite`** *（默认推荐）* | **路线 A**（URnetwork 美国家宽） | **`0 MB` 额外内核**（复用现有 `sing-box` / `mihomo`） | `30 GiB/天`（UTC `00:00` 重置）；1 账号同时 1 活出口；非 `443` HTTPS 端口；经 Operator 终结 TLS | [`routes/route-a-urnetwork/`](./routes/route-a-urnetwork/) |
| **`standard`** | 路线 A + **路线 B**（VPN Gate 日韩 Top 5 粘性池） | **1 个静态 `mihomo` 二进制**（`33.5–50.9 MiB`，无 Docker，`OOMScoreAdjust=300`） | 志愿者节点会掉线，连后必须实测验国；宿主机有 `fake-ip` 时 DNS 须走 `#upstream` DoH | [`routes/route-b-vpngate-tunnel/`](./routes/route-b-vpngate-tunnel/) |
| **`full`** | 路线 A + B + **路线 C**（Xray + ProxyIP CF 池） | +1 个 Xray 旁路（空闲 **`5.29 MiB`**） | **仅限 Cloudflare 系流量（SNI 转发，非 CF 返回 `CODE:000`）**；严禁作为敏感登录唯一出口 | [`routes/route-c-xray-proxyip/`](./routes/route-c-xray-proxyip/) |
| **可选插件：便宜机场前置** | 保留高带宽便宜订阅，用 `dialer-proxy` 接干净落地 | **`0` 额外进程**（复用 `mihomo` 开 4 个回环端口） | 日韩池严格互斥（`#1,#3,#5` vs `#2,#4`）；单免费 URnetwork 账号共享 1 个 US 出口 | [`byo-airport-extend.example.js`](./templates/mihomo/byo-airport-extend.example.js) |

---

## 4. 实测成绩单（统一口径，已脱敏）

基于 `1 GB` VPS、**无 Docker 静态单 `mihomo v1.19.36`** 的公网 VLESS 端到端实测（`2026-12-30`）：

| 流量 / 出口 | 路线 | ASN / 运营商 | `IPPure` 欺诈分 | 真家宽 / 广播 | 端到端延迟 / 占用 |
|---|---|---|---|---|---|
| 日常流量 *（基线）* | VPS 直出 | 机房 | 机房（`hosting=true`） | `false` / `false` | **`0.085s`**（`204`，速度优先） |
| **🇺🇸 美国** | 路线 A（URnetwork） | `AS12271` Charter | **`3`** | **`true` / `false`** | `3.43s–4.42s`（直测 `204` `0.62s`），额外内核 **`0 MB`** |
| **🇯🇵 日本** | 路线 B（VPN Gate） | `AS4713` NTT DOCOMO | **`9`** | **`true` / `false`** | **`1.90s–2.54s`** *（从家网中转 `16.2s–18.6s` 压降 ~9x）* |
| **🇰🇷 韩国** | 路线 B（VPN Gate） | `AS4766` KT | **`2`** | **`true` / `false`** | **`3.45s–4.56s`** *（从 `TLS EOF` 彻底恢复）* |
| **CF 备用池** *（2026-12-27）* | 路线 C（Xray ProxyIP） | US Anycast | N/A（SNI 转发） | N/A | `11/12` 命中 CF `0.73s–1.37s`；非 CF `CODE:000`；内存 **`5.29 MiB`** |

> **双入口互斥池实测（`2026-12-30`）**：将单 `mihomo` 进程扩展为 4 个回环监听（`18084–18087`），总内存仅 **`33.5 MiB`**，且严格通过 IP 不重叠断言（`JP-PRI` `7 分` vs `JP-ALT` `3 分`；`KR-PRI` `2 分` vs `KR-ALT` `2 分`）。完整历史与早期对比见 [`docs/benchmarks.md`](./docs/benchmarks.md)。

---

## 5. 为什么比裸接免费节点稳得多？（3 个核心机制）

1. **宁断不漏（三层 Fail-Closed 闸）** — 所有干净出口都挂了就走 `REJECT`，绝不静默回退到机房 IP；DNS 强制远程解析并拦截 `UDP:443`（QUIC）。由 [`automation/verify-fail-closed.py`](./automation/verify-fail-closed.py) 自动断言。
2. **四步验真（拒绝“假家宽”）** — 先查 `IPPure`（真家宽、非广播、`score <= 25`），再交叉验证 `ip-api`（非机房、非代理），对照离线 ASN 库并 `10s` 二次复测；内置接口抖动保护，不会因一次超时误杀健康出口。详见 [`docs/selection-gates.md`](./docs/selection-gates.md)。
3. **零断连更新（SHA256 幂等）** — 控制面后台筛选后原子推送；只要配置哈希没变，日志输出 `NO_CHANGE_SKIP_RESTART`，不重启内核、不断开现有连接。

---

## 6. 生态定位与诚实边界

### 什么场景选我，什么场景选别人？

| 项目 | 最适合谁 | 核心差异 |
|---|---|---|
| [`Jonnyhlkw/free-home-line`](https://github.com/Jonnyhlkw/free-home-line) | 没有 VPS 的 0 预算玩家 | 免费 PaaS 中转 + URnetwork 多账号筛选 |
| [`erick-hj010/vpngate-auto-sub`](https://github.com/erick-hj010/vpngate-auto-sub) | 专攻日韩 VPN Gate 收割 | 成熟的粗筛与 OpenVPN 危险指令过滤 |
| [`0xkaka/home-egress-skill`](https://github.com/0xkaka/home-egress-skill) | 需要独立出口体检 CLI | 零依赖 `check-ip` 与漂移账本 |
| **`free-landing-ip`（本仓）** | **已有 VPS 或机场订阅的开发者** | **非侵入蓝图、三路线统一编排、无 Docker `1 GB` 小鸡数据面、CI 防漏门禁** |

### 不做什么与安全红线

* 志愿者与公开出口**一定会掉线、会漂移**。本项目优化的是**粘性稳定、快切换与断线防漏**，不承诺永久静态家宽 IP。
* **不要**将第三方托管代理或公开共享出口用于银行、支付风控或高敏感隐私通信。
* 本仓库**不提供**任何账号、节点或现成订阅。

---

## 7. 仓库地图与致谢

| 目录 | 作用 |
|---|---|
| [`routes/`](./routes/) | 路线 A（URnetwork）、路线 B（VPN Gate + 配置净化）、路线 C（Xray ProxyIP） |
| [`templates/`](./templates/) | `sing-box` 路由模板、`mihomo` 规则/订阅模板、便宜机场 JS 覆写脚本 |
| [`automation/`](./automation/) | `verify-fail-closed.py`、`doctor.py --redact`、`refresh.example.py`、`systemd/` 单元 |
| [`docs/`](./docs/) | [`benchmarks.md`](./docs/benchmarks.md)、[`architecture-and-risks.md`](./docs/architecture-and-risks.md)、[`selection-gates.md`](./docs/selection-gates.md) |
| [`tests/`](./tests/) | 路线 B 配置净化、快照合并与 Fail-Closed 门禁单元测试 |

* **许可协议**：[MIT License](./LICENSE)
* **上游方法论致谢（MIT）**：[`Jonnyhlkw/free-home-line`](https://github.com/Jonnyhlkw/free-home-line)、[`erick-hj010/vpngate-auto-sub`](https://github.com/erick-hj010/vpngate-auto-sub)、[`free-dam-man/homeline-residential-exit-skill`](https://github.com/free-dam-man/homeline-residential-exit-skill)、[`0xkaka/home-egress-skill`](https://github.com/0xkaka/home-egress-skill) 与 [`@404jsh`](https://x.com/404jsh)。

> 关键词：`sing-box` · `mihomo` · `clash` · `xray` · `residential-proxy` · `urnetwork` · `vpngate` · `vps` · `fail-closed` · `self-hosted`
