import json, sys, glob
files = sorted(glob.glob(sys.argv[1] + "/relay-*.json"))
t = {"relays": len(files), "connections": 0, "provedConnections": 0, "cliRequests": 0, "cliRequestsWithCookie": 0,
     "violations": 0, "foreignRequests": 0, "foreignWithCredential": 0, "foreignAgents": {},
     "cliRequestsOnUnprovedConnections": 0}
for f in files:
    v = json.load(open(f))
    ids = set(v["identities"])
    t["connections"] += len(v["connections"]); t["provedConnections"] += sum(1 for c in v["connections"] if c["proved"])
    t["cliRequests"] += len(v["log"]); t["cliRequestsWithCookie"] += sum(1 for e in v["log"] if e.get("cookie"))
    t["violations"] += len(v["violations"]); t["foreignRequests"] += len(v["foreign"])
    t["foreignWithCredential"] += sum(1 for e in v["foreign"] if e.get("cookie") or e.get("csrf"))
    for e in v["foreign"]:
        a = e.get("agent") or "none"; t["foreignAgents"][a] = t["foreignAgents"].get(a, 0) + 1
    t["cliRequestsOnUnprovedConnections"] += sum(1 for e in v["log"] if e["peer"] not in ids)
print(json.dumps(t, sort_keys=True))
