"""开发规格（DEV_SPEC.md）一致性校验。

用法：
    python tools/spec_lint.py DEV_SPEC.md

校验项（对应《开发规格编写规范》）：
    1. 第 2 节的 14 个章节齐全且顺序正确；
    2. 每张任务卡（Tnn / Wnn）六段齐全，且「修改文件」含具体路径；
    3. 每条契约五段齐全；
    4. 无残留 `<...>` 占位符；
    5. 变更记录非空；
    6. 第 10 章依赖表每行 5 列。

退出码：0 = 全部通过；1 = 有问题（逐条打印）。
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

SECTION_TITLES = [
    "文档状态与版本",
    "项目概述与目标",
    "本阶段范围",
    "技术选型与理由",
    "共享契约",
    "数据结构与接口定义",
    "目录结构",
    "任务列表",
    "接线与收口任务",
    "依赖与版本锁定",
    "测试方案",
    "假设与待确认项",
    "变更记录",
    "自检结果",
]

CARD_FIELDS = ["目标", "前置依赖", "修改文件", "实现类/函数", "验收标准", "测试方法"]
CONTRACT_FIELDS = ["涉及模块", "规则", "违反后果", "守护测试", "变更要求"]

PLACEHOLDER_RE = re.compile(r"<[A-Za-z][\w \-]{0,30}>")
CARD_RE = re.compile(r"^### (T\d{2}|W\d{2})：(.+)$", re.MULTILINE)
CONTRACT_RE = re.compile(r"^### 契约：(.+)$", re.MULTILINE)
SECTION_RE = re.compile(r"^## (\d{1,2})\. (.+)$", re.MULTILINE)
PATH_RE = re.compile(r"`([^`\n]*[/.][^`\n]*)`")


def split_sections(text: str) -> dict[int, tuple[str, str]]:
    """按 `## N. 标题` 切分，返回 {序号: (标题, 正文)}。"""
    marks = list(SECTION_RE.finditer(text))
    out: dict[int, tuple[str, str]] = {}
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        out[int(m.group(1))] = (m.group(2).strip(), text[m.end():end])
    return out


def split_blocks(text: str, pattern: re.Pattern[str]) -> list[tuple[str, str]]:
    """按 `### xxx` 切块，返回 [(标题, 正文)]。"""
    marks = list(pattern.finditer(text))
    blocks: list[tuple[str, str]] = []
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        blocks.append((m.group(1).strip(), text[m.end():end]))
    return blocks


def has_field(block: str, name: str) -> bool:
    return re.search(rf"^- \*\*{re.escape(name)}\*\*：", block, re.MULTILINE) is not None


def check_sections(sections: dict[int, tuple[str, str]]) -> list[str]:
    errs: list[str] = []
    for idx, title in enumerate(SECTION_TITLES, start=1):
        if idx not in sections:
            errs.append(f"缺少第 {idx} 章")
            continue
        got_title, _ = sections[idx]
        if got_title != title:
            errs.append(f"第 {idx} 章标题应为「{title}」，实际「{got_title}」")
    order = list(sections.keys())
    if order != sorted(order):
        errs.append("章节顺序错乱")
    if order != list(range(1, 15)):
        errs.append(f"章节编号不连续：{order}")
    return errs


def check_cards(text: str) -> list[str]:
    errs: list[str] = []
    cards = split_blocks(text, CARD_RE)
    if not cards:
        return ["未找到任何任务卡（形如 ### T01：xxx）"]
    for name, body in cards:
        for field in CARD_FIELDS:
            if not has_field(body, field):
                errs.append(f"{name} 缺少字段「{field}」")
        files_line = re.search(r"^- \*\*修改文件\*\*：(.+)$", body, re.MULTILINE)
        if files_line:
            if not PATH_RE.findall(files_line.group(1)):
                errs.append(f"{name} 的「修改文件」未给出具体路径")
        accept = re.search(r"^- \*\*验收标准\*\*：(.+)$", body, re.MULTILINE)
        if accept and "`" not in accept.group(1):
            errs.append(f"{name} 的「验收标准」未包含可执行命令")
    return errs


def check_contracts(text: str) -> list[str]:
    errs: list[str] = []
    contracts = split_blocks(text, CONTRACT_RE)
    if not contracts:
        return ["未找到任何契约（形如 ### 契约：C1 xxx）"]
    for name, body in contracts:
        for field in CONTRACT_FIELDS:
            if not has_field(body, field):
                errs.append(f"契约「{name}」缺少字段「{field}」")
    return errs


def check_placeholders(text: str) -> list[str]:
    errs: list[str] = []
    for no, line in enumerate(text.splitlines(), start=1):
        for m in PLACEHOLDER_RE.finditer(line):
            errs.append(f"第 {no} 行残留占位符 {m.group(0)}")
    return errs


def check_changelog(sections: dict[int, tuple[str, str]]) -> list[str]:
    _, body = sections.get(13, ("", ""))
    if len(re.findall(r"^- \d{4}-\d{2}-\d{2}", body, re.MULTILINE)) < 1:
        return ["变更记录为空或格式不符（应形如 `- 2026-11-25 [草案] ...`）"]
    return []


PATH_TOKEN_RE = re.compile(r"^(?:app|db|eval|tests|web|tools|\.github)/[\w./\-*]+$")
ROOT_FILES = {
    "DEV_SPEC.md", "README.md", "pyproject.toml", ".env.example",
    ".gitignore", "NL2BI_项目方案与简历.md",
}


def parse_tree(text: str) -> set[str]:
    """解析第 7 章的目录树，返回扁平化后的相对路径集合。"""
    paths: set[str] = set()
    stack: list[str] = []
    for line in text.splitlines():
        marker = line.find("├─")
        if marker < 0:
            marker = line.find("└─")
        if marker < 0:
            continue
        depth = marker // 3
        name = line[marker + 2:].strip().split("#")[0].strip()
        if not name:
            continue
        stack = stack[:depth]
        if name.endswith("/"):
            stack.append(name.rstrip("/"))
            continue
        paths.add("/".join(stack + [name]))
    return paths


def check_paths_in_tree(text: str, sections: dict[int, tuple[str, str]]) -> list[str]:
    """任务卡里出现的每个文件路径，都必须能在第 7 章目录树中找到。"""
    tree = parse_tree(sections[7][1]) if 7 in sections else set()
    errs: list[str] = []
    seen: set[str] = set()
    for m in re.finditer(r"^- \*\*修改文件\*\*：(.+)$", text, re.MULTILINE):
        for token in PATH_RE.findall(m.group(1)):
            token = token.strip()
            if token in seen:
                continue
            seen.add(token)
            if token in ROOT_FILES or token in tree:
                continue
            if PATH_TOKEN_RE.match(token):
                errs.append(f"目录树未声明该文件：{token}")
    return errs


def check_deps(sections: dict[int, tuple[str, str]]) -> list[str]:
    errs: list[str] = []
    _, body = sections.get(10, ("", ""))
    rows = [ln for ln in body.splitlines() if ln.strip().startswith("|") and "---" not in ln]
    if len(rows) < 2:
        return ["第 10 章依赖表为空"]
    for ln in rows:
        cells = [c for c in ln.strip().strip("|").split("|")]
        if len(cells) != 5:
            errs.append(f"依赖表列数不是 5：{ln.strip()[:40]}")
    return errs


def main(argv: list[str]) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    path = Path(argv[1] if len(argv) > 1 else "DEV_SPEC.md")
    if not path.exists():
        print(f"FAIL 文件不存在: {path}")
        return 1
    text = path.read_text(encoding="utf-8")
    sections = split_sections(text)

    groups: list[tuple[str, list[str]]] = [
        ("章节结构", check_sections(sections)),
        ("任务卡", check_cards(text)),
        ("契约", check_contracts(text)),
        ("占位符", check_placeholders(text)),
        ("变更记录", check_changelog(sections)),
        ("依赖表", check_deps(sections)),
        ("目录树覆盖", check_paths_in_tree(text, sections)),
    ]

    total = 0
    for label, errs in groups:
        if errs:
            total += len(errs)
            print(f"FAIL {label}: {len(errs)} 项")
            for e in errs:
                print(f"  - {e}")
        else:
            print(f"OK   {label}")

    cards = len(split_blocks(text, CARD_RE))
    contracts = len(split_blocks(text, CONTRACT_RE))
    print(f"\n统计: 章节 {len(sections)}/14, 任务卡 {cards}, 契约 {contracts}")
    print("RESULT:", "PASS" if total == 0 else f"FAIL ({total} 项)")
    return 0 if total == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
