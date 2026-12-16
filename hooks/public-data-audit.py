#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
public-data-audit.py — 公共规则仓库个人信息 / 内网信息泄露审计（V5.0 安全门禁）

设计目标：在公共规则仓库提交前自动检测**不应公开的个人环境信息**：
  - Linux/macOS 个人 Home 路径（/home/<user>、/Users/<user>）
  - Windows 用户目录（C:\\Users\\<user>\\...）
  - RFC1918 私有 IPv4（10.0.0.0/8、172.16.0.0/12、192.168.0.0/16 的真实主机地址）
  - Windows 机器名（DESKTOP- / LAPTOP- 等资产标识）
  - 内部基础设施域名（*.internal / *.corp / *.intranet / *.lan）

与 Gitleaks 的分层（职责互补，互相不可替代）：
  - Gitleaks 扫「凭据」（密钥、token）；
  - 本脚本扫「环境指纹」（个人路径、内网地址、机器标识）——不泄露凭据，
    但可定位真实个人/内网拓扑，同样不得进入公共仓库。

任务书实现约束：
  1. 默认只扫描 Git 跟踪文件（git ls-files --cached），避免无关目录误报；
  2. 跳过二进制文件（NUL 嗅探）；
  3. 排除 .git / node_modules / .venv / venv / build / dist 等目录；
  4. 为「安全占位符」与「明确保留的文档示例」提供白名单（见 GENERIC_USERNAMES /
     DOC_EXAMPLE_IPV4）。白名单刻意收窄：不放行一切私有 IP，否则审计失去意义；
  5. 报错包含 文件名:行号 + 命中类别，且**不输出命中行完整内容**（防二次泄露）；
  6. 支持 --root 与 --selftest（正负双向自证）。

用法：
    python hooks/public-data-audit.py              # 审计本仓库（默认根 = 脚本所在仓库）
    python hooks/public-data-audit.py --root .     # 指定根目录
    python hooks/public-data-audit.py --selftest   # 正负向自证
    python hooks/public-data-audit.py --json       # JSON 输出（CI 可解析）

退出码：
    0 = PASS（未发现疑似泄露）
    1 = FAIL（发现疑似泄露，阻断提交 / 合并）
    2 = 脚本执行 / 参数错误
"""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

# Windows GBK 控制台兼容：强制 UTF-8 输出（沿用仓库既有脚本做法）
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

AUDIT_VERSION = "1.0.0"

# ── 扫描范围 ────────────────────────────────────────────────────────
EXCLUDED_DIRS = {
    ".git", "node_modules", ".venv", "venv", "__pycache__", ".pytest_cache",
    ".mypy_cache", ".tox", "dist", "build", "coverage", ".next", "out",
}
MAX_FILE_BYTES = 2 * 1024 * 1024

# ── 白名单：安全占位符 / 明确保留的文档示例 ─────────────────────────
GENERIC_USERNAMES = {
    "user", "users", "username", "user name", "yourname", "your-name",
    "your_name", "yourusername", "your-username", "your_username",
    "name", "example", "test", "tester", "u1", "u1000",
    "用户名", "用户名1", "你的用户名",
}

# 文档示例 / 回环 / 广播地址：公开教程中约定俗成的示例值。
DOC_EXAMPLE_IPV4 = {
    "127.0.0.1", "127.0.0.0", "0.0.0.0",
    "192.168.1.1", "192.168.0.1", "10.0.0.1", "10.1.1.1", "172.16.0.1",
    "255.255.255.255", "255.255.255.0", "8.8.8.8",
}

MASK_CHARS = set("*…<>${}%")


# ── 检测规则 ────────────────────────────────────────────────────────
# 个人 Home 路径：用户名段先宽匹配，再由白名单裁决——已脱敏的占位符也走同一裁决，
# 而不是靠正则漏洞绕过。
POSIX_HOME_RE = re.compile(
    r"(?<![A-Za-z0-9_./\\-])/(?P<kind>home|Users)/(?P<user>[^/\s]{1,64})(?P<rest>/[^\s]*)?"
)
WINDOWS_USER_RE = re.compile(
    r"(?i)(?<![A-Za-z0-9_])(?P<drive>[A-Za-z]):\\Users\\(?P<user>[^\\/\s]{1,64})(?P<rest>[\\/][^\s]*)?"
)
IPV4_RE = re.compile(
    r"(?<![\d.])(?P<o1>\d{1,3})\.(?P<o2>\d{1,3})\.(?P<o3>\d{1,3})\.(?P<o4>\d{1,3})"
    r"(?:/(?P<prefix>\d{1,2}))?(?![\d.])"
)
WINDOWS_HOSTNAME_RE = re.compile(
    r"(?i)(?<![\w-])(?P<name>(?:DESKTOP|LAPTOP|NOTEBOOK|WINPC)-[A-Z0-9]{6,9})(?![\w-])"
)
INTERNAL_HOST_RE = re.compile(
    r"(?i)(?<![\w-])(?P<host>(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?:internal|corp|intranet|lan))(?![\w-])"
)

CATEGORY_LABELS = {
    "linux_home_path": "Linux 个人 Home 路径",
    "macos_home_path": "macOS 个人 Home 路径",
    "windows_home_path": "Windows 用户目录",
    "private_ipv4": "RFC1918 私有 IPv4 主机地址",
    "windows_hostname": "Windows 机器名（资产标识）",
    "internal_hostname": "内部基础设施域名",
}


@dataclass
class Finding:
    path: str
    line_no: int
    category: str
    message: str
    redacted: str

    def render(self) -> str:
        return (self.path + ":" + str(self.line_no) + "  [" + self.category + "] " +
                self.message + "  片段: " + self.redacted)


def _looks_masked(text: str) -> bool:
    """文本是否已被脱敏（* / … / <...> / $VAR / ${VAR} / %VAR%）。"""
    return any(ch in MASK_CHARS for ch in text) or "..." in text


def _is_rfc1918(o1: int, o2: int, o3: int, o4: int) -> bool:
    if o1 == 10:
        return True
    if o1 == 172 and 16 <= o2 <= 31:
        return True
    if o1 == 192 and o2 == 168:
        return True
    return False


def _valid_octets(o1: int, o2: int, o3: int, o4: int) -> bool:
    return all(0 <= o <= 255 for o in (o1, o2, o3, o4))


def _home_username_is_safe(username: str) -> bool:
    """用户名是否属于安全占位符：通用名 / 已脱敏形态。"""
    if _looks_masked(username):
        return True
    return username.strip().lower() in GENERIC_USERNAMES


def scan_line(line: str, path: str, line_no: int) -> list[Finding]:
    """扫描单行，返回该行命中列表（同类别去重，保留首个命中）。"""
    hits: list[Finding] = []
    seen_categories: set[str] = set()

    def add(category: str, redacted: str, note: str = "") -> None:
        if category in seen_categories:
            return
        seen_categories.add(category)
        label = CATEGORY_LABELS.get(category, category)
        message = label + ("（" + note + "）" if note else "")
        hits.append(Finding(path=path, line_no=line_no, category=category,
                           message=message, redacted=redacted))

    # 1/2. POSIX / macOS 个人 Home 路径
    for m in POSIX_HOME_RE.finditer(line):
        user = m.group("user")
        if _home_username_is_safe(user):
            continue
        kind = m.group("kind")
        category = "macos_home_path" if kind == "Users" else "linux_home_path"
        add(category, "/" + kind + "/***/", "用户名段非通用占位符")
        break

    # 3. Windows 用户目录
    for m in WINDOWS_USER_RE.finditer(line):
        user = m.group("user")
        if _home_username_is_safe(user):
            continue
        add("windows_home_path", "<盘符>:\\Users\\***\\", "用户名段非通用占位符")
        break

    # 4. RFC1918 私有 IPv4（主机地址）
    for m in IPV4_RE.finditer(line):
        octets = tuple(int(m.group("o%d" % i)) for i in range(1, 5))
        if not _valid_octets(*octets):
            continue
        dotted = ".".join(str(o) for o in octets)
        if not _is_rfc1918(*octets):
            continue
        if m.group("prefix") is not None:
            # CIDR（如 10.0.0.0/8）是「网络段规格」而非主机地址，放行
            continue
        if dotted in DOC_EXAMPLE_IPV4:
            continue
        add("private_ipv4", str(octets[0]) + ".*.*.*", "非文档示例、非网络段规格")
        break

     # 5. Windows 机器名（资产标识）
    for m in WINDOWS_HOSTNAME_RE.finditer(line):
        name = m.group("name")
        suffix = name.split("-", 1)[1]
        if _looks_masked(suffix) or set(suffix.upper()) == {"X"}:
            continue

        add("windows_hostname", name.split("-", 1)[0] + "-*******", "可定位真实设备")
        break

    # 6. 内部基础设施域名
    for m in INTERNAL_HOST_RE.finditer(line):
        host = m.group("host")
        tld = host.rsplit(".", 1)[-1]
        add("internal_hostname", "***." + tld, "." + tld + " 后缀")
        break

    return hits


def audit_text(text: str, path: str) -> list[Finding]:
    findings: list[Finding] = []
    for idx, raw in enumerate(text.splitlines(), start=1):
        findings.extend(scan_line(raw, path, idx))
    return findings


def _is_binary_file(file_path: Path) -> bool:
    try:
        with open(file_path, "rb") as fh:
            chunk = fh.read(8192)
    except OSError:
        return True
    return b"\x00" in chunk


def audit_file(file_path: Path, display_path: Optional[str] = None) -> list[Finding]:
    """审计单个文件；二进制 / 超限 / 扫描器自身自动跳过。"""
    rel = display_path if display_path is not None else file_path.name
    if file_path.resolve() == Path(__file__).resolve():
        return []  # 规则定义文本会自匹配，跳过自身
    try:
        if file_path.stat().st_size > MAX_FILE_BYTES:
            return []
    except OSError:
        return []
    if _is_binary_file(file_path):
        return []
    try:
        text = file_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return audit_text(text, rel)


def _git_tracked_files(root: Path) -> Optional[list[Path]]:
    """git ls-files --cached：只列 Git 跟踪文件。非 git 目录返回 None。"""
    try:
        out = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z", "--cached"],
            capture_output=True, timeout=60, check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    raw = out.stdout.decode("utf-8", errors="replace")
    entries = [e for e in raw.split("\x00") if e.strip()]
    files = []
    for entry in entries:
        candidate = (root / entry).resolve()
        if candidate.is_file():
            files.append(candidate)
    return files


def _walk_files(root: Path) -> list[Path]:
    """非 git 仓库的兜底遍历（剪枝排除目录）。"""
    files: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in EXCLUDED_DIRS]
        for name in filenames:
            files.append(Path(dirpath) / name)
    return files


def collect_files(root: Path) -> tuple[list[Path], str]:
    tracked = _git_tracked_files(root)
    if tracked is not None:
        return tracked, "Git 跟踪文件"
    return _walk_files(root), "目录遍历（非 Git 仓库）"


def audit_repo(root: Path) -> tuple[list[Finding], int, str]:
    files, scope = collect_files(root)
    findings: list[Finding] = []
    for file_path in files:
        rel = Path(os.path.relpath(file_path, root)).as_posix()
        findings.extend(audit_file(file_path, display_path=rel))
    findings.sort(key=lambda f: (f.path, f.line_no, f.category))
    return findings, len(files), scope


def render_report(findings: list[Finding], scanned: int, scope: str, root: Path) -> str:
    lines = [
        "===== 公共数据审计（public-data-audit v" + AUDIT_VERSION + "） =====",
        "根目录: " + str(root),
        "扫描范围: " + str(scanned) + " 个文件（" + scope + "）",
    ]
    if findings:
        lines.append("[FAIL] 发现 " + str(len(findings)) + " 处疑似泄露：")
        for f in findings:
            lines.append("  " + f.render())
        lines.append("审计未通过：请替换为安全占位符（<USER_HOME> / $WORKSPACE_DIR / 示例 IP 等）后重新提交。")
    else:
        lines.append("审计通过：未发现个人环境信息泄露（扫描 " + str(scanned) + " 个文件）。")
    return "\n".join(lines)


# ── 自证（--selftest）：正负双向，防止门禁给出假绿 ──────────────────
SELFTEST_SAFE: dict[str, str] = {
    "占位符与变量": "<USER_HOME>\n$WORKSPACE_DIR\n${WORKSPACE_DIR}\n%USERPROFILE%\n",
    "通用用户名 Home 路径": "/home/user/projects\n/Users/username/Documents\nC:\\Users\\example\\app\n",
    "已脱敏占位路径": "C:\\Users\\<用户名>\\project\nC:\\Users\\…\\electron-builder\\…\n",
    "掩码 IP 与公网地址": "192.168.*.*\n10.x.x.x（明确的安全示例）\n178.20.30.40（公网地址）\n",
    "CIDR 网络段规格": "10.0.0.0/8\n172.16.0.0/12\n192.168.0.0/16\n",
    "文档示例 IP": "192.168.1.1\n127.0.0.1\n8.8.8.8\n",
    "掩码机器名与公共域名": "DESKTOP-XXXXXXX\napi.example.com\nrouter.asus.com\n",
}

SELFTEST_BAD: dict[str, tuple[str, str]] = {
    "Linux 用户路径": ("/home/alice/project", "linux_home_path"),
    "macOS 用户路径": ("/Users/bob/Library/Logs", "macos_home_path"),
    "Windows 用户路径": ("C:\\Users\\alice\\project", "windows_home_path"),
    "私有 IPv4": ("gateway=10.20.30.40", "private_ipv4"),
    "172 段私有 IP": ("node 172.20.5.9", "private_ipv4"),
    "内部域名": ("db01.corp\n", "internal_hostname"),
    "多层内部域名": ("k8s-app.prod.internal\n", "internal_hostname"),
    "Windows 机器名": ("host DESKTOP-A1B2C3D on lan", "windows_hostname"),
}


def run_selftest() -> int:
    failures: list[str] = []
    print("===== public-data-audit --selftest（v" + AUDIT_VERSION + "） =====")

    for name, content in SELFTEST_SAFE.items():
        hits = audit_text(content, "selftest/safe-" + name + ".txt")
        if hits:
            failures.append("[正向·" + name + "] 应放行却被检出: " + hits[0].render())
        else:
            print("  ✓ 正向·" + name + ": 安全占位符/示例放行正确")

    for name, pair in SELFTEST_BAD.items():
        content, expect = pair
        hits = audit_text(content, "selftest/bad-" + name + ".txt")
        cats = sorted({f.category for f in hits})
        if expect in cats:
            print("  ✓ 负向·" + name + ": 命中 [" + expect + "] 并阻断")
        else:
            failures.append("[负向·" + name + "] 未检出预期类别 " + expect + "（实际: " + str(cats) + "）")

    # 二进制文件必须被跳过
    with tempfile.TemporaryDirectory() as tmp:
        binfile = Path(tmp) / "binary.bin"
        binfile.write_bytes(b"/home/alice/secret\x00\x01\x02")
        hits = audit_file(binfile, display_path="selftest/binary.bin")
        if hits:
            failures.append("[二进制跳过] 二进制文件被误扫: " + hits[0].render())
        else:
            print("  ✓ 二进制文件: NUL 嗅探跳过正确")

    # 报告脱敏：不得回显敏感原始值
    hits = audit_text("/home/alice/finance-report\n10.20.30.40\nhost DESKTOP-A1B2C3D",
                      "selftest/redaction.md")
    rendered = "\n".join(f.render() for f in hits)
    leaked = [token for token in ("alice", "finance-report", "10.20.30.40", "A1B2C3D")
              if token in rendered]
    if leaked:
        failures.append("[报告脱敏] 报告回显敏感值: " + str(leaked))
    else:
        print("  ✓ 报告脱敏: 未回显用户名/路径/私有 IP/机器名")

    # 兜底枚举：非 git 目录也能走完「收集→扫描→汇总」链路
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "docs").mkdir()
        (root / "docs" / "leak.md").write_text("/home/alice/x\n", encoding="utf-8")
        findings, scanned, scope = audit_repo(root)
        if any(f.category == "linux_home_path" for f in findings) and scanned >= 1:
            print("  ✓ 兜底枚举: 非 git 目录遍历可用（" + scope + "）")
        else:
            failures.append("[兜底枚举] 非 git 目录遍历未命中预期泄露")

    print("=" * 50)
    if failures:
        print("selftest FAIL：" + str(len(failures)) + " 项不符合预期")
        for f in failures:
            print("  ✗ " + f)
        return 1
    print("selftest PASS：正负样例全部符合预期")
    return 0


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="公共规则仓库个人信息 / 内网信息泄露审计（--selftest 正负自证）")
    parser.add_argument("--root", default=None,
                        help="审计根目录（默认：脚本所在仓库根，即 hooks/ 的父目录）")
    parser.add_argument("--selftest", action="store_true", help="运行正负向自证")
    parser.add_argument("--json", action="store_true", dest="as_json",
                        help="以 JSON 输出结果（CI 可解析）")
    args = parser.parse_args(argv)

    if args.selftest:
        return run_selftest()

    if args.root:
        root = Path(args.root).expanduser().resolve()
    else:
        root = Path(__file__).resolve().parents[1]
    if not root.is_dir():
        print("根目录不存在或不是目录: " + str(root), file=sys.stderr)
        return 2

    try:
        findings, scanned, scope = audit_repo(root)
    except Exception as exc:  # 顶层兜底：明确报错而非假绿
        print("审计执行失败: " + type(exc).__name__ + ": " + str(exc), file=sys.stderr)
        return 2

    if args.as_json:
        print(json.dumps({
            "tool": "public-data-audit",
            "version": AUDIT_VERSION,
            "root": str(root),
            "scanned_files": scanned,
            "scope": scope,
            "finding_count": len(findings),
            "findings": [
                {"path": f.path, "line": f.line_no, "category": f.category,
                 "message": f.message, "redacted": f.redacted}
                for f in findings
            ],
        }, ensure_ascii=False, indent=2))
    else:
        print(render_report(findings, scanned, scope, root))
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
