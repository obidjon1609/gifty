"""Check the recorded rent subset against a local, public OpenAPI file, offline."""

import hashlib
import json
import sys
from pathlib import Path


def same(expected, actual, label):
    if expected != actual:
        raise ValueError(f"Contract changed at {label}")


def ref(body):
    schema = body.get("content", {}).get("application/json", {}).get("schema", {})
    return schema.get("$ref", "").split("/")[-1] or None


def check(path):
    spec = json.loads(
        Path(__file__).with_name("marketapp-contract.json").read_text(encoding="utf8")
    )
    content = Path(path).read_bytes()
    live = json.loads(content)
    same(spec["version"], live["info"]["version"], "version")
    for route, row in spec["routes"].items():
        op = live["paths"][route][row["method"].lower()]
        params = {p["name"]: p["schema"] for p in op.get("parameters", [])}
        same(set(row["parameters"]), set(params), route)
        for key, fields in row["parameters"].items():
            for field, value in fields.items():
                same(value, params[key][field], (route, key, field))
        same(row["request"], ref(op.get("requestBody", {})), (route, "request"))
        body = op["responses"]["200"]
        same(row["response"], ref(body), (route, "response"))
        if route.endswith("/tonconnect/"):
            response = body["content"]["application/json"]["schema"]
            same("object", response["type"], "Fragment response")
            same(True, response["additionalProperties"], "Fragment response")
    for key, row in spec["schemas"].items():
        model = live["components"]["schemas"][key]
        same(row["required"], model.get("required", []), (key, "required"))
        same(row["fields"], list(model.get("properties", {})), (key, "fields"))
        same(row["enum"], model.get("enum", []), (key, "enum"))
        for name, fields in row.get("constraints", {}).items():
            for field, value in fields.items():
                same(value, model["properties"][name][field], (key, name, field))
    digest = hashlib.sha256(content).hexdigest()
    same(spec["sha256"], digest, "OpenAPI SHA-256")
    print(
        f"PASS Marketapp public OpenAPI {spec['version']} subset, {len(spec['routes'])} routes and {len(spec['schemas'])} schemas. SHA-256 {digest}"
    )


if __name__ == "__main__":
    check(sys.argv[1])
