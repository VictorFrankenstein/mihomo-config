# 部署手册

## 1. 前置条件

- GitHub 仓库已推送（公开仓库即可，见 `docs/security.md`）。
- Sub-Store（<sub-store-host>）可访问 GitHub raw；collection `cc_subst` 已存在。
- OpenClash（<router>）内核为 mihomo（当前 `alpha-smart-gadf3ad0`），`enable_respect_rules=1`。

## 2. Sub-Store 侧

1. 新建「文件 / mihomo 配置 (mihomoConfig)」：
   - `sourceType=remote`，`url` = 本仓库模板的 raw 地址
     （`https://raw.githubusercontent.com/<owner>/<repo>/main/templates/mihomo-template.yaml`）。
   - 内容留空或由 remote 拉取。
2. 处理链添加「Add Proxies From Subscription」：
   - `sourceType=collection`，`sourceName=cc_subst`，`position=replace`。
3. 建 file 类型 token，拿到分享地址：
   `https://<sub-store-host>/share/file/<name>?token=<token>`。
4. 用 curl 验证返回包含注入后的节点与 `proxy-groups` / `rules`（模板里 `proxies: []` 已被替换）。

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

4. 验收：
   - 客户端（经 AdGuardHome :53）查询未知国外域名返回 `198.18.x.x`（fake-ip）。
   - 打开 mihomo debug 日志后访问未知国外域名，日志不应出现该域名的 `[DNS] resolve ...`，只出现 `match Match using <代理>`。
   - 访问国内域名应命中 `RULE-SET(ChinaDomain)` 或 `GEOIP(cn)` 走 DIRECT，且只由国内解析器解析。

## 4. 回滚

- 保留旧订阅配置（subconverter URL）与旧 `/etc/openclash/config/substore.yaml`；改回 `config_path` 与 `sub_convert=1` 后重启 OpenClash。
- 若只是 DNS 行为异常：临时把 `nameserver` 恢复为 OpenClash 默认（`enable_custom_dns=1` 或从模板移除 `dns` 段）即可退回原状。

## 5. 注意

- Sub-Store 拉 GitHub raw 的 `sourceType=remote` 语义在 2.46.1 前端枚举中存在（local/remote/subscription/collection/none），端到端尚未实测；首次部署先用 curl 验证 file share 返回内容。
- 模板 provider 由 mihomo 启动后自行下载；冷启动且节点未通时规则集可能拉取失败，仅剩 `MATCH` 兜底，属正常现象。
- AdGuardHome 的 `upstream_dns` 保持 `127.0.0.1:7874`；`bootstrap_dns` 当前为 Quad9，因 upstream 是 IP 不触发，可顺手改为国内 IP。
