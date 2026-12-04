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
python -m pip install -e ".[dev]"      # 运行时依赖 PySide6/charset-normalizer,dev 附带 pytest 与 pyinstaller
```

## 从源码启动 GUI

```sh
cd twin-scope-compare-py

# 方式一:模块方式直接启动(无需安装入口)
.venv/Scripts/python.exe -m twinscope.gui.main_window

# 方式二:editable 安装后的入口命令(等价)
python -m pip install -e .
twinscope
```

> Linux/macOS 将 `.venv/Scripts/python.exe` 换成 `.venv/bin/python`;
> 无显示器环境加环境变量 `QT_QPA_PLATFORM=offscreen`。

## 打包 GUI 为 exe(Windows,PyInstaller)

打包入口是 `packaging/launch.py`(绝对导入的启动器——PyInstaller 以脚本方式运行入口文件,包内相对导入会失效):

```sh
.venv/Scripts/python.exe -m pip install -e ".[dev]"   # dev 依赖已含 pyinstaller>=6

# onedir 模式(推荐):产物 dist/Twinscope/Twinscope.exe,整个 dist/Twinscope 目录即绿色版
.venv/Scripts/python.exe -m PyInstaller --noconfirm --windowed --name Twinscope packaging/launch.py

# onefile 模式:产物 dist/Twinscope-onefile.exe,单文件、启动稍慢
.venv/Scripts/python.exe -m PyInstaller --noconfirm --windowed --onefile --name Twinscope-onefile packaging/launch.py
```

`--windowed` 隐藏控制台;分发只需拷贝 `dist/Twinscope/` 目录(约 117 MB,含 PySide6 运行时)或单个 `Twinscope-onefile.exe`。构建产生的 `build/`、`dist/`、`*.spec` 已被 gitignore。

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
