#!/usr/bin/env python3
"""
把 Seven1echo/Yaml 的两个规则 yaml 转成 .list（classical 格式）：

    DOMAIN,example.com
    DOMAIN-SUFFIX,example.com
    IP-CIDR,1.0.1.0/24,no-resolve
    IP-CIDR6,2400:3200::/32,no-resolve

用法：
    python scripts/convert.py                  # 从上游下载并生成 list/*.list
    python scripts/convert.py --local a.yaml a.list   # 转换本地文件（测试用）
"""

import argparse
import ipaddress
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import yaml

# 上游源文件（Seven1echo/Yaml, MIT License）
SOURCES = {
    "Seven1_Bypass_China": (
        "https://raw.githubusercontent.com/Seven1echo/Yaml/"
        "refs/heads/main/rules/Seven1_Bypass_China.yaml"
    ),
    "Seven1_Direct_Domain": (
        "https://raw.githubusercontent.com/Seven1echo/Yaml/"
        "refs/heads/main/rules/Seven1_Direct_Domain.yaml"
    ),
}

OUT_DIR = Path(__file__).resolve().parent.parent / "list"

# 规则条数低于这个数视为上游异常，拒绝覆盖旧文件
MIN_RULES = 100

# 类型别名 -> list 格式的标准写法
TYPE_ALIASES = {
    "DOMAIN": "DOMAIN",
    "DOMAIN-SUFFIX": "DOMAIN-SUFFIX",
    "DOMAIN_SUFFIX": "DOMAIN-SUFFIX",
    "DOMAINSUFFIX": "DOMAIN-SUFFIX",
    "DOMAIN-KEYWORD": "DOMAIN-KEYWORD",
    "DOMAIN_KEYWORD": "DOMAIN-KEYWORD",
    "DOMAIN-REGEX": "DOMAIN-REGEX",
    "IP-CIDR": "IP-CIDR",
    "IPCIDR": "IP-CIDR",
    "IP_CIDR": "IP-CIDR",
    "IP-CIDR6": "IP-CIDR6",
    "IPCIDR6": "IP-CIDR6",
    "IP_CIDR6": "IP-CIDR6",
    "IP-ASN": "IP-ASN",
    "GEOIP": "GEOIP",
    "GEOSITE": "GEOSITE",
}


def normalize(rule_type: str, value: str) -> str | None:
    """把一条 (类型, 值) 规范化成 list 行，无法识别时返回 None。"""
    rule_type = TYPE_ALIASES.get(str(rule_type).strip().upper())
    value = str(value).strip().strip('"').strip("'")
    if not rule_type or not value:
        return None

    if rule_type in ("DOMAIN", "DOMAIN-SUFFIX"):
        # yaml 里后缀写成 "+.example.com"，list 里要去掉 "+."
        if value.startswith("+."):
            value = value[2:]
            rule_type = "DOMAIN-SUFFIX"
        elif value.startswith("*."):
            value = value[2:]
            rule_type = "DOMAIN-SUFFIX"
        value = value.rstrip(".").lower()
        if not value or " " in value or "/" in value:
            return None
        return f"{rule_type},{value}"

    if rule_type in ("IP-CIDR", "IP-CIDR6"):
        try:
            net = ipaddress.ip_network(value, strict=False)
        except ValueError:
            return None
        rule_type = "IP-CIDR6" if net.version == 6 else "IP-CIDR"
        # no-resolve：避免为了匹配 IP 规则先做 DNS 解析
        return f"{rule_type},{net},no-resolve"

    return f"{rule_type},{value}"


def infer_plain(value: str) -> str | None:
    """没有类型标注的纯值（域名或 IP 段）时自动推断类型。"""
    value = str(value).strip()
    if not value or value.startswith("#"):
        return None
    if "," in value:  # 已经是 TYPE,value 形式
        t, _, v = value.partition(",")
        return normalize(t, v.split(",")[0])
    try:
        net = ipaddress.ip_network(value, strict=False)
        return normalize("IP-CIDR6" if net.version == 6 else "IP-CIDR", value)
    except ValueError:
        pass
    if value.startswith("+.") or value.startswith("*."):
        return normalize("DOMAIN-SUFFIX", value)
    return normalize("DOMAIN", value)


def extract(data) -> list[str]:
    """兼容几种 yaml 结构，提取出 list 行（去重、保序）。"""
    lines: list[str] = []
    seen: set[str] = set()

    def add(line: str | None):
        if line and line not in seen:
            seen.add(line)
            lines.append(line)

    def walk(node, inherited_type=None):
        if isinstance(node, dict):
            node_type = node.get("type", inherited_type)
            if "payload" in node:
                for item in node["payload"] or []:
                    if isinstance(item, (dict, list)):
                        walk(item, node_type)
                    elif node_type:
                        add(normalize(node_type, item))
                    else:
                        add(infer_plain(item))
                return
            for key, val in node.items():
                if key == "type":
                    continue
                # sing-box 风格：domain_suffix: [...] / ip_cidr: [...]
                walk(val, key if isinstance(val, list) else node_type)
        elif isinstance(node, list):
            for item in node:
                if isinstance(item, (dict, list)):
                    walk(item, inherited_type)
                elif inherited_type and str(inherited_type).strip().upper() in TYPE_ALIASES:
                    add(normalize(inherited_type, item))
                else:
                    add(infer_plain(item))
        elif isinstance(node, str):
            add(infer_plain(node))

    walk(data)
    return lines


def render(name: str, source_url: str, lines: list[str]) -> str:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    header = [
        f"# {name}.list",
        f"# Source: {source_url}",
        "# Upstream: Seven1echo/Yaml (MIT License), auto-converted by GitHub Actions",
        f"# Updated: {now}",
        f"# Total: {len(lines)}",
        "",
    ]
    return "\n".join(header + lines) + "\n"


def download(url: str, retries: int = 3) -> str:
    last_err = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": "yaml-to-list-converter"}
            )
            with urllib.request.urlopen(req, timeout=60) as resp:
                return resp.read().decode("utf-8")
        except Exception as e:  # noqa: BLE001 - 重试后统一报错
            last_err = e
            time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"下载失败 {url}: {last_err}")


def convert_text(name: str, source_url: str, text: str) -> str:
    lines = extract(yaml.safe_load(text))
    if len(lines) < MIN_RULES:
        raise RuntimeError(
            f"{name} 只解析出 {len(lines)} 条规则（<{MIN_RULES}），"
            "疑似上游结构变化，已中止以免覆盖旧文件"
        )
    return render(name, source_url, lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--local", nargs=2, metavar=("INPUT_YAML", "OUTPUT_LIST"))
    args = parser.parse_args()

    if args.local:
        src, dst = map(Path, args.local)
        text = src.read_text(encoding="utf-8")
        lines = extract(yaml.safe_load(text))
        dst.write_text(render(src.stem, str(src), lines), encoding="utf-8")
        print(f"{src} -> {dst}: {len(lines)} 条")
        return 0

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for name, url in SOURCES.items():
        content = convert_text(name, url, download(url))
        out = OUT_DIR / f"{name}.list"
        out.write_text(content, encoding="utf-8")
        count = content.count("\n") - 6
        print(f"{name}: {count} 条 -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
