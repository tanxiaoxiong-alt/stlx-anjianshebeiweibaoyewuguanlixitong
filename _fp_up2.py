import io
import os
import re
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import flet

p = os.path.join(os.path.dirname(flet.__file__), "controls", "services", "file_picker.py")
src = open(p, encoding="utf-8").read()
i = src.find("class FilePickerFile:")
seg = src[i:i + 2600]
# 只打印字段名与简短注释
for m in re.finditer(r"    (\w+): [^\n]+\n(?:\s+\"\"\"[^\n]*\n(?:[^\n]*\n)*?\s+\"\"\"\n)?", seg):
    print(m.group(0).strip()[:160])
    print("-")