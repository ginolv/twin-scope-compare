"""nixmerge 控制台入口(spec §8):pyproject 声明 `nixmerge = nixmerge.gui.main:main`。"""
from .main_window import main

if __name__ == "__main__":
    raise SystemExit(main())
