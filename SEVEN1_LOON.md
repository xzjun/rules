# Seven1 规则 → Loon list（自动更新）

把 [Seven1echo/Yaml](https://github.com/Seven1echo/Yaml) 的
`Seven1_Bypass_China.yaml` 与 `Seven1_Direct_Domain.yaml`
自动转换成 Loon 用的 `.list`，每天北京时间凌晨 03:23 由 GitHub Actions 检查上游并更新。

生成文件：

- `list/Seven1_Bypass_China.list`（大陆 IP 段，`IP-CIDR` / `IP-CIDR6`，带 `no-resolve`）
- `list/Seven1_Direct_Domain.list`（直连域名，`DOMAIN` / `DOMAIN-SUFFIX`）

## Loon 里使用

在 Loon 配置的 `[Remote Rule]` 段加入：

```ini
[Remote Rule]
https://raw.githubusercontent.com/xzjun/rules/main/list/Seven1_Direct_Domain.list, policy=DIRECT, tag=Seven1直连域名, enabled=true
https://raw.githubusercontent.com/xzjun/rules/main/list/Seven1_Bypass_China.list, policy=DIRECT, tag=Seven1大陆IP, enabled=true
```

顺序建议：放在广告拦截等 REJECT 订阅规则之后、代理类订阅规则之前。

上游项目为 MIT License，生成的 list 文件头保留了来源标注。
转换脚本在 `scripts/convert.py`，自动更新配置在 `.github/workflows/update.yml`。
