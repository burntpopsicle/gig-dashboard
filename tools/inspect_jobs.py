import json, sys
sys.stdout.reconfigure(encoding="utf-8")
d = json.load(open(sys.argv[1] if len(sys.argv) > 1 else "docs/data/jobs.json", encoding="utf-8"))
print("active", d["meta"]["active_count"], "| skipped non-us", d["meta"]["skipped_not_us"], "| expired", d["meta"]["skipped_expired"])
for j in d["jobs"]:
    deg = "DEG" if j["degree_required"] else "---"
    print(f"{j['match']:>3} r={j['relevance']:>2} {deg} {j['title'][:58]:<58} | {j['pay_text'][:24]:<24} | {j['hours'][:16]:<16} | {j['location_scope'][:14]:<14} | {','.join(j['tags'])[:36]}")
