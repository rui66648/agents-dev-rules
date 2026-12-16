#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
license-consistency-check.py — 仓库自身许可证声明一致性检查（V5.0 安全门禁）

统一目标：整个规则仓库自身统一使用 Apache-2.0。检查五个「第一方」声明位置：
  - 根目录 LICENSE        ：Apache License 2.0 正文
  - README.md 许可证徽章   ：License-Apache 2.0
  - AGENTS.md 文件头       ：> **版本**: ... | **许可**: Apache-2.0
  - CONTRIBUTING.md        ：贡献许可声明 [Apache-2.0](LICENSE)
  - package.json           ：license 字段 Apache-2.0

职责边界（与任务书一致）：
  - 只审计本仓库自身的许可证声明，不做全仓库扫描；
  - 第三方文件中「依赖组件的许可证」（如 docs/guides 里 MIT/Apache-2.0 工具表）
    描述的是外部项目许可，不在此列，脚本刻意不扫，避免机械覆盖第三方许可；
  - 第三方许可白名单一致性由 rules-consistency-check.py 第 6 项把关，互不越界。

用法：
    python hooks/license-consistency-check.py               # 检查本仓库
    python hooks/license-consistency-check.py --root .    # 指定根目录
    python hooks/license-consistency-check.py --selftest    # 正负向自证

退出码：
    0 = PASS（三处声明一致且为 Apache-2.0）
    1 = FAIL（存在不一致，阻断提交 / 合并）
    2 = 脚本执行 / 参数错误
"""

import argparse
import re
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Optional
from urllib.parse import unquote

# Windows GBK 控制台兼容：强制 UTF-8 输出（沿用仓库既有脚本做法）
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

CHECK_VERSION = "1.0.0"
OWN_LICENSE_LABEL = "Apache-2.0"

# 归一化后可接受的 Apache-2.0 写法（大小写/连字符/点号无关）
ACCEPTED_NORMALIZED = {
    "apache20",          # Apache-2.0 / Apache 2.0 / Apache%202.0
    "apache2",           # Apache 2 / Apache-2
    "apachelicense20",   # Apache License 2.0
}

README_BADGE_RE = re.compile(
    r"img\.shields\.io/badge/[Ll]icense-"
    r"(?P<lic>[A-Za-z0-9._%]+(?:-[A-Za-z0-9._%]+)*?)"
    r"(?:-(?P<color>[a-z]+))?(?:\.svg)?"
)
README_SECTION_RE = re.compile(r"^##\s*许可证[^\n]*\n(.*?)(?=^##\s|\Z)", re.M | re.S)
AGENTS_LICENSE_FIELD_RE = re.compile(r"\*\*许可\*\*:\s*([^|>\n]+)")
CONTRIBUTING_LICENSE_RE = re.compile(r"\[([A-Za-z0-9._\- ]+)\]\(LICENSE\)")
PACKAGE_JSON_LICENSE_RE = re.compile(r"license\W\s*:\s*\W([A-Za-z0-9._+-]+)")


@dataclass
class Finding:
    location: str
    category: str
    message: str

    def render(self) -> str:
        return self.location + "  [" + self.category + "] " + self.message


def normalize_license(text: str) -> str:
    """去除一切非字母数字字符（大小写/连字符/URL 编码无关），宽松比对。"""
    return re.sub(r"[^a-z0-9]", "", unquote(text).strip().lower())


def is_apache_declaration(text: str) -> bool:
    return normalize_license(text) in ACCEPTED_NORMALIZED


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def check_license_file(root: Path) -> list[Finding]:
    """根目录 LICENSE：必须存在且为 Apache License 2.0 正文。"""
    path = root / "LICENSE"
    if not path.is_file():
        return [Finding("LICENSE", "license_file_missing",
                         "缺少根目录 LICENSE 文件（应为 Apache License 2.0）")]
    head = _read_text(path)[:4000].lower()
    if "apache license" in head and ("version 2.0" in head or "version 2" in head):
        return []
    return [Finding("LICENSE", "license_file_mismatch",
                     "LICENSE 正文未识别为 Apache License 2.0")]


def check_readme(root: Path) -> list[Finding]:
    """README.md：许可证徽章（或『## 许可证』节）必须声明 Apache-2.0。"""
    path = root / "README.md"
    if not path.is_file():
        return [Finding("README.md", "readme_missing", "缺少 README.md")]
    text = _read_text(path)
    badge = README_BADGE_RE.search(text)
    if badge is not None:
        value = badge.group("lic")
        if not is_apache_declaration(value):
            return [Finding("README.md", "readme_badge_mismatch",
                             "许可证徽章声明为 " + unquote(value) + "，期望 " + OWN_LICENSE_LABEL)]
        return []
    section = README_SECTION_RE.search(text)
    if section is None:
        return [Finding("README.md", "readme_license_missing",
                         "未找到 Apache-2.0 许可证徽章或『## 许可证』声明")]
    body = section.group(1)
    if is_apache_declaration(body):
        return []
    return [Finding("README.md", "readme_license_mismatch",
                     "『## 许可证』节未声明 " + OWN_LICENSE_LABEL)]


def check_agents_header(root: Path) -> list[Finding]:
    """AGENTS.md 文件头：『许可』字段必须为 Apache-2.0。"""
    path = root / "AGENTS.md"
    if not path.is_file():
        return [Finding("AGENTS.md", "agents_missing", "缺少 AGENTS.md")]
    for line in _read_text(path).splitlines():
        stripped = line.lstrip()
        if "**版本**" not in line or not stripped.startswith(">"):
            continue
        field = AGENTS_LICENSE_FIELD_RE.search(line)
        if field is None:
            return [Finding("AGENTS.md", "agents_header_field_missing",
                             "文件头缺少『**许可**:』字段")]
        value = field.group(1).strip()
        if not is_apache_declaration(value):
            return [Finding("AGENTS.md", "agents_header_license_mismatch",
                             "文件头许可证声明为 " + value + "，期望 " + OWN_LICENSE_LABEL)]
        return []
    return [Finding("AGENTS.md", "agents_header_missing",
                     "未找到文件头『> **版本**: ... | **许可**: ...』行")]




def check_contributing(root: Path) -> list[Finding]:
    """CONTRIBUTING.md：贡献许可声明必须为 Apache-2.0（与 LICENSE 一致）。"""
    path = root / "CONTRIBUTING.md"
    if not path.is_file():
        return [Finding("CONTRIBUTING.md", "contributing_missing", "缺少 CONTRIBUTING.md")]
    text = _read_text(path)
    m = CONTRIBUTING_LICENSE_RE.search(text)
    if m is None:
        return [Finding("CONTRIBUTING.md", "contributing_license_missing",
                         "未找到贡献许可声明（期望 [Apache-2.0](LICENSE)）")]
    value = m.group(1).strip()
    if not is_apache_declaration(value):
        return [Finding("CONTRIBUTING.md", "contributing_license_mismatch",
                         "贡献许可声明为 " + value + "，期望 " + OWN_LICENSE_LABEL)]
    return []


def check_package_json(root: Path) -> list[Finding]:
    """package.json：license 字段必须为 Apache-2.0。"""
    path = root / "package.json"
    if not path.is_file():
        return [Finding("package.json", "package_json_missing", "缺少 package.json")]
    text = _read_text(path)
    m = PACKAGE_JSON_LICENSE_RE.search(text)
    if m is None:
        return [Finding("package.json", "package_json_license_missing",
                         "package.json 缺少 license 字段（期望 " + OWN_LICENSE_LABEL + "）")]
    value = m.group(1).strip()
    if not is_apache_declaration(value):
        return [Finding("package.json", "package_json_license_mismatch",
                         "package.json license 为 " + value + "，期望 " + OWN_LICENSE_LABEL)]
    return []


def check_repo(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    findings.extend(check_license_file(root))
    findings.extend(check_readme(root))
    findings.extend(check_agents_header(root))
    findings.extend(check_contributing(root))
    findings.extend(check_package_json(root))
    return findings


def render_report(findings: list[Finding], root: Path) -> str:
    lines = [
        "===== 许可证一致性检查（license-consistency-check v" + CHECK_VERSION + "） =====",
        "仓库根: " + str(root),
        "检查项: LICENSE / README.md 徽章 / AGENTS.md 文件头 / CONTRIBUTING.md / package.json（仅第一方声明）",
    ]
    if findings:
        lines.append("[FAIL] 发现 " + str(len(findings)) + " 项不一致：")
        for f in findings:
            lines.append("  " + f.render())
        lines.append("许可证一致性未通过：请将上述第一方声明统一为 " + OWN_LICENSE_LABEL + "。")
    else:
        lines.append("许可证一致性通过：全部第一方声明（LICENSE / README / AGENTS / CONTRIBUTING / package.json）均为 " + OWN_LICENSE_LABEL + "。")
    return "\n".join(lines)


# ── 自证（--selftest）：正负双向，防止门禁给出假绿 ──────────────────
APACHE_LICENSE_TEXT = ("\n"
                       "                                 Apache License\n"
                       "                           Version 2.0, January 2004\n"
                       "                        http://www.apache.org/licenses/\n"
                       "\n"
                       "   TERMS AND CONDITIONS FOR USE, REPRODUCTION, AND DISTRIBUTION\n")

AGENTS_HEADER_OK = "> **版本**: v1.0.0 | **更新**: 2026-12-15 | **许可**: Apache-2.0\n"
AGENTS_HEADER_MIT = "> **版本**: v1.0.0 | **更新**: 2026-12-15 | **许可**: MIT\n"
README_BADGE_OK = ("# demo\n"
                   "[![License](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE)\n")
README_BADGE_MIT = ("# demo\n"
                    "[![License](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)\n")
README_NO_LICENSE = "# demo\n\n只写正文，没有任何许可证声明。\n"
MIT_LICENSE_TEXT = "MIT License\n\nCopyright (c) 2026 demo\n"
CONTRIBUTING_OK = "# 贡献指南\n\n提交即表示你同意你的贡献按 [Apache-2.0](LICENSE) 授权。\n"
CONTRIBUTING_MIT = "# 贡献指南\n\n提交即表示你同意你的贡献按 [MIT](LICENSE) 授权。\n"
PACKAGE_OK = '{\n  "name": "demo",\n  "license": "Apache-2.0"\n}\n'
PACKAGE_MIT = '{\n  "name": "demo",\n  "license": "MIT"\n}\n'

# 第三方文件示例：描述外部依赖许可，不视为第一方声明
THIRD_PARTY_DOC = ("# 工具选型\n\n"
                   "| 框架 | FastAPI | Flask | MIT |\n"
                   "| 校验 | Pydantic v2 | — | MIT |\n")


def _write_repo(root: Path, license_text, readme_text: str,
                agents_text: str, third_party: bool = True,
                contributing_text: str = CONTRIBUTING_OK,
                package_text: str = PACKAGE_OK) -> None:
    if license_text is not None:
        (root / "LICENSE").write_text(license_text, encoding="utf-8")
    (root / "README.md").write_text(readme_text, encoding="utf-8")
    (root / "AGENTS.md").write_text(agents_text, encoding="utf-8")
    (root / "CONTRIBUTING.md").write_text(contributing_text, encoding="utf-8")
    (root / "package.json").write_text(package_text, encoding="utf-8")
    if third_party:
        docs = root / "docs" / "guides"
        docs.mkdir(parents=True)
        (docs / "third-party.md").write_text(THIRD_PARTY_DOC, encoding="utf-8")


def run_selftest() -> int:
    failures: list[str] = []
    print("===== license-consistency-check --selftest（v" + CHECK_VERSION + "） =====")

    cases = [
        ("一致样例（Apache-2.0 五处 + 第三方 MIT 表）", True, "",
         dict(license_text=APACHE_LICENSE_TEXT, readme_text=README_BADGE_OK,
              agents_text=AGENTS_HEADER_OK, third_party=True)),
        ("AGENTS.md 文件头为 MIT", False, "agents_header_license_mismatch",
         dict(license_text=APACHE_LICENSE_TEXT, readme_text=README_BADGE_OK,
              agents_text=AGENTS_HEADER_MIT, third_party=False)),
        ("LICENSE 缺失", False, "license_file_missing",
         dict(license_text=None, readme_text=README_BADGE_OK,
              agents_text=AGENTS_HEADER_OK, third_party=False)),
        ("LICENSE 为 MIT 正文", False, "license_file_mismatch",
         dict(license_text=MIT_LICENSE_TEXT, readme_text=README_BADGE_OK,
              agents_text=AGENTS_HEADER_OK, third_party=False)),
        ("README 徽章为 MIT", False, "readme_badge_mismatch",
         dict(license_text=APACHE_LICENSE_TEXT, readme_text=README_BADGE_MIT,
              agents_text=AGENTS_HEADER_OK, third_party=False)),
        ("README 无任何许可证声明", False, "readme_license_missing",
         dict(license_text=APACHE_LICENSE_TEXT, readme_text=README_NO_LICENSE,
              agents_text=AGENTS_HEADER_OK, third_party=False)),
        ("CONTRIBUTING 贡献许可为 MIT", False, "contributing_license_mismatch",
         dict(license_text=APACHE_LICENSE_TEXT, readme_text=README_BADGE_OK,
              agents_text=AGENTS_HEADER_OK, third_party=False,
              contributing_text=CONTRIBUTING_MIT)),
        ("package.json license 为 MIT", False, "package_json_license_mismatch",
         dict(license_text=APACHE_LICENSE_TEXT, readme_text=README_BADGE_OK,
              agents_text=AGENTS_HEADER_OK, third_party=False,
              package_text=PACKAGE_MIT)),
    ]

    for name, expect_pass, expect_category, kwargs in cases:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_repo(root, license_text=kwargs["license_text"],
                        readme_text=kwargs["readme_text"],
                        agents_text=kwargs["agents_text"],
                        third_party=kwargs["third_party"],
                        contributing_text=kwargs.get("contributing_text", CONTRIBUTING_OK),
                        package_text=kwargs.get("package_text", PACKAGE_OK))
            findings = check_repo(root)
        if expect_pass:
            if findings:
                failures.append("[正向·" + name + "] 应通过却被判定失败: " + findings[0].render())
            else:
                print("  ✓ 正向·" + name + ": 判定通过")
        else:
            cats = sorted({f.category for f in findings})
            if expect_category in cats:
                print("  ✓ 负向·" + name + ": 命中 [" + expect_category + "] 并阻断")
            else:
                failures.append("[负向·" + name + "] 未检出预期类别 " + expect_category
                                + "（实际: " + str(cats) + "）")

    print("=" * 50)
    if failures:
        print("selftest FAIL：" + str(len(failures)) + " 项不符合预期")
        for f in failures:
            print("  ✗ " + f)
        return 1
    print("selftest PASS：正负样例全部符合预期（第三方许可声明不受影响）")
    return 0


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="仓库自身许可证声明一致性检查（Apache-2.0；--selftest 正负自证）")
    parser.add_argument("--root", default=None,
                        help="检查根目录（默认：脚本所在仓库根，即 hooks/ 的父目录）")
    parser.add_argument("--selftest", action="store_true", help="运行正负向自证")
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
        findings = check_repo(root)
    except Exception as exc:  # 顶层兜底：明确报错而非假绿
        print("检查执行失败: " + type(exc).__name__ + ": " + str(exc), file=sys.stderr)
        return 2

    print(render_report(findings, root))
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())

