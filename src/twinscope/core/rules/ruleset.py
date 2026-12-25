"""规则集:glob 过滤 + 行归一化;只影响判定与哈希,不改原文(spec §4.3)。"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass


def glob_to_regex(pattern: str) -> re.Pattern[str]:
    i = 0
    out: list[str] = []
    n = len(pattern)
    while i < n:
        c = pattern[i]
        if c == "*":
            if i + 1 < n and pattern[i + 1] == "*":
                i += 2
                while i < n and pattern[i] == "*":
                    i += 1
                # `**/` 跨零个或多个目录;孤立 `**` 任意匹配(含 `/`)
                if i < n and pattern[i] == "/":
                    out.append("(?:.*/)?")
                    i += 1
                else:
                    out.append(".*")
            else:
                out.append("[^/]*")
                i += 1
        elif c == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(c))
            i += 1
    return re.compile("".join(out) + r"\Z")


_BLANK = re.compile(r"\s+")


@dataclass(frozen=True)
class RuleSet:
    rule_id: str = "default"
    include_globs: tuple[str, ...] = ("**",)  # 裸 `**` 跨目录,与 BUILT_IN/JSON 默认一致
    exclude_globs: tuple[str, ...] = ()
    exclude_dir_globs: tuple[str, ...] = ()
    ignore_whitespace: bool = False       # 折叠连续空白、去首尾
    ignore_all_whitespace: bool = False   # 删除全部空白
    ignore_case: bool = False
    ignore_blank_lines: bool = False
    ignore_eol: bool = False              # 去行尾 EOL(\r/\r\n/\n,CRLF vs LF 判等)

    def _rx(self, globs: tuple[str, ...]) -> list[re.Pattern[str]]:
        return [glob_to_regex(g) for g in globs]

    def matches(self, relpath: str) -> bool:
        p = relpath.replace("\\", "/")
        if not any(rx.match(p) for rx in self._rx(self.include_globs)):
            return False
        return not any(rx.match(p) for rx in self._rx(self.exclude_globs))

    def excludes_dir(self, relpath: str) -> bool:
        p = relpath.replace("\\", "/")
        return any(rx.match(p) or rx.match(p.rsplit("/", 1)[-1])
                   for rx in self._rx(self.exclude_dir_globs))

    @property
    def should_ignore_blank_lines(self) -> bool:
        return self.ignore_blank_lines

    def normalize_line(self, line: str) -> str:
        """归一化仅用于 diff 判定;结果绝不回写原文。未启用任何归一化时保持原样(含 EOL)。

        顺序:eol(去行尾 \\r/\\r\\n/\\n)→ whitespace(all 删全部 / collapse 折叠去首尾)→ case。
        """
        if not (self.ignore_all_whitespace or self.ignore_whitespace
                or self.ignore_case or self.ignore_eol):
            return line
        s = line
        if s.endswith("\r\n"):
            s = s[:-2]
        elif s.endswith("\n") or s.endswith("\r"):
            s = s[:-1]
        if self.ignore_all_whitespace:
            s = _BLANK.sub("", s)
        elif self.ignore_whitespace:
            s = _BLANK.sub(" ", s).strip(" ")
        if self.ignore_case:
            s = s.casefold()
        return s


BUILT_IN: dict[str, RuleSet] = {
    "default": RuleSet(rule_id="default", include_globs=("**",)),
    "text": RuleSet(rule_id="text", include_globs=("**",), ignore_whitespace=True),
    "source-code": RuleSet(
        rule_id="source-code",
        include_globs=("**",),
        ignore_whitespace=True,
        exclude_globs=("**/*.pyc", "**/*.pyo", "**/*.o", "**/*.obj", "**/*.class", "**/*.exe"),
    ),
    "binary": RuleSet(rule_id="binary", include_globs=("**",)),
}


def get_rule(name_or_path: str) -> RuleSet:
    if name_or_path in BUILT_IN:
        return BUILT_IN[name_or_path]
    if name_or_path.lower().endswith(".json"):
        with open(name_or_path, encoding="utf-8") as f:
            data = json.load(f)
        rid = data.get("id", "")
        if not re.fullmatch(r"[A-Za-z0-9_-]+", rid):
            raise ValueError(f"规则 id 非法: {rid!r}")
        return RuleSet(
            rule_id=rid,
            include_globs=tuple(data.get("includeGlobs", ("**",))),
            exclude_globs=tuple(data.get("excludeGlobs", ())),
            exclude_dir_globs=tuple(data.get("excludeDirGlobs", ())),
            ignore_whitespace=bool(data.get("ignoreWhitespace", False)),
            ignore_all_whitespace=bool(data.get("ignoreAllWhitespace", False)),
            ignore_case=bool(data.get("ignoreCase", False)),
            ignore_blank_lines=bool(data.get("ignoreBlankLines", False)),
            ignore_eol=bool(data.get("ignoreEol", False)),
        )
    raise ValueError(f"未知规则: {name_or_path!r}")
