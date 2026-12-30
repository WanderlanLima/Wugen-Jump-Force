"""Baixa, converte e põe para lutar uma parte dos personagens dos releases.

  python testar.py lista SAIDA.json                 (precisa de gh)
  python testar.py parte ASSETS.json N DE PASTA     (RUGEN, LUTA, DADOS, MOTOR)
  python testar.py juntar RELATORIO ASSETS PASTA SAIDA
  python testar.py conserto ASSETS N DE PASTA       (os de conserto/fora.txt)

Nada nos releases é alterado. PASTA/resultados-N.jsonl tem uma linha por
personagem e PASTA/retratos os retratos; `parte` continua de onde parou.
"""
import collections
import concurrent.futures
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import time

RELEASES = ("jump-force", "jump-force-2")


def lista(out):
    repo, found = os.environ["GH_REPO"], []
    for tag in RELEASES:
        rel = json.loads(subprocess.check_output(["gh", "api", f"repos/{repo}/releases/tags/{tag}"]))
        r = subprocess.check_output(["gh", "api", "--paginate", f"repos/{repo}/releases/{rel['id']}/assets?per_page=100",
                                     "--jq", ".[] | {name, size, digest, url: .browser_download_url}"], text=True)
        for a in map(json.loads, r.splitlines()):
            a["sha256"] = (a.pop("digest") or "").removeprefix("sha256:")
            found.append(a)
    found.sort(key=lambda a: a["name"])
    pathlib.Path(out).write_text(json.dumps(found, ensure_ascii=False))
    print(len(found), "arquivos")


def run(cmd, limit):
    t = time.time()
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=limit)
        return r.returncode, r.stdout, r.stderr, time.time() - t
    except subprocess.TimeoutExpired:
        return None, "", "passou do tempo", time.time() - t


def one(a, base):
    """What became of one zip; `stage` says where it stopped."""
    got = {"zip": a["name"], "ok": False, "stage": "baixar"}
    work = base / "tmp" / a["name"][:-4]
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    zip_ = work / a["name"]
    try:
        code, _, err, _ = run(["curl", "-sSfL", "--retry", "4", "--retry-all-errors", "-m", "600", "-o", str(zip_), a["url"]], 1500)
        if code != 0:
            return got | {"why": err.strip()[-300:]}
        if hashlib.sha256(zip_.read_bytes()).hexdigest() != a["sha256"]:
            return got | {"why": "o arquivo baixado não confere"}
        got["stage"] = "converter"
        out = work / "out"
        # como o jogo faz: o zip vira .rgc de uma vez
        rgc = work / (a["name"][:-4] + ".rgc")
        code, _, err, secs = run([os.environ["RUGEN"], "convert", str(zip_), str(rgc)], 600)
        got["convert_s"] = round(secs, 1)
        if code != 0 or not rgc.is_file():
            return got | {"why": err.strip()[-300:] or f"código {code}"}
        zip_.unlink()
        got["stage"] = "conferir"
        code, _, err, _ = run([os.environ["RUGEN"], "catalog-item", str(rgc), "--out", str(out), "--data", os.environ["DADOS"]], 600)
        if code != 0 or not (out / "item.json").is_file():
            return got | {"why": err.strip()[-300:] or f"código {code}"}
        made = json.loads((out / "item.json").read_text())
        chars = [i for i in made["items"] if i["kind"] == "char"]
        if not chars:
            return got | {"why": "; ".join(f["error"] for f in made["failed"])[:400] or "nenhum lutador"}
        i = chars[0]
        got |= {"id": i["id"], "name": i["name"], "author": i["author"], "size": i["size"], "fingerprint": i["fingerprint"]}
        if i.get("face"):
            shutil.copy(out / i["face"]["file"], base / "retratos")
            got["face"] = i["face"]
        got["stage"] = "lutar"
        code, text, err, secs = run([os.environ["LUTA"], str(out / i["file"])], 400)
        got |= {"fight_s": round(secs, 1), "fight": text.strip()[-600:]}
        if code != 0 or not text.strip():
            return got | {"why": err.strip()[-300:] or f"código {code}"}
        verdict = text.strip().split(" | ")[0]
        got["verdict"] = verdict
        if verdict.startswith("FALHA_CARREGAR"):
            return got | {"why": verdict}
        return got | {"ok": True, "stage": "fim"}
    except Exception as e:
        return got | {"why": f"{type(e).__name__}: {e}"[:300]}
    finally:
        shutil.rmtree(work, ignore_errors=True)


def parte(assets, n, of, base):
    base = pathlib.Path(base)
    (base / "retratos").mkdir(parents=True, exist_ok=True)
    mine = [a for a in json.load(open(assets)) if a["name"].endswith(".zip")][int(n)::int(of)]
    out = base / f"resultados-{n}.jsonl"
    done = {json.loads(l)["zip"] for l in out.read_text().splitlines()} if out.exists() else set()
    todo = [a for a in mine if a["name"] not in done]
    with open(out, "a") as f, concurrent.futures.ThreadPoolExecutor(int(os.environ.get("JUNTOS", 2))) as pool:
        for k, r in enumerate(pool.map(lambda a: one(a, base), todo), 1):
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
            f.flush()
            print(f"{k}/{len(todo)}", "ok " if r["ok"] else "NAO", r["zip"], r.get("verdict", ""), r.get("why", ""), flush=True)


def rounds(rgc, seeds, hands=False):
    """Fights against KFM, one for each seed: (clean ones, what they said).
    `hands`: someone presses its buttons, instead of the CPU."""
    os.environ.pop("MAOS", None)
    if hands:
        os.environ["MAOS"] = "1"
    said = []
    for n in range(1, seeds + 1):
        os.environ["SEED"] = str(n)
        _, text, _, _ = run([os.environ["LUTA"], str(rgc)], 120)
        said.append(text.strip().split(" | ")[0] or "CAIU")
    bad = ("PRESO", "PARADO", "NAO_CAUSOU", "POSICAO", "FALHA", "CAIU")
    return sum(not any(b in v for b in bad) for v in said), said


def made_of(zip_, out):
    """The content file and what is known of the fighter in `zip_`, as the game makes it."""
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    rgc = out / (zip_.stem + ".rgc")
    code, _, err, _ = run([os.environ["RUGEN"], "convert", str(zip_), str(rgc)], 600)
    if code != 0 or not rgc.is_file():
        return None, err.strip()[-200:]
    code, _, err, _ = run([os.environ["RUGEN"], "catalog-item", str(rgc), "--out", str(out / "i"), "--data", os.environ["DADOS"]], 600)
    made = json.loads((out / "i" / "item.json").read_text()) if code == 0 else {"items": [], "failed": [{"error": err[-200:]}]}
    if not made["items"]:
        return None, "; ".join(f["error"] for f in made["failed"])[:300]
    return made["items"][0], None


def mend(a, base):
    """One of those left out: mended if it does not load, and eight fights."""
    here = pathlib.Path(__file__).parent
    work = base / "tmp" / a["name"][:-4]
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    got = {"zip": a["name"], "ok": False}
    try:
        src = work / a["name"]
        code, _, err, _ = run(["curl", "-sSfL", "--retry", "4", "--retry-all-errors", "-m", "600", "-o", str(src), a["url"]], 1500)
        if code != 0 or hashlib.sha256(src.read_bytes()).hexdigest() != a["sha256"]:
            return got | {"why": f"download: {err[-200:]}"}
        own = here / "conserto/originais" / (a["name"][:-4] + ".dll")
        commons = [own] if own.is_file() else [pathlib.Path(os.environ["DADOS"]) / "common1.cns", *sorted((here / "conserto/comuns").glob("*.cns"))]
        tries = []
        for c in commons:
            z = work / c.stem / a["name"]
            z.parent.mkdir()
            code, did, _, _ = run(["python3", str(here / "consertar.py"), str(src), str(z), str(c)], 300)
            if code == 3:
                z, did = src, ""
            elif code != 0:
                return got | {"why": "o conserto falhou"}
            item, why = made_of(z, work / "feito")
            if item:
                rgc = work / "feito" / "i" / item["file"]
                clean, said = rounds(rgc, 4)
                # as good as another: the one of the same author
                kin = item["author"].strip().lower().replace(" ", "_").startswith(c.stem.rsplit("-", 1)[0])
                tries.append(((clean, -sum("INEXISTENTE" in v for v in said), kin), c.stem, z, did.strip()))
                got.setdefault("tries", {})[c.stem] = [clean, said]
            else:
                got["why"] = why
            if "stcommon" not in did:
                break
        if not tries:
            return got
        best = max(tries, key=lambda t: t[0])
        item, _ = made_of(best[2], work / "feito")
        clean, said = rounds(work / "feito" / "i" / item["file"], 8)
        got |= {"id": item["id"], "name": item["name"], "author": item["author"], "fingerprint": item["fingerprint"],
                "common": best[1] if best[3] else None, "did": best[3], "clean": clean, "fights": said, "ok": clean >= 5}
        played, got["hands"] = rounds(work / "feito" / "i" / item["file"], 6, hands=True)
        fix = json.loads((here / "conserto/remendos.json").read_text(encoding="utf-8")).get(a["name"][:-4], {})
        got |= {"played": played, "ok": "aceito" in fix or (clean >= 5 and played >= 4)}
        got.pop("why", None)
        if item.get("face"):
            shutil.copy(work / "feito" / "i" / item["face"]["file"], base / "retratos")
            got["face"] = item["face"]
        if got["ok"] and best[3]:
            shutil.copy(best[2], base / "zips")
            b = best[2].read_bytes()
            got["fixed"] = {"size": len(b), "sha256": hashlib.sha256(b).hexdigest(), "release": os.environ.get("RELEASE", "consertados")}
        return got
    except Exception as e:
        return got | {"why": f"{type(e).__name__}: {e}"[:300]}
    finally:
        shutil.rmtree(work, ignore_errors=True)


def conserto(assets, n, of, base):
    base = pathlib.Path(base)
    for d in ("retratos", "zips"):
        (base / d).mkdir(parents=True, exist_ok=True)
    here = pathlib.Path(__file__).parent / "conserto"
    names = set((here / "fora.txt").read_text().split())
    if os.environ.get("QUAIS") == "originais":
        names = {p.stem + ".zip" for p in (here / "originais").glob("*.dll")}
    if os.environ.get("QUAIS") == "remendos":
        names = {n + ".zip" for n in json.loads((here / "remendos.json").read_text(encoding="utf-8")) if n != "_"} | {"fiamma_LMT.zip", "Mewtwo.zip"}
    mine = [a for a in json.load(open(assets)) if a["name"] in names][int(n)::int(of)]
    with open(base / f"conserto-{n}.jsonl", "w") as f:
        for a in mine:
            r = mend(a, base)
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
            f.flush()
            print("ok " if r["ok"] else "NAO", r["zip"], r.get("clean"), r.get("common"), r.get("why", ""), flush=True)


def juntar(report, assets, base, out):
    base, out = pathlib.Path(base), pathlib.Path(out)
    out.mkdir(parents=True, exist_ok=True)
    all_ = [json.loads(l) for p in sorted(base.rglob("resultados-*.jsonl")) for l in p.read_text().splitlines()]
    res = {r["zip"]: r for r in all_}
    want = {c["zip"] for c in json.load(open(report, encoding="utf-8"))["chars"]}
    (out / "resultados.json").write_text(json.dumps(res, ensure_ascii=False, indent=0))
    stop = collections.Counter(r["stage"] for r in res.values() if not r["ok"])
    kinds = collections.Counter(v.split("_ESTADO")[0].split(" ")[0] for r in res.values() if r["ok"] for v in r["verdict"].split(", "))
    lines = [f"Testados: {len(res)} de {len(want)}", f"Entram: {sum(r['ok'] for r in res.values())}",
             f"Não entram, por etapa: {dict(stop)}", f"Avisos das lutas: {dict(kinds)}",
             f"Sem teste: {sorted(want - set(res))[:50]}", ""]
    lines += [f"- {r['zip']} ({r['stage']}): {r.get('why', '')}" for r in res.values() if not r["ok"]]
    text = "\n".join(lines)
    (out / "resumo.txt").write_text(text)
    print(text)


if __name__ == "__main__":
    {"lista": lista, "parte": parte, "juntar": juntar, "conserto": conserto}[sys.argv[1]](*sys.argv[2:])
