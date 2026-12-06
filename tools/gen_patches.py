"""生成可 git apply 的 patch（只写文件，不改目标仓）。

做法：读目标仓当前内容 → 在**内存**里做精确文本替换 → 写出到临时副本 →
用 `git diff --no-index` 生成标准 unified diff → 修正路径前缀为 a/ b/。

为什么不用手写 @@ 行号：手写极易算错，且目标仓一旦有改动就 apply 失败。
生成的 patch 通过 git 自己算，保证与目标仓当前状态严格对应。
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

TARGET = Path("F:/AI_Pro_04")
OUT = Path("F:/AI4TESTS/reports/retest/AI_Pro_04/patches")


@dataclass
class Edit:
    old: str
    new: str


@dataclass
class Patch:
    batch: str
    title: str
    files: dict[str, list[Edit]] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)


PATCHES = [
    Patch(
        batch="PR-01",
        title="组件层：遮罩点击关闭 + toast 关闭按钮",
        files={
            "frontend/src/components/BaseModal.vue": [
                Edit(
                    old='    <div class="modal-mask" @click.self="emit(\'close\')">',
                    new='    <div class="modal-mask" data-testid="modal-mask" @click.self="emit(\'close\')">',
                )
            ],
            "frontend/src/components/ToastHost.vue": [
                Edit(
                    old='        <button type="button" class="toast-close" aria-label="关闭提示" @click="toast.remove(item.id)">',
                    new='        <button type="button" class="toast-close" aria-label="关闭提示" data-testid="toast-close" @click="toast.remove(item.id)">',
                )
            ],
        },
        notes=["只新增属性，未改动任何 class / 文案 / 事件绑定"],
    ),
    Patch(
        batch="PR-02",
        title="/books 图书管理：筛选控件 + 行内操作",
        files={
            "frontend/src/views/BooksView.vue": [
                Edit(
                    old='          <input\n            v-model="filters.keyword"\n            class="input"\n            type="search"\n            placeholder="搜索书名 / 作者 / ISBN"',
                    new='          <input\n            v-model="filters.keyword"\n            data-testid="books-filters-keyword"\n            class="input"\n            type="search"\n            placeholder="搜索书名 / 作者 / ISBN"',
                ),
                Edit(
                    old='          <select v-model="filters.category" class="input" @change="applyFilters">',
                    new='          <select v-model="filters.category" class="input" data-testid="books-filters-category" @change="applyFilters">',
                ),
                Edit(
                    old='                <button type="button" class="btn btn-sm btn-ghost" @click="openEdit(book)">编辑</button>',
                    new='                <button type="button" class="btn btn-sm btn-ghost" data-testid="books-row-edit" @click="openEdit(book)">编辑</button>',
                ),
                Edit(
                    old='                <button type="button" class="btn btn-sm btn-danger-ghost" @click="removeBook(book)">删除</button>',
                    new='                <button type="button" class="btn btn-sm btn-danger-ghost" data-testid="books-row-delete" @click="removeBook(book)">删除</button>',
                ),
            ]
        },
        notes=["P1 两条（keyword/category）按方案 A：仅加 testid，不改 DOM 结构"],
    ),
    Patch(
        batch="PR-03",
        title="/members 会员管理：筛选控件 + 行内操作",
        files={
            "frontend/src/views/MembersView.vue": [
                Edit(
                    old='          <input\n            v-model="filters.keyword"\n            class="input"\n            type="search"\n            placeholder="搜索姓名 / 会员编号 / 邮箱"',
                    new='          <input\n            v-model="filters.keyword"\n            data-testid="members-filters-keyword"\n            class="input"\n            type="search"\n            placeholder="搜索姓名 / 会员编号 / 邮箱"',
                ),
                Edit(
                    old='          <select v-model="filters.status" class="input" @change="applyFilters">',
                    new='          <select v-model="filters.status" class="input" data-testid="members-filters-status" @change="applyFilters">',
                ),
                Edit(
                    old='                <button type="button" class="btn btn-sm btn-ghost" @click="openDetail(member)">详情</button>',
                    new='                <button type="button" class="btn btn-sm btn-ghost" data-testid="members-row-detail" @click="openDetail(member)">详情</button>',
                ),
                Edit(
                    old='                <button type="button" class="btn btn-sm btn-ghost" @click="openEdit(member)">编辑</button>',
                    new='                <button type="button" class="btn btn-sm btn-ghost" data-testid="members-row-edit" @click="openEdit(member)">编辑</button>',
                ),
                Edit(
                    old='                <button type="button" class="btn btn-sm btn-danger-ghost" @click="removeMember(member)">删除</button>',
                    new='                <button type="button" class="btn btn-sm btn-danger-ghost" data-testid="members-row-delete" @click="removeMember(member)">删除</button>',
                ),
            ]
        },
        notes=["3 个行内按钮继承同一行的 class，靠 click 处理函数区分，替换串已带 openDetail/openEdit/removeMember"],
    ),
    Patch(
        batch="PR-04",
        title="/loans 借阅管理：状态 tab + 续借/还书",
        files={
            "frontend/src/views/LoansView.vue": [
                Edit(
                    old='              type="button"\n              class="tab"\n              :class="{ \'tab-active\': filters.status === tab.value }"',
                    new='              type="button"\n              class="tab"\n              :data-testid="`loans-tab-${tab.value || \'all\'}`"\n              :class="{ \'tab-active\': filters.status === tab.value }"',
                ),
                Edit(
                    old='                  class="btn btn-sm btn-ghost"\n                  :disabled="!loan.renewable"',
                    new='                  class="btn btn-sm btn-ghost"\n                  data-testid="loans-row-renew"\n                  :disabled="!loan.renewable"',
                ),
                Edit(
                    old='                  class="btn btn-sm btn-primary"\n                  @click="giveBack(loan)"',
                    new='                  class="btn btn-sm btn-primary"\n                  data-testid="loans-row-return"\n                  @click="giveBack(loan)"',
                ),
            ]
        },
        notes=[
            "loans-tab 用动态 testid，由业务枚举 tab.value 派生（非索引派生），符合 TESTID-GUIDE 的例外条款",
            "续借/还书用行内按钮的 class+disabled 组合定位（两处 class 相同，靠 :disabled 区分）",
        ],
    ),
]


def apply_edits(text: str, edits: list[Edit], label: str) -> str:
    for edit in edits:
        count = text.count(edit.old)
        if count != 1:
            raise SystemExit(f"[{label}] 匹配 {count} 次（要求恰好 1 次）:\n{edit.old[:160]}")
        text = text.replace(edit.old, edit.new, 1)
    return text


def git_diff(old_root: Path, new_root: Path, rel: str) -> str:
    """用 git diff --no-index 生成补丁，再把文件头改写为仓内相对路径。

    注意：Windows 下 --no-index 会把绝对路径（含盘符与 ~ 短名）写进 ---/+++ 行并加引号，
    必须在**生成后正则重写**，否则 `git apply` 找不到文件。
    """
    cmd = [
        "git", "-c", "core.autocrlf=false", "diff", "--no-index", "--no-color", "--unified=3",
        str(old_root / rel), str(new_root / rel),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
    if proc.returncode not in (0, 1):
        raise SystemExit(f"git diff 失败: {proc.stderr[:400]}")
    out = proc.stdout
    lines = out.splitlines(keepends=True)
    header: list[str] = []
    body: list[str] = []
    dropping = False
    for line in lines:
        if line.startswith("diff --git"):
            header.append(f"diff --git a/{rel} b/{rel}" + chr(10))
            dropping = True
            continue
        if dropping:
            # 丢弃 --no-index 产生的 index / --- / +++ 三行，随后重建
            if line.startswith(("index ", "--- ", "+++ ")):
                continue
            header.append(f"--- a/{rel}" + chr(10))
            header.append(f"+++ b/{rel}" + chr(10))
            dropping = False
        body.append(line)
    return "".join(header + body)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    index = ["# 可 git apply 的补丁清单", "",
             f"> 目标仓：`{TARGET}`　基线 commit：`{head_commit()}`",
             "> 生成方式：读仓内当前内容 → 内存编辑 → `git diff --no-index` 计算 → 修正为 `a/` `b/` 前缀",
             "> **生成过程未修改目标仓**（只读取）。", ""]

    for patch in PATCHES:
        chunks: list[str] = []
        touched: list[str] = []
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            for rel, edits in patch.files.items():
                source = TARGET / rel
                if not source.is_file():
                    raise SystemExit(f"目标文件不存在: {source}")
                original = source.read_text(encoding="utf-8")
                updated = apply_edits(original, edits, rel)
                for side, content in (("old", original), ("new", updated)):
                    target = tmp_root / side / rel
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(content, encoding="utf-8", newline="\n")
                chunks.append(git_diff(tmp_root / "old", tmp_root / "new", rel))
                touched.append(rel)

        name = f"{patch.batch}.patch"
        body = "".join(chunks)
        header = (
            f"Subject: [{patch.batch}] {patch.title}\n\n"
            + "".join(f"- {note}\n" for note in patch.notes)
            + f"- 影响文件 {len(touched)} 个，共 {sum(len(v) for v in patch.files.values())} 处改动\n\n"
        )
        (OUT / name).write_text(header + body, encoding="utf-8", newline="\n")
        index.append(f"- **{patch.batch}** {patch.title} — `{name}`（{len(touched)} 文件 / "
                     f"{sum(len(v) for v in patch.files.values())} 处）")
        print(f"{name}: {len(touched)} files, {len(body.splitlines())} diff lines")

    index += ["", "## 应用方式", "", "```bash",
              "cd F:/AI_Pro_04",
              "git apply --check F:/AI4TESTS/reports/retest/AI_Pro_04/patches/PR-01.patch",
              "git apply --check F:/AI4TESTS/reports/retest/AI_Pro_04/patches/PR-02.patch",
              "# …… 逐个 check 通过后再 apply", "```", "",
              "## 建议顺序", "",
              "| 顺序 | 补丁 | 应用后 `KB_MAX_P0` |", "|---|---|---|",
              "| 1 | PR-01 | 8 |", "| 2 | PR-02 | 6 |", "| 3 | PR-03 | 3 |", "| 4 | PR-04 | 0 |", ""]
    (OUT / "README.md").write_text("\n".join(index), encoding="utf-8")
    print("README.md written")
    return 0


def head_commit() -> str:
    proc = subprocess.run(["git", "-C", str(TARGET), "rev-parse", "--short", "HEAD"],
                          capture_output=True, text=True)
    return proc.stdout.strip() or "unknown"




def verify_in_sandbox() -> int:
    """在临时目录里真正 apply 一遍，验证补丁可用且未产生删除。"""
    files = sorted({rel for patch in PATCHES for rel in patch.files})
    with tempfile.TemporaryDirectory() as tmp:
        sandbox = Path(tmp) / "sandbox"
        for rel in files:
            dst = sandbox / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(TARGET / rel, dst)
        run = lambda *args: subprocess.run(list(args), capture_output=True, text=True, encoding="utf-8")
        for cmd in (
            ["git", "-C", str(sandbox), "init", "-q"],
            ["git", "-C", str(sandbox), "config", "core.autocrlf", "false"],
            ["git", "-C", str(sandbox), "config", "user.email", "verify@local"],
            ["git", "-C", str(sandbox), "config", "user.name", "verify"],
            ["git", "-C", str(sandbox), "add", "-A"],
            ["git", "-C", str(sandbox), "commit", "-qm", "baseline"],
        ):
            result = run(*cmd)
            if result.returncode != 0:
                print(f"[verify] 沙箱初始化失败: {result.stderr[:200]}", file=sys.stderr)
                return 2

        for patch in PATCHES:
            result = run("git", "-C", str(sandbox), "apply", str(OUT / f"{patch.batch}.patch"))
            status = "ok" if result.returncode == 0 else f"FAIL {result.stderr[:120]}"
            print(f"[verify] {patch.batch} apply {status}")
            if result.returncode != 0:
                return 1

        diff = run("git", "-C", str(sandbox), "diff").stdout
        added = [line for line in diff.splitlines() if line.startswith("+") and not line.startswith("+++")]
        removed = [line for line in diff.splitlines() if line.startswith("-") and not line.startswith("---")]
        testids = re.findall(r'^\+\s*.*?:?data-testid="([^"]+)"', diff, re.M)

        print(f"[verify] 新增行 {len(added)} / 删除行 {len(removed)} / testid {len(testids)}")

        # 纯度校验：每一条删除行都必须有"只加了 testid 属性"的对应新增行
        problems = []
        for line in removed:
            body = line[1:].strip()
            matched = False
            for add in added:
                candidate = add[1:]
                # 把新增行里的 data-testid="..." / :data-testid="..." 去掉，应与删除行完全一致
                stripped = re.sub(r'\s*(?::)?data-testid="[^"]*"', "", candidate)
                if stripped.strip() == body:
                    matched = True
                    break
            if not matched:
                problems.append(line)
        if problems:
            print("[verify] 存在非预期的删除行:", problems[:3], file=sys.stderr)
            return 1
        if len(testids) != 14:
            print(f"[verify] testid 数量 {len(testids)} != 14", file=sys.stderr)
            return 1
        print("[verify] 通过：4 个补丁可直接 apply，14 个 testid 全部落地，无删除操作")
    return 0


if __name__ == "__main__":
    code = main()
    sys.exit(code or verify_in_sandbox())
