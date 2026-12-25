# TwinScope 常用开发任务入口(默认目标:help)
# 优先使用仓库 .venv,可用 `make test PYTHON=python3` 覆盖。
PYTHON ?= $(shell [ -x .venv/bin/python ] && echo .venv/bin/python || echo python3)
ROOTDIR = $(PWD)

PREFIX ?= /usr/local
DESTDIR ?=
INSTALL_LIB = $(DESTDIR)$(PREFIX)/lib/twinscope
INSTALL_BIN = $(DESTDIR)$(PREFIX)/bin/twinscope

.PHONY: help test release debug run install uninstall clean

help:
	@echo "用法: make <target>"
	@echo "  test     运行全部测试(GUI 走 offscreen,无需显示器)"
	@echo "  release  构建正式版 onedir 包 → dist/Twinscope/"
	@echo "  debug    构建调试版(onedir + 保留控制台,可看 stdout/报错)→ dist/Twinscope-debug/"
	@echo "  clean    清理构建产物与缓存(build/ dist/ *.spec __pycache__ …)"
	@echo "  run      直接从代码运行此代码"
	@echo "  install  构建并部署到系统:产物 → $(PREFIX)/lib/twinscope,命令 → $(PREFIX)/bin/twinscope(无权限时 sudo make install;可用 PREFIX/DESTDIR 覆盖)"
	@echo "  uninstall 卸载已安装文件(须与 install 使用相同 PREFIX/DESTDIR)"
	@echo "  help     显示本帮助"
	@echo "PYTHON=$(PYTHON)"
	@echo "CWD   =${ROOTDIR}"

test:
	QT_QPA_PLATFORM=offscreen $(PYTHON) -m pytest

release:
	$(PYTHON) packaging/build_exe.py onedir

debug:
	$(PYTHON) packaging/build_exe.py debug

run:
	PYTHONPATH=${ROOTDIR}/src $(PYTHON) -m twinscope.gui.main_window

install:
	mkdir -p $(DESTDIR)$(PREFIX)/bin
	$(PYTHON) packaging/build_exe.py onedir --install $(INSTALL_LIB) --link $(INSTALL_BIN)

uninstall:
	rm -rf $(INSTALL_LIB)
	rm -f $(INSTALL_BIN)

clean:
	rm -rf build dist .pytest_cache .ruff_cache .coverage *.spec src/*.egg-info
	find src tests packaging tools -name '__pycache__' -type d -prune -exec rm -rf {} +
