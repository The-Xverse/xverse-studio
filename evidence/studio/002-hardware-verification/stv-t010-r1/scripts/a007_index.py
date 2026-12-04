"""Apply the A-007 allowlist row (stdlib only). Usage: python3 a007_index.py <spec dir> [--check]"""
import hashlib, json, sys
from pathlib import Path
spec = Path(sys.argv[1]); CHECK = sys.argv[2:] == ["--check"]
PATH = "tests/contract/test_autoverse_platform_mode.py"
REASON = ("A-007 only: robust timing in test_public_service_start_cancellation_releases_actual_owned_children "
          "(60 s phase-entry wait, 10 s bound from the cancel-command write, bounded 60 s wait loop); "
          "release/ownership assertions unchanged; product code unchanged.")
allow_path, trace_path = spec / "implementation-files.json", spec / "traceability.json"
allow, trace = json.loads(allow_path.read_text()), json.loads(trace_path.read_text())
files = trace["planned_files"]

def consistency():
    ab = allow_path.read_bytes(); t = json.loads(trace_path.read_text()); a = json.loads(ab); fl = t["planned_files"]
    assert hashlib.sha256(ab).hexdigest() == t["canonical_authority"]["allowlist_sha256"], "hash"
    assert len(a["files"]) == len(fl) == t["counts"]["planned_files"], "counts"
    for e, f in zip(a["files"], fl):
        assert (e["repository"], e["path"], e["action"], e["tasks"], e["reason"]) == \
               (f["repository"], f["path"], f["action"], f["task_ids"], f["allowlist_reason"]), f["id"]
    rm = t["reverse_maps"]
    assert rm["path_to_file"] == {f'{f["repository"]}:{f["path"]}': f["id"] for f in fl}
    assert rm["file_to_tasks"] == {f["id"]: f["task_ids"] for f in fl}
    for task in t["tasks"]:
        assert task["planned_file_ids"] == [f["id"] for f in fl if task["id"] in f["task_ids"]], task["id"]
    for case in t["acceptance_cases"]:
        assert case["planned_test_file_ids"] == [f["id"] for f in fl if f["kind"] == "test" and case["id"] in f["acceptance_case_ids"]], case["id"]
    print("consistency ok:", len(fl), "files, allowlist sha256", hashlib.sha256(ab).hexdigest())

if CHECK:
    consistency(); sys.exit(0)
assert ("xverse-studio", PATH) not in {(f["repository"], f["path"]) for f in allow["files"]}
assert len(files) == len(allow["files"]) == 94
tasks = ["STV-T010"]; task_req = trace["reverse_maps"]["task_to_requirements"]
file_id = f"FILE-{len(files) + 1:03d}"
allow["files"].append({"repository": "xverse-studio", "path": PATH, "action": "modify", "tasks": tasks,
                       "reason": REASON, "amendment": "A-007"})
files.append({"id": file_id, "repository": "xverse-studio", "path": PATH, "action": "modify", "task_ids": tasks,
              "kind": "test", "status": "PLANNED", "allowlist_ref": "implementation-files.json",
              "allowlist_reason": REASON, "requirement_ids": sorted({r for t in tasks for r in task_req[t]}),
              "acceptance_case_ids": ["RV-AC22"], "verification_status": "NOT_RUN", "execution_evidence_ids": []})
rm = trace["reverse_maps"]
rm["path_to_file"] = {f'{f["repository"]}:{f["path"]}': f["id"] for f in files}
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
trace["counts"]["planned_files"] = len(files)
ab = (json.dumps(allow, indent=2, ensure_ascii=False) + "\n").encode()
trace["canonical_authority"]["allowlist_sha256"] = hashlib.sha256(ab).hexdigest()
allow_path.write_bytes(ab)
trace_path.write_text(json.dumps(trace, indent=2, ensure_ascii=False) + "\n")
start = spec / "START_HERE.md"; text = start.read_text()
old = "**94 caminhos de produção permitidos (84 + 9 da emenda A-002 + 1 da emenda A-006) e 24 casos NOT_RUN**"
new = "**95 caminhos de produção permitidos (84 + 9 da emenda A-002 + 1 da emenda A-006 + 1 da emenda A-007) e 24 casos NOT_RUN**"
assert text.count(old) == 1; start.write_text(text.replace(old, new))
consistency()
