"""根级 conftest：在收集测试前把项目根放到 sys.path 最前面。

必须放在根目录而不是 tests/：pytest 先加载根 conftest，此时任何被测模块
尚未导入，能保证 app / tests 两个包都解析到本仓库，而不会被运行环境里
其它同名包（例如某些站点包自带的 tests 目录）遮蔽。
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) in sys.path:
    sys.path.remove(str(ROOT))
sys.path.insert(0, str(ROOT))
