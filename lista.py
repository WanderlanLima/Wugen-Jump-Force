"""Makes jumpforce.json, the list the game reads when somebody searches for
"jump force".

  python lista.py relatorio.json assets.json saida.json [resultados.json] [retratos.zip URL]

assets.json: [{name, size, sha256, url}] of the releases. resultados.json (from
the test): {zip name: {ok, fingerprint, face}}; those that failed stay out.
"""
import collections
import hashlib
import json
import os
import re
import sys


def main(a):
    report, assets, out = a[:3]
    tested = json.load(open(a[3], encoding="utf-8")) if len(a) > 3 else None
    chars = json.load(open(report, encoding="utf-8"))["chars"]
    files = {i["name"]: i for i in json.load(open(assets, encoding="utf-8"))}
    shown = lambda c: (c["display"] or c["name"]).strip()
    many = collections.Counter(shown(c).lower() for c in chars)
    items, left = [], []
    for c in chars:
        f, stem = files.get(c["zip"]), c["zip"][:-4]
        t = {} if tested is None else tested.get(c["zip"], {"ok": False})
        if not f or not f.get("sha256") or not t.get("ok", True):
            left.append(c["zip"])
            continue
        name = shown(c)
        if many[name.lower()] > 1 or not name:
            # several "Zoro": the folder's name tells them apart
            name = re.sub(r"[_\s]+", " ", re.sub(r"-[0-9a-f]{6}$", "", stem)).strip()
        items.append({
            "kind": "char", "id": "jf-" + stem, "name": name, "author": c["author"],
            "file": c["zip"], "url": f["url"], "size": f["size"], "sha256": f["sha256"],
            "fingerprint": t.get("fingerprint", ""), "face": t.get("face"),
        })
    items.sort(key=lambda i: i["name"].lower())
    packs = []
    if len(a) > 5:
        b = open(a[4], "rb").read()
        packs.append({"file": os.path.basename(a[4]), "url": a[5], "size": len(b),
                      "sha256": hashlib.sha256(b).hexdigest()})
    with open(out, "w", encoding="utf-8") as f:
        json.dump({"version": 1, "items": items, "packs": packs}, f, ensure_ascii=False,
                  separators=(",", ":"))
    print(len(items), "na lista;", len(left), "de fora")


if __name__ == "__main__":
    main(sys.argv[1:])
