"""Makes jumpforce.json, the list the game reads when somebody searches for
"jump force".

  python lista.py relatorio.json assets.json PASTA [resultados.json retratos/ URL]

assets.json: [{name, size, sha256, url}] of the releases. resultados.json (from
the test): {zip name: {ok, fingerprint, face}}; those that failed stay out.
conserto.json beside resultados.json (from consertar.yml: {zip name: {ok, clean,
fixed}}) has the last word on those it names.
Everything to publish goes to PASTA: jumpforce.json and the portraits, in packs
the game gets from URL/<pack>.
"""
import collections
import hashlib
import json
import re
import pathlib
import sys
import zipfile

MENDED = "https://github.com/WanderlanLima/Wugen-Jump-Force/releases/download/"


# loads, but froze in one state for over 20 s of its fight or never hit
DOUBTFUL = re.compile("PRESO|PARADO|NAO_CAUSOU|POSICAO")
# portraits a pack: the first ones show while the others are on their way
PACK = 200


def pack(items, faces, out, base):
    """Puts the portraits in packs and tells every item which one has its own."""
    packs, with_face = [], [i for i in items if i["face"]]
    for n in range(0, len(with_face), PACK):
        part = with_face[n:n + PACK]
        tmp = out / "retratos.tmp"
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED) as z:
            for name in sorted({i["face"]["file"] for i in part}):
                # (a fixed date: the same portraits make the same pack)
                z.writestr(zipfile.ZipInfo(name), (faces / name).read_bytes())
        b = tmp.read_bytes()
        sha = hashlib.sha256(b).hexdigest()
        name = f"retratos-{sha[:12]}.zip"
        tmp.replace(out / name)
        for i in part:
            i["face"] = i["face"] | {"pack": name}
        packs.append({"file": name, "url": f"{base}/{name}", "size": len(b), "sha256": sha})
    return packs


def main(a):
    report, assets, out = a[0], a[1], pathlib.Path(a[2])
    out.mkdir(parents=True, exist_ok=True)
    tested = json.load(open(a[3], encoding="utf-8")) if len(a) > 3 else None
    chars = json.load(open(report, encoding="utf-8"))["chars"]
    beside = pathlib.Path(a[3]).with_name("conserto.json") if tested is not None else None
    if beside and beside.is_file():
        tested |= json.loads(beside.read_text(encoding="utf-8"))
    files = {i["name"]: i for i in json.load(open(assets, encoding="utf-8"))}
    shown = lambda c: (c["display"] or c["name"]).strip()
    many = collections.Counter(shown(c).lower() for c in chars)
    items, left = [], []
    for c in chars:
        f, stem = files.get(c["zip"]), c["zip"][:-4]
        t = {} if tested is None else tested.get(c["zip"], {"ok": False})
        if t.get("fixed"):
            f = t["fixed"] | {"url": MENDED + t["fixed"].get("release", "consertados") + "/" + c["zip"]}
        if not f or not f.get("sha256") or not t.get("ok", True) or DOUBTFUL.search(t.get("verdict", "")):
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
    packs = pack(items, pathlib.Path(a[4]), out, a[5]) if len(a) > 5 else []
    # who the online play refuses: once there, it stays (someone may have an older file)
    known = pathlib.Path(__file__).with_name("offline_only.txt")
    old = known.read_text(encoding="utf-8").splitlines()
    prints = {l for l in old if len(l) == 16 and not l.startswith("#")}
    prints |= {t["fingerprint"][:16] for t in (tested or {}).values() if t.get("fingerprint")}
    known.write_text("\n".join([l for l in old if l.startswith("#")] + sorted(prints)) + "\n", encoding="utf-8")
    (out / "offline_only.txt").write_bytes(known.read_bytes())
    with open(out / "jumpforce.json", "w", encoding="utf-8") as f:
        json.dump({"version": 1, "items": items, "packs": packs}, f, ensure_ascii=False,
                  separators=(",", ":"))
    print(len(items), "na lista;", len(left), "de fora;", sum(bool(i["face"]) for i in items), "com retrato;", len(packs), "pacotes")


if __name__ == "__main__":
    main(sys.argv[1:])
