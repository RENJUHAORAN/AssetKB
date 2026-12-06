from pathlib import Path

H = "sha256:" + "0" * 64
TEMPLATE = """  - id: {id}
    type: {type}
    title: {id}
    domain: order
    source:
      kind: {kind}
      refs:
        - {ref}
    confidence: high
    valid_from: "2026-12-06"
    valid_to: null
    owner: t
    status: active
    tags: []
    external_ids: []
    content_hash: {h}
    version: 1
    updated_at: "2026-12-06T00:00:00Z"
    props: {props}
"""

CODE = "ref_kind: code, file: {f}, line: 1"
MANUAL = 'ref_kind: manual, by: t, at: "2026-12-06T00:00:00Z"'

specs = [
    ("EV-ORDER-A", "event", "code", CODE.format(f="src/a.py"), "{trigger: 'x'}"),
    ("CASE-ORDER-A", "case", "manual", MANUAL, "{priority: P0}"),
    ("SCRIPT-ORDER-A", "script", "code", CODE.format(f="test_a.py"), "{path: test_a.py, framework: pytest}"),
    ("ORAC-ORDER-A", "oracle", "manual", MANUAL, "{kind: assert, fields: [\"$.passed == True\"]}"),
    ("EV-ORDER-B", "event", "code", CODE.format(f="src/b.py"), "{trigger: 'y'}"),
    ("CASE-ORDER-B", "case", "manual", MANUAL, "{priority: P1}"),
    ("SCRIPT-ORDER-B", "script", "code", CODE.format(f="test_b.py"), "{path: test_b.py, framework: pytest}"),
]

out = ["apiVersion: kb/v1\nkind: NodeList\nmetadata: {domain: order}\nnodes:\n"]
for nid, ntype, kind, ref, props in specs:
    out.append(TEMPLATE.format(id=nid, type=ntype, kind=kind, ref=ref, h=H, props=props))
Path("./spec/nodes/order.yaml").write_text("".join(out), encoding="utf-8")

EDGE = """  - from: {f}
    to: {t}
    predicate: {p}
    source:
      kind: manual
      refs:
        - ref_kind: manual, by: t, at: "2026-12-06T00:00:00Z"
    confidence: high
    valid_from: "2026-12-06"
    valid_to: null
    status: active
    version: 1
    updated_at: "2026-12-06T00:00:00Z"
"""

edges = ["apiVersion: kb/v1\nkind: EdgeList\nmetadata: {domain: order}\nedges:\n"]
for f, t, p in [
    ("SCRIPT-ORDER-A", "CASE-ORDER-A", "EXECUTES"),
    ("ORAC-ORDER-A", "CASE-ORDER-A", "ASSERTS"),
    ("CASE-ORDER-A", "EV-ORDER-A", "COVERS"),
    ("SCRIPT-ORDER-B", "CASE-ORDER-B", "EXECUTES"),
    ("CASE-ORDER-B", "EV-ORDER-B", "COVERS"),
]:
    edges.append(EDGE.format(f=f, t=t, p=p))
Path("./spec/edges/order.yaml").write_text("".join(edges), encoding="utf-8")

for name in ("src/a.py", "src/b.py"):
    Path("/tmp/r4base", name).write_text("# src\n", encoding="utf-8")
Path("./test_a.py").write_text("def test_a():\n    assert True\n", encoding="utf-8")
Path("./test_b.py").write_text("def test_b():\n    assert True\n", encoding="utf-8")
print("fixture written")
