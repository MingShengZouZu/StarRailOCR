"""支持 `python -m starrail_ocr` 运行。"""

import sys
from .cli import main

if __name__ == "__main__":
    sys.exit(main())
