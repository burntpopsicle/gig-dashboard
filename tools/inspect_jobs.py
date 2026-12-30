import json, sys
sys.stdout.reconfigure(encoding="utf-8")
d = json.load(open(sys.argv[1] if len(sys.argv) > 1 else "docs/data/jobs.json", encoding="utf-8"))
print("active", d["meta"]["active_count"], "| skipped non-us", d["meta"]["skipped_not_us"], "| expired", d["meta"]["skipped_expired"], "| by source", d["meta"].get("by_source"))
for j in d["jobs"]:
    if not j.get("active"):
        continue
    deg = "DEG" if j["degree_required"] else "---"
    src = (j.get("source") or "")[:12]
    also = ("+" + ",".join(j.get("also_sources") or [])) if j.get("also_sources") else ""
    print(f"{j['match']:>3} r={j['relevance']:>2} {deg} {src:<12} {j['title'][:52]:<52} | {j.get('pay_text','')[:22]:<22} | {j.get('location_scope','')[:14]:<14} | {','.join(j.get('tags',[]))[:30]:<30} {also}")
