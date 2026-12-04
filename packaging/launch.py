"""PyInstaller 打包入口。

以脚本方式运行时包上下文不存在,必须用绝对导入;
窗口入口统一走 twinscope.gui.main:main。
"""
import sys

from twinscope.gui.main import main

if __name__ == "__main__":
    sys.exit(main())
