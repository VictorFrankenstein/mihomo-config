# 链路与设计说明

## 1. 数据流

```text
Sub-Store (<sub-store-host>, v2.46.1)
  ├─ 4 个上游订阅 (VT_US / NCloud / Zgo_US / CloudCone_US)
  ├─ collection: cc_subst (Quick Setting + Sort)
  ├─ file: mihomoConfig, sourceType=remote → GitHub raw 拉本仓库模板
  │        处理链: Add Proxies From Subscription (collection=cc_subst, position=replace)
  │        （无 Script Operator；克隆体由 mihomo 的 proxy-providers 在路由器侧派生）
  └─ /share/file/<name>?token=…  → 返回完整配置（proxies 已注入）
            │
            ▼
OpenClash (<router>, Mihomo Meta alpha-smart-gadf3ad0)
  └─ 下载订阅 → /etc/openclash/config/*.yaml → yml_change.sh 改写 → /etc/openclash/substore.yaml → mihomo 运行
            │
            ▼
AdGuardHome :53 → 127.0.0.1:7874 (mihomo DNS) → 国内解析器 / 代理节点远端解析
```

非 Clash 客户端继续用 `/share/col/cc_subst/<target>` 拿节点列表，不共用 file share 的 URL。

## 2. 为什么模板可以放在上游 / 由 OpenClash 保留

- Sub-Store 2.46.1 原生输出（`/share/col/:name/:target`）只有节点，没有 `proxy-groups` 和 `rules`。
- 它的「文件 / mihomo 配置 (mihomoConfig)」类型 + `Add Proxies From Subscription` 操作符可以把 collection 节点注入模板的 `proxies` 字段，因此完整配置可以由上游产出，117 不再需要本地 subconverter 那一跳。
- OpenClash 生成配置时（`/usr/share/openclash/yml_change.sh`）：
  - `enable_custom_dns=0` 且 `append_wan_dns=0` 时，不改写 `dns.nameserver` / `dns.fallback`；仅当模板 `nameserver` 为空才填默认值（`[114,119,8.8.8.8,1.1.1.1]` + Cloudflare/Google DoH）。
  - 模板提供 `proxy-server-nameserver` / `default-nameserver` 时不会被默认值覆盖。
  - `custom_fakeip_filter=1` 时会把 `/etc/openclash/custom/openclash_custom_fake_filter.list`（179 行，含国外域名）`unshift` 进模板的 `fake-ip-filter`；因此部署时必须置 `0`，以模板自带列表为准。
  - `enhanced-mode`、`fake-ip-range`、`listen`、`respect-rules` 始终由 OpenClash 从 uci 覆盖写入。

## 3. DNS 设计（2026-12-30，2026-12-31 补充 UDP 解析路径）

目标：本地不查询任何国外 DNS；走代理的国外域名由代理节点远端解析；国内域名走国内解析。

- `enhanced-mode: fake-ip`：客户端拿到 `198.18.0.0/16` 假地址，mihomo 按域名匹配规则后把域名原样交给节点。
- `nameserver` 仅国内：`https://1.12.12.12/dns-query`、`https://120.53.53.53/dns-query`、`223.5.5.5`、`119.29.29.29`；不配置 `fallback`。
- `GEOIP,CN,🎯 全球直连,no-resolve`：未知域名不再为匹配 GEOIP 触发本地解析，直接落到 `MATCH → 🐟 漏网之鱼` 走代理。
  - 取舍：不在 `ChinaDomain.list` 里的 CN 长尾域名会走代理；IP 字面量连接仍按 `GEOIP,CN` 直连。
- `fake-ip-filter` 只保留内网、国内账号/音乐/视频/银行、NTP、STUN；国外服务域名一律不列，避免被国内 DNS 解析。
- `proxy-server-nameserver` 用国内解析器解析节点域名（节点 bootstrap 必需，不涉及用户访问的域名）。
- `respect-rules: true` 下，DNS 上游连接按规则走：国内解析器命中 `GEOIP,CN` → DIRECT。
- **UDP 路径例外**：mihomo 的 UDP 出站（vless/vmess/trojan/anytls/hysteria2/tuic/ss 等）在 `ListenPacketContext` 里先调 `Base.ResolveUDP` 本地解析目标域名，再按 IP 发包；因此走代理的 UDP 目标域名（STUN、QUIC 等）仍会查本地 `nameserver`。修复（2026-12-31 改为按组绑定）：`nameserver-policy` 把 8 个代理类规则集逐条指向承载它们的流量组——
  - `rule-set:proxygfwlist` → `1.1.1.1#🚀 节点选择`、`telegram` → `#📲 电报消息`、`ai,openai` → `#💬 Ai平台`、`youtube` → `#📹 油管视频`、`netflix` → `#🎥 奈飞视频`、`bahamut` → `#📺 巴哈姆特`、`proxymedia` → `#🌍 国外媒体`
  - 这样 DoH 查询与流量走同一个组的同一个节点，GeoDNS 返回的 IP 对这条流量天然一致，不再需要手动调整「DNS 出口」；组内换节点两边同步切换
  - 顺序即优先级（`resolver.go` `matchPolicy` 取第一条命中）：`proxygfwlist` 含 `youtube`/`openai`/`netflix`/`telegram` 的 keyword/suffix，必须排在专用规则集之后，否则会抢走它们的域名（2026-12-31 实测：排第一时 `www.youtube.com` 的 DoH 走的是 `#🚀 节点选择` 而非 `#📹 油管视频`）
- **直连出站专用解析器**：`direct-nameserver` = 国内四路 + `direct-nameserver-follow-policy: false`。`executor.go updateDNS` 中 `DirectResolver` 仅在 `direct-nameserver` 非空时创建（`dns/resolver.go:624`），非空时 `DirectHostResolver = DirectResolver`，direct 出站的 TCP/UDP 解析只走这里、不经过 policy。因此任何策略组切到 `DIRECT` 都不会触发「经代理 DoH 打 1.1.1.1」而失败；不配该项则 direct 出站回落主解析器、受 policy 影响。
- **已知边界**：`nameserver-policy` 按域名/规则集匹配，不感知策略组当前选择。直连类规则集（`chinadomain`、`chinamedia`、`apple`、`microsoft` 等）对应的组被手动切成代理时，这些规则集域名的 UDP 仍查国内 `nameserver`；命中 `MATCH`（`🐟 漏网之鱼`）的未知域名同理。收编办法：`rules` 加 `DOMAIN-SUFFIX,example.com,<组>` 与 `nameserver-policy` 加 `"+.example.com": ["https://1.1.1.1/dns-query#<组>"]` 两处成对修改，改完刷新配置（重建 resolver、清掉旧污染缓存）。注意 `fake-ip-filter` 里的域名不要加进 policy——它们由主解析器直接解析、不走 outbound，组为 DIRECT 时会踩到 1.1.1.1 直连不可达。

## 4. 与 ACL4SSR Online Full 的差异

| 原 ini | 模板 |
|---|---|
| `select .*` 枚举全部节点 | `include-all-proxies: true` |
| 正则成员（地区组、网易音乐、奈飞节点） | `include-all-proxies: true` + `filter: "(港\|HK\|…)"` |
| 规则集语法 `ruleset=` | `rule-providers`（`behavior: classical` + `format: text`）+ `RULE-SET` 规则 |
| `GEOIP,CN` 默认会触发解析 | 追加 `no-resolve`，配合 fake-ip 避免本地 DNS 泄露 |

## 5. 链式出口设计（2027-01-01，2027-01-01 改为 provider 派生）

目标：在不改变日常「节点 = 入口」操作习惯的前提下，允许给某个流量组额外挂一个落地出口；未选用时零影响；模板与仓库不含任何 token，Sub-Store 侧不配置脚本。

- **机制**：mihomo 的 `dialer-proxy`。`B.dialer-proxy: A` 表示 `本机 → A → B → 目标`。字段只能写在节点（proxy）上，指向的名字可以是策略组；`config/utils.go validateDialerProxies` 只校验名字存在与 proxy 链成环，不检查策略组引用关系，组间成环只能在运行时发生，因此必须靠模板结构避免。
- **三个组**：
  - `🔗 入口`（select）：`🚀 节点选择`（默认）/ `♻️ 自动选择` / `🚀 手动切换` / 6 个地区组 / `DIRECT`。选 `DIRECT` = 无入口，克隆体退化为普通单节点。
  - `⏸ 不使用出口`（select，单成员 `🔗 入口`）：作为 `🏠 出口` 的默认项，语义是「不启用出口，跟随入口」。
  - `🏠 出口`（select）：`proxies: [⏸ 不使用出口]` + `use: [exit_nodes]`；不加 `DIRECT`。
- **克隆体（mihomo 原生，无脚本）**：模板顶层 `proxy-providers.exit_nodes`：
  ```yaml
  proxy-providers:
    exit_nodes:
      type: file
      path: config/substore.yaml     # 模板写的路径；OpenClash Step 3 会改写为 ./proxy_provider/substore.yaml
      interval: 3600
      dialer-proxy: "🔗 入口"
      override:
        additional-prefix: "⛓ "
  ```
  OpenClash 的 `/etc/init.d/openclash` 在 Step 3 末尾无条件把每个 `proxy-providers` 的 `path` 改写成 `./proxy_provider/<basename>` 但不复制文件；因此在 `/etc/openclash/custom/openclash_custom_overwrite.sh`（路径改写之前执行，`$1` 为当前临时配置）里追加 `cp -f "$1" /etc/openclash/proxy_provider/substore.yaml`，详见 `deployment.md` §3.4。复制的是当前处理后的配置，provider 只读其中 `proxies:` 字段，所以不会递归。
  源码依据（mihomo Alpha）：`adapter/provider/parser.go` 的 `proxyProviderSchema.DialerProxy`；`adapter/provider/provider.go:440` 对 provider 内每个节点 `mapping["dialer-proxy"] = dialerProxy`；`adapter/provider/override.go` 的 `overrideSchema` 支持 `additional-prefix`。文件里就是 Sub-Store 注入后的原始节点（`proxies:` 字段）。
- **为什么不用 Sub-Store 脚本**：脚本版（对每个节点复制并写 `dialer-proxy`）也能用，但每次渲染都依赖 Sub-Store 的 Script Operator 配置；provider 版把克隆逻辑完全放进模板，Sub-Store 只保留「模板链接 + Add Proxies From Subscription」两个动作。最初还试过「克隆体进 `proxies:` + `exclude-filter: "^⛓"`」，provider 版下克隆体不在 `proxies:`，`include-all-proxies`（只收 `proxies:`，见 `config/config.go:915/948` 的 `AllProxies`/`AllProviders` 分开收集）天然看不到它们，`exclude-filter` 已全部删除。
- **为什么不把节点也放 provider（URL 源）**：`proxy-providers` 的 `type: http` 需要把 collection 分享 URL（含 token）写进模板；本仓库是公开仓库，token 入仓即泄露节点。所以节点注入仍留在 Sub-Store，provider 只读路由器本地文件（路径不含任何秘密）。
- **防环**：`🚀 节点选择` 不放 `🏠 出口`（否则 `出口 → ⏸ → 入口 → 节点选择 → 出口`）。
- **流量组接入**：电报 / Ai / 油管 / 奈飞视频 / 巴哈姆特 / 国外媒体 / 漏网之鱼 7 个组，在 `🚀 节点选择` 之后加 `🏠 出口`（不提前排序）。
- **验证（117，2027-01-01）**：
  - 临时实例（自引用 provider）：`🏠 出口` 62 个 `⛓` 克隆、`🚀 手动切换` 0 个；单跳 `入口=DIRECT` → 出口 IP 88.135.155.61；两跳 `入口=♻️ 自动选择`（`🇺🇸 zgo 美国 03`）→ `/connections` 外层 `["⛓ 🇺🇸 vt_CN2 美国 01","🏠 出口","🐟 漏网之鱼"]`、内层 `["🇺🇸 zgo 美国 03","♻️ 自动选择","🔗 入口"]`。
  - 生产（provider 版，03:42 刷新后）：`🏠 出口` 62 个 `⛓`、自动组 0 个；默认选择链未变；单跳 `入口=DIRECT` → 日志 `🐟 漏网之鱼[⛓ 🇺🇸 vt_CN2 美国 01]`、出口 IP 88.135.155.61；两跳 `入口=♻️ 自动选择`（`🇭🇰 ncloud 香港 08`）→ 外层 `["⛓ 🇺🇸 vt_CN2 美国 01","🏠 出口","🐟 漏网之鱼"]`、内层 `["🇭🇰 ncloud 香港 08","♻️ 自动选择","🔗 入口"]`；恢复默认后出口 IP 88.135.155.61。
  - 脚本版时期也验证过换出口：`⛓ 🇭🇰 ncloud 香港 07` → 出口 IP 112.120.48.158。
- **已知边界**：OpenClash 落盘时把 emoji 写成 YAML `\U0001F517` 转义（解析等价，不影响运行）；`🎥 奈飞节点` 仍匹配 0 个节点回退 COMPATIBLE（未处理）；`nameserver-policy` 的 `#组名` 在查询时按该组当前选择递归解析，流量组选 `🏠 出口` 时 DoH 走同一条链；但没有 policy 条目的 `🐟 漏网之鱼`（MATCH）与直连类规则集 UDP 域名仍走国内解析器（见 §3）。

## 6. 约束

- 模板不含 `hosts`、`external-controller`、`secret`、`tun`、`listeners`，这些由 OpenClash 管理。
- `proxies: []` 永远是占位；节点注入由 Sub-Store 在运行时完成。
- 规则数据只引用 ACL4SSR URL，不复制 `.list` 内容，因此上游规则更新自动生效，组定义与规则顺序由本仓库维护。
