import os
import zipfile

folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), "raw")
old, new, bad = 0, 0, []

for f in sorted(os.listdir(folder)):
    if not f.endswith(".zip"):
        continue
    if not zipfile.is_zipfile(os.path.join(folder, f)):
        bad.append(f)
    elif f.startswith("BhavCopy_NSE_CM"):
        new += 1
    else:
        old += 1

print("old format files:", old)
print("UDiFF files:", new)
print("corrupt files:", bad)