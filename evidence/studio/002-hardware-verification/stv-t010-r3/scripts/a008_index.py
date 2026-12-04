"""Apply the A-008 allowlist row: existing test_renode_verilator_execution.py entry gains owner STV-T010."""
import hashlib, json, sys
from pathlib import Path
spec = Path(sys.argv[1])
PATH = "tests/integration/test_renode_verilator_execution.py"
SUFFIX = (" A-008 STV-T010: test_native_direct_renode_run_retains_actual_two_phase_capture repeats the native run "
          "(at most 3 attempts) only when an attempt fails the 10 ms /proc sampling-gap bound alone; product code unchanged.")
allow_path, trace_path = spec / "implementation-files.json", spec / "traceability.json"
allow, trace = json.loads(allow_path.read_text()), json.loads(trace_path.read_text())
files = trace["planned_files"]
[entry] = [e for e in allow["files"] if e["repository"] == "xverse-studio" and e["path"] == PATH]
[planned] = [f for f in files if f["repository"] == "xverse-studio" and f["path"] == PATH]
assert "STV-T010" not in entry["tasks"]
entry["tasks"] = entry["tasks"] + ["STV-T010"]
entry["reason"] += SUFFIX
entry["amendment"] = "A-008"
task_req = trace["reverse_maps"]["task_to_requirements"]
planned["task_ids"] = entry["tasks"]
planned["allowlist_reason"] = entry["reason"]
planned["requirement_ids"] = sorted(set(planned["requirement_ids"]) | set(task_req["STV-T010"]))
planned["acceptance_case_ids"] = sorted(set(planned["acceptance_case_ids"]) | {"RV-AC22"})
rm = trace["reverse_maps"]
rm["file_to_tasks"] = {f["id"]: f["task_ids"] for f in files}
rm["file_to_requirements"] = {f["id"]: f["requirement_ids"] for f in files}
rm["file_to_cases"] = {f["id"]: f["acceptance_case_ids"] for f in files}
tf, rf = {}, {}
for f in files:
    for t in f["task_ids"]: tf.setdefault(t, []).append(f["id"])
    for r in f["requirement_ids"]: rf.setdefault(r, []).append(f["id"])
rm["task_to_files"] = {t: tf.get(t, []) for t in rm["task_to_files"]}
rm["requirement_to_files"] = {r: rf.get(r, []) for r in rm["requirement_to_files"]}
for task in trace["tasks"]: task["planned_file_ids"] = tf.get(task["id"], [])
for case in trace["acceptance_cases"]:
    case["planned_test_file_ids"] = [f["id"] for f in files if f["kind"] == "test" and case["id"] in f["acceptance_case_ids"]]
ab = (json.dumps(allow, indent=2, ensure_ascii=False) + "\n").encode()
trace["canonical_authority"]["allowlist_sha256"] = hashlib.sha256(ab).hexdigest()
allow_path.write_bytes(ab)
trace_path.write_text(json.dumps(trace, indent=2, ensure_ascii=False) + "\n")
print(planned["id"], planned["task_ids"], planned["requirement_ids"], planned["acceptance_case_ids"])
