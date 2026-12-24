# TwinScope 常用开发任务入口(默认目标:help)
# 优先使用仓库 .venv,可用 `make test PYTHON=python3` 覆盖。
PYTHON ?= $(shell [ -x .venv/bin/python ] && echo .venv/bin/python || echo python3)
ROOTDIR = $(PWD)

.PHONY: help test release debug run clean

help:
	@echo "用法: make <target>"
	@echo "  test     运行全部测试(GUI 走 offscreen,无需显示器)"
	@echo "  release  构建正式版 onedir 包 → dist/Twinscope/"
	@echo "  debug    构建调试版(onedir + 保留控制台,可看 stdout/报错)→ dist/Twinscope-debug/"
	@echo "  clean    清理构建产物与缓存(build/ dist/ *.spec __pycache__ …)"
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

clean:
	rm -rf build dist .pytest_cache .ruff_cache .coverage *.spec src/*.egg-info
	find src tests packaging tools -name '__pycache__' -type d -prune -exec rm -rf {} +
