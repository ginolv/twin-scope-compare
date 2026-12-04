# TwinScope 双镜比对(Python 版)

C++ 版 [twin-scope-compare-cpp](../twin-scope-compare-cpp) 的 **PySide6 + Python** 复刻(核心 MVP):
**文件夹比较**(只读浏览 + 双击下钻)与**自绘只读文本比较**(填充行对齐 + 中央连接带 + 行内差异 + 差异导航)。

## 功能一览

| 视图 | 主要能力 |
|---|---|
| **文件夹** | 递归扫描 + 同一/差异/仅左/仅右判定(timestamp/size/binary/content 四种模式);树形浏览与过滤(仅左/仅右/差异/相同);目录聚合染色;双击文件下钻文本比较 |
| **文本** | 自绘只读双视图:填充行对齐 + 中央连接带;整行差异染色 + 词/字符级行内染色;F7/Shift+F7(或 Alt+↓/↑)差异导航;行选择与 Ctrl+C 复制;视口虚拟化渲染,大文件不卡 |
| **工程** | 明/暗主题(跟随系统);内置规则集 default/text/source-code/binary;忽略空白/大小写/空行只影响判定不改原文;最近路径记忆 |

## 架构

```
src/twinscope/core   引擎层(纯 Python 标准库,禁 Qt——依赖 lint 测试强制)
                     扫描 · Myers diff · 填充行映射 · 规则 · 编码 · blake2b 哈希
src/twinscope/app    应用层(QThread worker 编排 / 文本装载护栏)
src/twinscope/gui    界面层(PySide6 Widgets + QAbstractScrollArea 自绘)
tests                单元测试(引擎零 Qt)+ GUI offscreen 冒烟
```

## 环境要求

- Python ≥ 3.11
- 运行时依赖仅:`PySide6 ≥ 6.6`、`charset-normalizer ≥ 3.3`

## 安装与运行

```sh
python -m pip install -e ".[dev]"
python -m twinscope.gui.main_window    # 或安装后直接运行 twinscope
```

## 测试

```sh
python -m pytest                       # 全部测试(引擎无需显示器)
# GUI 冒烟自动运行于 QT_QPA_PLATFORM=offscreen
```

## 注意事项

- **大文件**:文本文件超过 200 MB 会先弹窗确认;扫描与 diff 均在后台线程,可取消。
- **文件夹默认比较模式为 binary**:仅比较大小 + 前 64 KiB 快哈希(与 C++ 版一致,大目录秒级);引擎已支持 timestamp/size/binary/content 四种模式,模式选择器留作扩展。
- **二进制文件**:下钻时文件头探测,提示暂无十六进制视图(扩展点)。
- **规则只影响判定**:切换"忽略空白"等选项不修改任何文件内容。
- **非目标(扩展点)**:同步写操作、Diff3 合并、表格/图片/十六进制视图、会话 `.tsc`、报告导出、英文界面、行内编辑、CLI。

## 与 C++ 版的对应

| Python | C++ |
|---|---|
| `core/diff/myers.py` + `engine.py` | `src/core/diff/DiffEngine.cpp` + `Myers.cpp` |
| `core/scan/scanner.py` | `src/core/scan/FolderScanner.cpp` |
| `core/rules/ruleset.py` | `src/core/rules/RuleSet.cpp` + `GlobMatcher.cpp` |
| `core/text/encoding.py` | `src/core/text/EncodingDetector.cpp`(uchardet → charset-normalizer) |
| `gui/text_view.py` + `gutter.py` | `src/gui/` 自绘文本视图 + `CenterGutter.h` |
| 依赖 lint 测试 | `cmake/DependencyLint.cmake` |

## 许可

仓库暂未附带许可文件;依赖 PySide6(LGPLv3,动态链接)与 charset-normalizer,分发前请补齐许可声明。
