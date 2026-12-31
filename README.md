# mihomo-config

自维护的 mihomo (Clash.Meta) 配置模板，用于 OpenClash 订阅链路：

- **结构自维护**：全局项、DNS、31 个 rule-provider、32 个策略组（ACL4SSR 结构 29 个 + 链式出口 3 个）、33 条规则，都在本仓库的模板里。
- **数据引用 ACL4SSR**：规则集 `.list` 直接指向 `ACL4SSR/ACL4SSR`，自动跟随上游更新，本仓库不复制规则内容。
- **节点不落库**：`proxies: []` 只是占位，运行时由 Sub-Store 的「Add Nodes From Subscription」从 collection 注入。
- **链式出口（可选，平时不启用）**：`🔗 入口` / `⏸ 不使用出口` / `🏠 出口` 三个组 + `proxy-providers.exit_nodes` 派生的 `⛓ <原名>` 克隆体（`dialer-proxy: 🔗 入口`）。未把 `🏠 出口` 选进流量组时，行为与单节点完全一致。
- **DNS 策略**：默认 `nameserver` 只保留国内解析器；走代理的 TCP 域名交给代理节点远端解析；走代理的 UDP 域名（mihomo 出站会先本地解析）经 `nameserver-policy` 按规则集逐条改走「经对应流量组出去的境外 DoH」（`1.1.1.1#<组名>`）；直连出站另走 `direct-nameserver`（国内四路）。

## 目录结构

```text
mihomo-config/
├─ README.md                     本文件：项目说明、目录结构、用法与约束
├─ .gitignore                    忽略生成物、本地覆盖配置、缓存与凭据文件
├─ .gitattributes                统一换行符（YAML / 脚本一律 LF）
├─ .githooks/
│  └─ pre-commit                 提交前调用 tools/check_secrets.py 扫描暂存文件
├─ templates/
│  └─ mihomo-template.yaml       唯一主模板（819 行）：dns / proxies 占位 / rule-providers / proxy-groups / rules
├─ docs/
│  ├─ architecture.md            链路与设计说明：数据流、OpenClash 生成配置时保留/覆盖哪些字段、DNS 设计
│  ├─ deployment.md              部署手册：Sub-Store「文件」+ GitHub raw + file token + OpenClash uci 改动与验收
│  └─ security.md                公开仓库隐私红线：哪些字段绝不能提交、扫描规则、git 历史注意事项
└─ tools/
   └─ check_secrets.py           无第三方依赖的敏感信息扫描器（pre-commit 与手动均可运行）
```

## 模板内容概览

| 段 | 内容 |
|---|---|
| 全局 | `mixed-port: 7890`、`mode: rule`、`allow-lan: false`、`ipv6: false`、`unified-delay`、`tcp-concurrent` |
| `proxies` | `[]` 占位，运行时替换为订阅节点 |
| `dns` | 默认国内：`nameserver` = DNSPod DoH (`1.12.12.12` / `120.53.53.53`) + UDP `223.5.5.5` / `119.29.29.29`；无 `fallback`；`proxy-server-nameserver` / `default-nameserver` 同为国内；`direct-nameserver` 同四路、`follow-policy: false`；`nameserver-policy` 把 8 个代理类规则集按流量组逐条指向 `https://1.1.1.1/dns-query#<对应组>`；精简版 `fake-ip-filter`（内网 / 国内服务 / NTP / STUN） |
| `rule-providers` | 31 个 ACL4SSR `.list`，`behavior: classical` + `format: text` + `interval: 86400` |
| `proxy-groups` | 32 个组：ACL4SSR 结构 29 个（`include-all-proxies` + `filter`，并加 `exclude-filter: "^⛓"` 把克隆体挡在自动/地区/奈飞/网易组外）+ 链式出口 3 个（`🔗 入口` / `⏸ 不使用出口` / `🏠 出口`） |
| `rules` | 31 条 `RULE-SET` + `GEOIP,CN,🎯 全球直连,no-resolve` + `MATCH,🐟 漏网之鱼` |

## 用法

1. 仓库推到 GitHub（公开即可，模板本身不含个人敏感信息，红线见 `docs/security.md`）。
2. Sub-Store 新建「文件 / mihomo 配置 (mihomoConfig)」，`sourceType=remote` 指向模板的 raw 地址；处理链只加「Add Nodes From Subscription」，`sourceType=collection`、`sourceName=cc_subst`、`position=replace`。不需要 Script Operator —— 链式克隆体由模板里的 `proxy-providers` 在 mihomo 侧派生。
3. 用 file token 生成 `/share/file/<名字>?token=…`，填进 OpenClash 订阅地址，并关闭 OpenClash 的订阅转换。
4. OpenClash 侧必须同时满足：`enable_custom_dns=0`、`custom_fakeip_filter=0`、`enable_respect_rules=1`（原因与步骤见 `docs/deployment.md`）。

## 链式出口（可选）

平时不启用；只有把某个流量组的成员从 `🚀 节点选择` 改选为 `🏠 出口` 时，该组流量才走链式。

```text
本机 → 🔗 入口 的选中项 → 🏠 出口 选中的 ⛓ 克隆体 → 目标
```

| 组 | 类型 | 默认 | 作用 |
|---|---|---|---|
| `🔗 入口` | select | `🚀 节点选择` | 前置跳；含 `🚀 节点选择` / `♻️ 自动选择` / `🚀 手动切换` / 6 个地区组 / `DIRECT`（选 `DIRECT` = 无入口） |
| `⏸ 不使用出口` | select | `🔗 入口` | 单成员包装组，避免「不选出口」与「选了入口组」混淆 |
| `🏠 出口` | select | `⏸ 不使用出口` | `proxies: [⏸ 不使用出口]` + `use: [exit_nodes]`（provider 克隆体）；不加 `DIRECT` |

- 克隆体由 mihomo 原生 `proxy-providers.exit_nodes` 派生：`type: file`，`path: config/substore.yaml`（OpenClash 下载的原始订阅文件，里面有 Sub-Store 注入的原始节点），`dialer-proxy: "🔗 入口"`，`override.additional-prefix: "⛓ "`。模板不含任何 URL 与 token。
- 克隆体不进 `proxies:`，所以 `include-all-proxies: true` 的组（手动切换 / 自动选择 / 地区组 / 奈飞 / 网易）天然看不到它们，不需要 `exclude-filter`。
- 防环：`🚀 节点选择` 不含 `🏠 出口`，否则 `出口 → 入口 → 节点选择 → 出口` 成环。
- 流量组（电报 / Ai / 油管 / 奈飞视频 / 巴哈姆特 / 国外媒体 / 漏网之鱼）里的 `🏠 出口` 排在 `🚀 节点选择` 之后，不提前。
- 默认状态（出口 = `⏸ 不使用出口`）下链路为 `🔗 入口 → 🚀 节点选择 → 🚀 手动切换 → 节点`，与未启用时一致。
- 节点增删后：OpenClash 刷新订阅 → mihomo 重启 → provider 重读同一份文件，克隆体自动跟随，无需改模板。

## 本地校验

```bash
# 敏感信息扫描（默认扫描已跟踪文件）
python tools/check_secrets.py

# 启用提交钩子
git config core.hooksPath .githooks
```

模板语法校验在路由器上用 mihomo 内核执行：

```sh
clash -t -d /tmp/tplcheck -f mihomo-template.yaml
```

## 约定

- 节点凭据（server / uuid / password / token）永不进仓库，模板只留 `proxies: []`。
- 不写 `hosts` / `external-controller` / `secret` / `tun`，这些交给 OpenClash 管理，也避免带出内网信息。
- 规则数据只引用 URL，不复制 `.list` 内容。
- 修改模板后必须重新用 mihomo `-t` 校验，再提交。

## 来源与许可

模板结构参考 `ACL4SSR/ACL4SSR` 的 `ACL4SSR_Online_Full.ini`（2026-12-29 版）翻译为 mihomo 原生语法；规则数据不随本仓库分发。本仓库暂未声明许可证。
