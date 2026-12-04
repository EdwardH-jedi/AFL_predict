"""Assemble the page: template.html + data.json -> afl_ground.html (data embedded as JSON)."""
import sys

tpl, data, out = sys.argv[1:4]
js = open(data, encoding="utf-8").read().replace("</", "<\\/")
html = open(tpl, encoding="utf-8").read().replace("/*DATA*/", js)
open(out, "w", encoding="utf-8").write(html)
print("wrote", out, len(html) // 1024, "KB")
