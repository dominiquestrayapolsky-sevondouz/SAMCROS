#!/usr/bin/env python3
"""Fail-closed reference interpreter for the SAMCROS monC v0.3 bootstrap subset."""
import argparse, json, re, sys
from pathlib import Path

CALL = re.compile(r'^(Point|Anchor|Caps)\((.*)\)$')
STR = re.compile(r'^"([^"\\]*(?:\\.[^"\\]*)*)"$')

class MonCError(ValueError): pass

def parse(source):
    result = {}
    for n, raw in enumerate(source.splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line: continue
        m = CALL.fullmatch(line)
        if not m: raise MonCError(f"line {n}: unsupported syntax")
        key, body = m.groups()
        if key in result: raise MonCError(f"line {n}: duplicate {key}")
        if key == "Point":
            sm = STR.fullmatch(body.strip())
            if not sm: raise MonCError(f"line {n}: Point requires one quoted string")
            result[key] = bytes(sm.group(1), "utf-8").decode("unicode_escape")
        elif key == "Anchor":
            value = body.strip().strip('"')
            if value not in ("<0", "=5", ">1"):
                raise MonCError(f"line {n}: Anchor must be <0, =5, or >1")
            result[key] = value
        else:
            parts = [x.strip() for x in body.split(",")]
            if len(parts) != 3: raise MonCError(f"line {n}: Caps requires operation, target, capability")
            opm = STR.fullmatch(parts[0])
            tm = re.fullmatch(r'target="([^"]+)"', parts[1])
            cm = re.fullmatch(r'capability="([^"]+)"', parts[2])
            if not (opm and tm and cm): raise MonCError(f"line {n}: invalid Caps fields")
            result[key] = {"operation":opm.group(1), "target":tm.group(1), "capability":cm.group(1)}
    missing = {"Point","Anchor","Caps"} - result.keys()
    if missing: raise MonCError("missing stage(s): " + ", ".join(sorted(missing)))
    return result

def evaluate(ast):
    decision = ast["Anchor"]
    plan = {"point":ast["Point"], "decision":decision, "caps":ast["Caps"]}
    if decision == "<0":
        plan["status"] = "rejected"
        plan["reason"] = "Anchor rejected; backend will not be called"
    elif decision == "=5":
        plan["status"] = "held"
        plan["reason"] = "Anchor requests reflection; more evidence is required"
    else:
        plan["status"] = "validated"
        plan["reason"] = "Structure validated; capability authorization and backend dispatch are NOT implemented"
    return plan

def main():
    ap=argparse.ArgumentParser(description="SAMCROS native monC bootstrap")
    ap.add_argument("source")
    ap.add_argument("--check", action="store_true", help="parse and validate without evaluating")
    ns=ap.parse_args()
    try:
        ast=parse(Path(ns.source).read_text(encoding="utf-8"))
        if ns.check: print("monC: syntax and required stages PASS"); return 0
        print(json.dumps(evaluate(ast), indent=2, ensure_ascii=False))
        return 0
    except (OSError, MonCError) as e:
        print(f"monC error: {e}", file=sys.stderr); return 1

if __name__=="__main__": raise SystemExit(main())
