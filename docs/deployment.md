# 部署手册

## 1. 前置条件

- GitHub 仓库已推送（公开仓库即可，见 `docs/security.md`）。
- Sub-Store（<sub-store-host>）可访问 GitHub raw；collection `cc_subst` 已存在。
- OpenClash（<router>）内核为 mihomo（当前 `alpha-smart-gadf3ad0`），`enable_respect_rules=1`。

## 2. Sub-Store 侧

1. 新建「文件 / mihomo 配置 (mihomoConfig)」：
   - 类型 `mihomoConfig`，`sourceType=remote`，`url` = 本仓库模板的 raw 地址
     （`https://raw.githubusercontent.com/<owner>/<repo>/main/templates/mihomo-template.yaml`）。
   - `content` 留空；`mode` 留空（`mode=proxy` 会把模板当节点列表解析，不适用）。
   - 建议 `noCache=true`，否则 Sub-Store 资源缓存（默认 3600s）可能让 GitHub 更新延迟生效。
2. 处理链添加「Add Nodes From Subscription」（后端类型名 `Add Proxies From Subscription Operator`），参数：
   - `sourceType=collection`，`sourceName=cc_subst`，`position=replace`（`includeUnsupportedProxy` 按需）。
   - 该操作符仅对 `mihomoConfig` / `mihomoProfile` 生效：解析模板 YAML → 把 collection 产出的 mihomo 节点写入 `proxies` 字段 → 重新 dump。
   - **不要加 Script Operator**。链式克隆体由模板里的 `proxy-providers.exit_nodes` 在 mihomo 侧派生（`type: file`、`path: config/substore.yaml`、`dialer-proxy: 🔗 入口`、`override.additional-prefix: "⛓ "`），Sub-Store 侧只需「模板链接 + Add Proxies From Subscription」。
   - 验证：`/api/file/<name>` 输出中 `proxies` 只有原始节点（无 `⛓`、无 `dialer-proxy`），模板含 `proxy-providers:` 与 `exit_nodes`。
3. 建 file 类型 token（`type=file`、`name=<文件名>`），拿到分享地址：
   `https://<sub-store-host>/share/file/<name>?token=<token>`。
4. 用 curl 验证返回包含注入后的节点与 `proxy-groups` / `rules`（模板里 `proxies: []` 已被替换）。

**已实测（2026-12-30，113 上用数据副本起临时实例，未动线上数据）**：
- 模板放本地 HTTP 作为 remote 源 + 上述操作符 → `GET /share/file/<name>?token=…` 返回 **HTTP 200 / 45,987 字节**；
- 输出结构完整：`proxies`（已注入，含 3 个 tuic）、`dns`（nameserver 仅国内、无 fallback、`GEOIP,CN,…,no-resolve`）、31 个 `rule-providers`、29 个 `proxy-groups`、33 条 `rules`；无 `_subName` 等内部字段；
- 输出与请求 UA 无关（`curl` 与 `clash.meta` 取回内容逐字节一致）；
- 输出在 117 上 `clash -t` 通过；113 → `raw.githubusercontent.com` 实测 200（0.2s）。

## 3. OpenClash 侧

1. 订阅配置里把订阅地址改为上面的 file share URL，关闭该订阅的「订阅转换」（`sub_convert='0'`）。
2. 关闭会覆盖模板的开关：

```sh
uci set openclash.config.enable_custom_dns='0'
uci set openclash.config.custom_fakeip_filter='0'
uci set openclash.config.enable_respect_rules='1'
uci commit openclash
```

3. 在 LuCI 订阅页更新配置（或重启 OpenClash），检查生成的 `/etc/openclash/substore.yaml`：

```sh
grep -A16 '^dns:' /etc/openclash/substore.yaml
# 期望：nameserver 只有 1.12.12.12 / 120.53.53.53 / 223.5.5.5 / 119.29.29.29
#       无 fallback、无 8.8.8.8 / 1.1.1.1
grep -n 'GEOIP,CN' /etc/openclash/substore.yaml
# 期望：GEOIP,CN,...,no-resolve
```

4. **链式 provider 的本地文件（必需，一次性配置）**：OpenClash 的 `/etc/init.d/openclash` Step 3 末尾会无条件把每个 `proxy-providers` 的 `path` 改写成 `./proxy_provider/<basename>`（模板里的 `config/substore.yaml` 变成 `./proxy_provider/substore.yaml`），但不复制文件。因此要在 OpenClash 已有的自定义覆写钩子 `/etc/openclash/custom/openclash_custom_overwrite.sh`（在路径改写之前执行，参数 `$1` 是当前处理后的临时配置）里追加：

```sh
# 链式出口 provider：把当前配置复制到 proxy_provider/，供 exit_nodes provider 读取（只读 proxies: 字段）
if [ -n "$1" ] && [ -f "$1" ]; then
   mkdir -p /etc/openclash/proxy_provider
   cp -f "$1" /etc/openclash/proxy_provider/substore.yaml
fi
```

   - 放在脚本 `exit 0` 之前；改完刷新订阅，确认 `/etc/openclash/proxy_provider/substore.yaml` 存在且含 `proxies:`。
   - 另外订阅的 `de_ex_keyword`（如 `官网`）会被 OpenClash 自动写成 provider 的 `exclude-filter`，属正常；若节点名含该关键字会被克隆体排除。
5. 验收：
   - 客户端（经 AdGuardHome :53）查询未知国外域名返回 `198.18.x.x`（fake-ip）。
   - 打开 mihomo debug 日志后访问未知国外域名，日志不应出现该域名的 `[DNS] resolve ...`，只出现 `match Match using <代理>`。
   - 访问国内域名应命中 `RULE-SET(ChinaDomain)` 或 `GEOIP(cn)` 走 DIRECT，且只由国内解析器解析。

## 4. 链式出口验收（可选功能）

1. 刷新后 `clash -t` 通过；`/proxies` 中 `🏠 出口` 的 `all` = `⏸ 不使用出口` + 全部 `⛓` 克隆（来自 provider）；`🚀 手动切换` / `♻️ 自动选择` / 地区组 `all` 中无 `⛓`（provider 节点不进 `proxies:`）。
   - provider 读的是 `/etc/openclash/proxy_provider/substore.yaml`（模板写 `config/substore.yaml`，被 OpenClash 改写为 `./proxy_provider/substore.yaml`；由自定义覆写钩子复制生成）。若 `🏠 出口` 只有 `⏸ 不使用出口`，先检查该文件是否存在、是否含 `proxies:`，以及钩子是否放在 `exit 0` 之前。
2. 默认状态（`🏠 出口=⏸ 不使用出口`、`🔗 入口=🚀 节点选择`）：`/connections` 与日志与未启用时一致，出口 IP 不变。
3. 单跳：`🔗 入口=DIRECT`、`🏠 出口=⛓ <某节点>`、某流量组选 `🏠 出口` → 日志 `using <组>[⛓ <某节点>]`，出口 IP = 该节点出口。
4. 两跳：`🔗 入口=♻️ 自动选择`、`🏠 出口=⛓ <另一节点>` → `/connections` 同时出现外层 `["⛓ <出口>","🏠 出口","<流量组>"]` 与内层 `["<入口节点>","♻️ 自动选择","🔗 入口"]`。
5. 测完把 `🔗 入口` 改回 `🚀 节点选择`、`🏠 出口` 改回 `⏸ 不使用出口`、流量组改回原选择。
6. 注意 OpenClash 生成的 `substore.yaml` 监听端口带 `authentication`（见文件内 `authentication:`），本机用 `curl -x http://127.0.0.1:<mixed-port> -U <user>:<pass>` 测试；`port` / `socks-port` 不是 mixed 端口。

## 5. 回滚

- 保留旧订阅配置（subconverter URL）与旧 `/etc/openclash/config/substore.yaml`；改回 `config_path` 与 `sub_convert=1` 后重启 OpenClash。
- 若只是 DNS 行为异常：临时把 `nameserver` 恢复为 OpenClash 默认（`enable_custom_dns=1` 或从模板移除 `dns` 段）即可退回原状。

## 6. 注意

- Sub-Store `sourceType=remote` 的 mihomoConfig 文件已在 2.46.1 实测通过（见第 2 节）；线上实例需设置 `SUB_STORE_FRONTEND_BACKEND_PATH` 才能执行操作符（现网已配置，否则报“脚本操作…必须设置 SUB_STORE_FRONTEND_BACKEND_PATH”）。
- OpenClash `sub_convert=0` 路径：直接下载订阅 URL → `clash -t` 校验 → `yaml_sub_validate` 检查 `proxies`/`proxy-providers` 字段 → `yml_change.sh` 覆写。模板输出满足全部三项。
- 模板 provider 由 mihomo 启动后自行下载；冷启动且节点未通时规则集可能拉取失败，仅剩 `MATCH` 兜底，属正常现象。
- AdGuardHome 的 `upstream_dns` 保持 `127.0.0.1:7874`；`bootstrap_dns` 当前为 Quad9，因 upstream 是 IP 不触发，可顺手改为国内 IP。
