"""Baixa, converte e põe para lutar uma parte dos personagens dos releases.

  python testar.py lista SAIDA.json                 (precisa de gh)
  python testar.py parte ASSETS.json N DE PASTA     (RUGEN, LUTA, DADOS, MOTOR)
  python testar.py juntar RELATORIO ASSETS PASTA SAIDA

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
    {"lista": lista, "parte": parte, "juntar": juntar}[sys.argv[1]](*sys.argv[2:])
