"""Policy tools: a small rule language, tests, two-person publish, one-step rollback, history and diff.

Plain Python; the REST API, the MCP server and the explainer agent all call these. Policies are versioned text
kept in the store. A policy is published only by a reviewer who did not write it, and only with passing tests.
Default decision is deny.
"""

from __future__ import annotations

import time
from datetime import date
from typing import Any

from app.store import Store

ROLES_AUTHOR = {"policy_author"}
ROLES_REVIEW = {"reviewer"}
ROLES_HISTORY = {"auditor", "reviewer", "policy_author"}
ROLES_ANY = {"policy_author", "reviewer", "auditor", "service"}


class AccessDenied(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class PolicyError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def authorize(store: Store, principal_id: str | None, roles: set[str]) -> dict[str, Any]:
    principal = store.get("principal", principal_id) if principal_id else None
    if principal is None:
        raise AccessDenied("unauthenticated", "X-Principal header is missing or unknown")
    if principal["role"] not in roles:
        raise AccessDenied("forbidden", f"role '{principal['role']}' may not perform this action")
    return principal


# -- rule language ------------------------------------------------------------------------------
# Lines: `allow|deny <action> when <key>=<value> [and <key>=<value> ...]`. Blank lines and # comments are ignored.
# The first matching rule decides. If no rule matches, the decision is deny.

def parse(text: str) -> list[dict[str, Any]]:
    rules = []
    for n, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(" when ", 1)
        head = parts[0].split()
        if len(head) != 2 or head[0] not in {"allow", "deny"}:
            raise PolicyError("syntax", f"line {n}: expected 'allow|deny <action>'")
        conds: dict[str, str] = {}
        if len(parts) == 2:
            for clause in parts[1].split(" and "):
                if "=" not in clause:
                    raise PolicyError("syntax", f"line {n}: condition must be key=value")
                k, v = clause.split("=", 1)
                conds[k.strip()] = v.strip()
        rules.append({"line": n, "effect": head[0], "action": head[1], "when": conds, "text": line})
    return rules


def decide(rules: list[dict[str, Any]], action: str, attributes: dict[str, str]) -> dict[str, Any]:
    for rule in rules:
        if rule["action"] == action and all(attributes.get(k) == v for k, v in rule["when"].items()):
            return {"decision": rule["effect"], "rule_line": rule["line"], "rule": rule["text"]}
    return {"decision": "deny", "rule_line": None, "rule": "default-deny"}


def run_tests(text: str, tests: list[dict[str, Any]]) -> dict[str, Any]:
    rules = parse(text)
    results = []
    for t in tests:
        got = decide(rules, t["action"], t["attributes"])["decision"]
        results.append({"name": t["name"], "expect": t["expect"], "got": got, "passed": got == t["expect"]})
    return {"passed": bool(results) and all(r["passed"] for r in results), "results": results}


def diff_rules(old_text: str, new_text: str) -> dict[str, list[str]]:
    old = {r["text"] for r in parse(old_text)} if old_text else set()
    new = {r["text"] for r in parse(new_text)}
    return {"added": sorted(new - old), "removed": sorted(old - new)}


def describe_rule(line: str) -> str:
    rule = parse(line)[0]
    cond = " and ".join(f"{k} is {v}" for k, v in rule["when"].items()) or "always"
    verb = "allows" if rule["effect"] == "allow" else "denies"
    return f"The policy {verb} '{rule['action']}' when {cond}."


# -- lifecycle ------------------------------------------------------------------------------------

def _current(store: Store, name: str) -> dict[str, Any] | None:
    return store.get("policy", name)


def _version(store: Store, name: str, n: int) -> dict[str, Any]:
    v = store.get("policy_version", f"{name}-v{n}")
    if v is None:
        raise PolicyError("not_found", "policy version not found")
    return v


def create_version(store: Store, name: str, text: str, tests: list[dict[str, Any]], author: str) -> dict[str, Any]:
    parse(text)                                             # syntax errors are reported before anything is stored
    pol = _current(store, name) or store.put("policy", {"id": name, "current_version": None, "previous_version": None,
                                                        "history": []})
    n = max((v["version"] for v in store.list("policy_version") if v["name"] == name), default=0) + 1
    tested = run_tests(text, tests)
    rec = store.put("policy_version", {"id": f"{name}-v{n}", "name": name, "version": n, "text": text, "tests": tests,
                                       "tests_passed": tested["passed"], "status": "draft", "author": author,
                                       "reviewer": None, "created_on": date.today().isoformat()})
    store.put("policy", pol)
    return rec


def submit(store: Store, name: str, n: int, author: str) -> dict[str, Any]:
    v = _version(store, name, n)
    if v["author"] != author:
        raise PolicyError("forbidden", "only the author submits a version")
    if v["status"] != "draft":
        raise PolicyError("conflict", f"version is {v['status']}, not draft")
    if not run_tests(v["text"], v["tests"])["passed"]:
        raise PolicyError("tests_failed", "tests must pass before submission")
    return store.put("policy_version", {**v, "status": "submitted"})


def approve(store: Store, name: str, n: int, reviewer: dict[str, Any]) -> dict[str, Any]:
    v = _version(store, name, n)
    if reviewer["id"] == v["author"]:
        raise PolicyError("conflict", "a policy cannot be approved by its own author")
    if v["status"] != "submitted":
        raise PolicyError("conflict", f"version is {v['status']}, not submitted")
    return store.put("policy_version", {**v, "status": "approved", "reviewer": reviewer["id"]})


def publish(store: Store, name: str, n: int, publisher: dict[str, Any]) -> dict[str, Any]:
    v = _version(store, name, n)
    if publisher["id"] == v["author"] or v.get("reviewer") == v["author"]:
        raise PolicyError("conflict", "a policy cannot be published with its own author as reviewer")
    if v["status"] != "approved" or v.get("reviewer") is None:
        raise PolicyError("conflict", "only an approved version can be published")
    tested = run_tests(v["text"], v["tests"])
    if not tested["passed"]:
        raise PolicyError("tests_failed", "every policy needs passing tests before publish")
    pol = _current(store, name)
    if pol["current_version"] is not None:
        old = _version(store, name, pol["current_version"])
        store.put("policy_version", {**old, "status": "superseded"})
    pol["previous_version"], pol["current_version"] = pol["current_version"], n
    pol["history"] = pol["history"] + [{"version": n, "event": "published", "by": publisher["id"],
                                        "reviewer": v.get("reviewer"), "author": v["author"], "on": date.today().isoformat()}]
    store.put("policy", pol)
    return store.put("policy_version", {**v, "status": "published"})


def rollback(store: Store, name: str, actor: dict[str, Any]) -> dict[str, Any]:
    pol = _current(store, name)
    if pol is None or pol["previous_version"] is None:
        raise PolicyError("conflict", "no previous version to roll back to")
    started = time.monotonic()
    bad, good = pol["current_version"], pol["previous_version"]
    pol["current_version"], pol["previous_version"] = good, bad
    pol["history"] = pol["history"] + [{"version": good, "event": "rolled_back_to", "by": actor["id"],
                                        "reviewer": None, "author": None, "on": date.today().isoformat(), "from": bad}]
    store.put("policy", pol)
    restored = _version(store, name, good)
    store.put("policy_version", {**_version(store, name, bad), "status": "rolled_back"})
    store.put("policy_version", {**restored, "status": "published"})
    return {"name": name, "current_version": good, "rolled_back_from": bad,
            "elapsed_ms": int((time.monotonic() - started) * 1000)}


def history(store: Store, name: str) -> list[dict[str, Any]]:
    rows = [v for v in store.list("policy_version") if v["name"] == name]
    return [{"version": v["version"], "status": v["status"], "author": v["author"], "reviewer": v["reviewer"],
             "tests_passed": v["tests_passed"]} for v in sorted(rows, key=lambda r: r["version"])]


def current_text(store: Store, name: str) -> str:
    pol = _current(store, name)
    return _version(store, name, pol["current_version"])["text"] if pol and pol["current_version"] else ""


def explanation_facts(store: Store, name: str, proposed_text: str) -> list[str]:
    d = diff_rules(current_text(store, name), proposed_text)
    return [f"Adds: {describe_rule(line)}" for line in d["added"]] + [f"Removes: {describe_rule(line)}" for line in d["removed"]]
