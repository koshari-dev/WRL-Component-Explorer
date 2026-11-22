from pathlib import Path
import re
import sys
import gzip

source = Path(sys.argv[1])
output = Path(sys.argv[2])

raw = source.read_bytes()
if raw.startswith(bytes([31, 139])):
    raw = gzip.decompress(raw)

text = raw.decode("utf-8", errors="replace")
text, scripts = re.subn(r'"javascript:\s*(?:\\.|[^"\\])*"', '""', text, flags=re.IGNORECASE)
text, routes = re.subn(r"^[ \t]*ROUTE[^\r\n]*(?:\r?\n|$)", "", text, flags=re.MULTILINE)

output.parent.mkdir(parents=True, exist_ok=True)
output.write_text(text, encoding="utf-8")

print("Preprocessing complete")
print("JavaScript URLs neutralised:", scripts)
print("ROUTE statements removed:", routes)
print("Output:", output)
