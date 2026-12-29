# 公开仓库隐私红线

本仓库计划公开托管在 GitHub。模板按设计只含：全局项、公共 DNS、组名、规则行、ACL4SSR URL。**节点信息与家庭网络信息来自运行时注入，绝不进仓库。**

## 1. 敏感字段清单

| 类别 | 敏感度 | 规则 |
|---|---|---|
| `proxies:` 里的 server / uuid / password / 节点名 | 致命 | 绝不提交；模板只写 `proxies: []` |
| 订阅 URL / token、Sub-Store file token、subconverter `api_access_token` | 致命 | 只留在运行环境 |
| `external-controller` + `secret` | 高 | 不写；由 OpenClash 管理 |
| 真实主机 IP / 域名（VPS IP、路由器 LAN IP、个人域名） | 高 | 文档用 `<sub-store-host>` / `<router>` 占位 |
| `dns` 中的内网地址、`hosts`、`dhcp://` | 高 | 只写公共 DNS；不抄运行时配置 |
| 私有域名、私有网段规则（`10.0.0.0/8` 细分等） | 中 | 不写 |
| `tun` / `listeners` / `routing-mark` | 低 | 不写 |
| 组名、规则、ACL4SSR URL、7890、`mode` | 无 | 可公开 |
| Git 元数据（作者邮箱、仓库名、历史提交） | 中 | 用 GitHub noreply 邮箱；历史提交不可撤回 |

## 2. 提交前扫描

```bash
# 手动扫描全部已跟踪文件
python tools/check_secrets.py

# 只扫描暂存区（pre-commit 同款）
python tools/check_secrets.py --staged

# 启用钩子
git config core.hooksPath .githooks
```

扫描规则（见 `tools/check_secrets.py`）：`server:` / `uuid:` / `password:` / `token=` / `secret:` 等键值、订阅分享 URL、`10.` / `192.168.` / `172.16-31.` 私有网段、`proxies:` 段内出现真实节点字段。

## 3. 习惯

- 绝不从运行中的 `/etc/openclash/*.yaml` 或 `/tmp/substore.yaml` 复制内容进仓库——那是生成物，带全部节点凭据。
- 不在文档、commit message、issue 里贴真实 IP、域名、token。
- 若误提交：先删文件并重写历史（`git filter-repo`），再轮换对应凭据（节点密码、token、secret）；仅删 commit 不够。
