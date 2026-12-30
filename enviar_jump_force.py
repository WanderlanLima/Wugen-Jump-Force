#!/usr/bin/env python3
"""Envia os personagens de um MUGEN para os releases do Wugen-Jump-Force.

No Windows, abra o ENVIAR.bat (ele baixa o Python sozinho). Em outro sistema:
  python3 enviar_jump_force.py

- Um .zip por personagem, em releases jump-force, jump-force-2... (o GitHub
  aceita 1000 arquivos em cada um).
- A pasta do MUGEN só é lida: nada nela é alterado ou apagado.
- Pode fechar e abrir de novo: o que já foi enviado é pulado.
- O token não é gravado em lugar nenhum.
"""

from __future__ import annotations

import getpass
import hashlib
import json
import os
import re
import shutil
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

REPO = "WanderlanLima/Wugen-Jump-Force"
TAG = "jump-force"
API = "https://api.github.com"
MIB = 1024 * 1024
ZIP_MAX = 2000 * MIB           # o GitHub aceita menos de 2 GiB por arquivo
PER_RELEASE = 900
HERE = Path(__file__).resolve().parent
WORK = HERE / "temporario"     # um zip por vez, apagado depois de enviado
SENT = HERE / "enviados.json"  # o que já foi, para retomar sem refazer
REPORT = HERE / "relatorio.json"
CERTS = HERE / "certificados.pem"  # as autoridades da Mozilla
# nada disso faz parte de um personagem (.cmd faz: são os comandos dele)
JUNK = {".exe", ".dll", ".bat", ".com", ".scr", ".msi", ".ps1", ".vbs", ".lnk", ".url", ".db", ".ini"}
ARCHIVES = {".zip", ".rar", ".7z"}


class Stop(Exception):
    """Para com uma explicação."""


def human(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return ""


def duration(s: float) -> str:
    m = int(s) // 60
    return f"{m // 60}h{m % 60:02d}" if m >= 60 else f"{m}min" if m else "menos de 1min"


# ---------- leitura dos personagens ----------

def read_def(path: Path) -> list[dict]:
    """O .def lido em cada codificação possível (os antigos não são UTF-8)."""
    raw, out = path.read_bytes(), []
    for enc in ("utf-8-sig", "cp932", "cp1252"):
        try:
            text = raw.decode(enc)
        except UnicodeDecodeError:
            if enc != "cp1252":
                continue
            text = raw.decode("latin-1")
        d, sec = {}, None
        for line in text.splitlines():
            line = line.split(";", 1)[0].strip()
            m = re.match(r"\[(.+?)\]", line)
            if m:
                sec = d.setdefault(m.group(1).strip().lower(), {})
            elif sec is not None and "=" in line:
                k, v = line.split("=", 1)
                sec.setdefault(k.strip().lower(), v.strip().strip('"').strip())
        out.append(d)
    return out


def states(f: Path) -> bool:
    """Um .dll que é texto: há autores que chamam assim o arquivo de estados."""
    if f.suffix.lower() != ".dll":
        return False
    try:
        b = f.read_bytes()
    except OSError:
        return False
    return not b.startswith(b"MZ") and b"\0" not in b and b"statedef" in b.lower()


def files_of(folder: Path) -> tuple[list[Path], int]:
    """O que vai no zip, e quantos arquivos ficam de fora."""
    good, bad = [], 0
    for f in sorted(folder.rglob("*")):
        if f.is_symlink() or not f.is_file():
            continue
        if f.suffix.lower() in JUNK and not states(f):
            bad += 1
        else:
            good.append(f)
    return good, bad


def look(folder: Path, defs: list[Path]):
    """(dados do personagem, None) ou (None, por que não serve)."""
    files, left_out = files_of(folder)
    names = {f.name.lower() for f in files}
    why = "o .def não é de personagem"
    # o .def com o nome da pasta é o principal
    defs = sorted(defs, key=lambda d: (d.stem.lower() != folder.name.lower(), d.name.lower()))
    for path in defs:
        for d in read_def(path):
            f = d.get("files", {})
            if not (f.get("cmd") and f.get("anim")):
                continue
            need = [f[k] for k in ("sprite", "cmd", "anim") if f.get(k)]
            gone = [n for n in need if n.replace("\\", "/").split("/")[-1].lower() not in names]
            if gone:
                why = "faltam arquivos: " + ", ".join(gone)
                continue
            i = d.get("info", {})
            sizes = [x.stat() for x in files]
            sign = hashlib.sha256()
            for x, st in zip(files, sizes):
                sign.update(f"{x.relative_to(folder).as_posix()}|{st.st_size}|{st.st_mtime_ns}\n".encode("utf-8", "replace"))
            return dict(folder=folder, files=files, def_=path.name, bytes=sum(s.st_size for s in sizes),
                        sign=sign.hexdigest(), left_out=left_out, name=i.get("name", ""),
                        display=i.get("displayname", ""), author=i.get("author", ""),
                        mugen=i.get("mugenversion", ""), localcoord=i.get("localcoord", "")), None
    return None, why


def scan(root: Path):
    """Os personagens de uma pasta, também dentro de subpastas que só agrupam."""
    chars, skipped = [], []

    def walk(folder: Path, deep: int):
        for p in sorted(folder.iterdir(), key=lambda p: p.name.lower()):
            rel = p.relative_to(root).as_posix()
            if p.is_symlink():
                continue
            if p.is_file():
                if p.suffix.lower() in ARCHIVES:
                    skipped.append((rel, "está compactado: extraia primeiro"))
                continue
            try:
                defs = [f for f in p.iterdir() if f.is_file() and f.suffix.lower() == ".def"]
                if defs:
                    c, why = look(p, defs)
                    if c:
                        c["rel"] = rel
                        chars.append(c)
                    else:
                        skipped.append((rel, why))
                elif deep < 4 and any(x.is_dir() for x in p.iterdir()):
                    walk(p, deep + 1)
                else:
                    skipped.append((rel, "nenhum .def na pasta"))
            except OSError as e:
                skipped.append((rel, f"não consegui ler: {e.strerror or e}"))
            print(f"\r  {len(chars)} personagens encontrados...", end="", flush=True)

    walk(root, 0)
    print()
    # nomes simples (o GitHub troca espaços e acentos), que não mudam entre uma vez e outra
    stems = [re.sub(r"[^A-Za-z0-9_-]+", "_", c["folder"].name).strip("_")[:60] for c in chars]
    low = [s.lower() for s in stems]
    for c, s in zip(chars, stems):
        if not s or low.count(s.lower()) > 1:
            s = (s or "personagem") + "-" + hashlib.sha256(c["rel"].encode("utf-8", "replace")).hexdigest()[:6]
        c["zip"] = s + ".zip"
    return chars, skipped


def build_zip(c: dict, dst: Path) -> None:
    # (datas antes de 1980 não cabem num zip: strict_timestamps acerta)
    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED, compresslevel=5, strict_timestamps=False) as z:
        for f in c["files"]:
            z.write(f, f"{c['folder'].name}/{f.relative_to(c['folder']).as_posix()}")


# ---------- GitHub ----------

def trust() -> ssl.SSLContext:
    """As autoridades do Windows e as nossas: ele só baixa as que já usou, e
    o endereço de envio do GitHub pode ter uma que ainda falta."""
    c = ssl.create_default_context()
    if CERTS.is_file():
        c.load_verify_locations(cafile=str(CERTS))
    return c


def bad_cert(e: OSError) -> bool:
    return any(isinstance(x, ssl.SSLCertVerificationError) for x in (e, getattr(e, "reason", None)))


NO_CERT = ("O Windows não reconheceu o certificado do GitHub. Confira se a data e a hora do computador"
           " estão certas, se o certificados.pem está na pasta deste programa e se o antivírus não"
           " está verificando conexões HTTPS.")


def explain(e: urllib.error.HTTPError) -> str:
    try:
        d = json.loads(e.read().decode("utf-8", "replace"))
        more = [x.get("message") or x.get("code") or "" for x in d.get("errors", []) if isinstance(x, dict)]
        return "; ".join(x for x in [d.get("message", "")] + more if x)
    except Exception:
        return str(e.reason)


class Body:
    """O arquivo, lido aos poucos, com o andamento na tela e o SHA-256."""

    def __init__(self, f, size: int, label: str):
        self.f, self.size, self.label = f, size, label
        self.done, self.start, self.last, self.sha = 0, time.time(), 0.0, hashlib.sha256()

    def read(self, n: int = -1) -> bytes:
        b = self.f.read(MIB if n is None or n < 0 else max(n, 256 * 1024))
        self.sha.update(b)
        self.done += len(b)
        now = time.time()
        if b and (now - self.last > 0.3 or self.done == self.size):
            self.last = now
            k = self.done / max(self.size, 1)
            speed = self.done / max(now - self.start, 0.01)
            print(f"\r  {self.label} [{'#' * int(k * 24):-<24}] {k * 100:3.0f}%  {human(speed)}/s   ", end="", flush=True)
        return b


class Gh:
    def __init__(self, token: str):
        self.token, self.trust = token, trust()

    def ask(self, method: str, url: str, body=None, kind="application/json", size=None, wait=60):
        r = urllib.request.Request(url, data=body, method=method)
        r.add_header("Authorization", f"Bearer {self.token}")
        r.add_header("Accept", "application/vnd.github+json")
        r.add_header("User-Agent", "wugen-jump-force")
        if body is not None:
            r.add_header("Content-Type", kind)
        if size is not None:
            r.add_header("Content-Length", str(size))
        with urllib.request.urlopen(r, timeout=wait, context=self.trust) as a:
            data = a.read()
        return json.loads(data) if data else {}

    def api(self, method: str, path: str, payload=None):
        """Com novas tentativas quando a internet ou o GitHub falham."""
        body = None if payload is None else json.dumps(payload).encode()
        for n in range(8):
            try:
                return self.ask(method, f"{API}/repos/{REPO}{path}", body)
            except urllib.error.HTTPError as e:
                if e.code not in (429, 500, 502, 503, 504):
                    raise
            except OSError as e:
                if bad_cert(e):
                    raise Stop(NO_CERT)
                print(f"\n  sem resposta do GitHub ({e}); tentando de novo...")
            time.sleep(min(60, 5 * (n + 1)))
        raise Stop("O GitHub não respondeu. Confira a internet e abra de novo: o que já foi enviado é pulado.")

    def assets(self, rel: dict) -> dict:
        out, page = {}, 1
        while True:
            l = self.api("GET", f"/releases/{rel['id']}/assets?per_page=100&page={page}")
            out.update({a["name"]: a for a in l})
            if len(l) < 100:
                return out
            page += 1

    def release(self, tag: str, make: bool):
        try:
            return self.api("GET", f"/releases/tags/{tag}")
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
        if not make:
            return None
        return self.api("POST", "/releases", {"tag_name": tag, "name": tag, "draft": False})


class Store:
    """Os releases jump-force e o que há em cada um."""

    def __init__(self, gh: Gh):
        self.gh, self.rels = gh, []
        info = gh.api("GET", "")
        if not info.get("permissions", {}).get("push"):
            raise Stop("Este token não pode escrever no repositório.")
        if info["full_name"].lower() != REPO.lower():
            raise Stop("O repositório mudou de nome.")
        # um repositório vazio não aceita releases
        try:
            gh.api("GET", "/contents/")
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
            import base64
            text = "# Wugen Jump Force\n\nPersonagens extras do Wugen, nos releases. Créditos dos autores no `.def` de cada um.\n"
            gh.api("PUT", "/contents/README.md", {"message": "README", "content": base64.b64encode(text.encode()).decode()})
        while True:
            r = gh.release(self.tag(len(self.rels)), make=not self.rels)
            if not r:
                break
            self.rels.append((r, gh.assets(r)))

        # o envio usa outro endereço: melhor saber já se ele responde
        at = urllib.parse.urlsplit(self.rels[0][0]["upload_url"])
        try:
            urllib.request.urlopen(f"{at.scheme}://{at.netloc}/", timeout=30, context=gh.trust).close()
        except urllib.error.HTTPError:
            pass
        except OSError as e:
            raise Stop(NO_CERT if bad_cert(e) else f"O endereço de envio do GitHub não respondeu ({e}).")

    @staticmethod
    def tag(k: int) -> str:
        return TAG if k == 0 else f"{TAG}-{k + 1}"

    def find(self, name: str):
        return next(((r, a[name]) for r, a in self.rels if name in a), None)

    def room(self):
        for r, a in self.rels:
            if len(a) < PER_RELEASE:
                return r, a
        r = self.gh.release(self.tag(len(self.rels)), make=True)
        self.rels.append((r, {}))
        return self.rels[-1]

    def put(self, path: Path, name: str, label: str) -> None:
        """Envia e confere; o que havia com esse nome dá lugar ao novo."""
        old = self.find(name)
        rel, assets = next(x for x in self.rels if x[0] is old[0]) if old else self.room()
        size = path.stat().st_size
        url = rel["upload_url"].split("{")[0] + "?name=" + urllib.parse.quote(name)
        for n in range(8):
            if name in assets:
                try:
                    self.gh.api("DELETE", f"/releases/assets/{assets[name]['id']}")
                except urllib.error.HTTPError as e:
                    if e.code != 404:
                        raise
                del assets[name]
            wait = min(120, 10 * (n + 1))
            try:
                with path.open("rb") as f:
                    b = Body(f, size, label)
                    a = self.gh.ask("POST", url, b, "application/octet-stream", size, wait=600)
                print()
                own = "sha256:" + b.sha.hexdigest()
                if a.get("state") == "uploaded" and a.get("size") == size and a.get("digest") in (None, own):
                    assets[name] = a
                    return
                why = "chegou diferente do original"
                assets[name] = a
            except urllib.error.HTTPError as e:
                why = explain(e)
                if e.code == 401:
                    raise Stop("O token deixou de valer. Crie outro e abra de novo.")
                if e.code == 429 or "rate limit" in why.lower() or "abuse" in why.lower():
                    wait = 120
                elif e.code < 500 and "already_exists" not in why:
                    raise Stop(f"O GitHub recusou {name}: {why}")
            except OSError as e:
                if bad_cert(e):
                    raise Stop(NO_CERT)
                why = str(e)
            print(f"\n  não foi ({why}); nova tentativa em {wait} s...")
            time.sleep(wait)
            # uma tentativa cortada pode ter deixado um pedaço com o mesmo nome
            assets.clear()
            assets.update(self.gh.assets(rel))
        raise Stop(f"Não consegui enviar {name}. Abra de novo mais tarde: o que já foi enviado é pulado.")


# ---------- conversa ----------

def yes(q: str) -> bool:
    return input(f"{q} (s/n): ").strip().lower() in ("s", "sim", "y", "yes")


def long_path(p: Path) -> Path:
    """No Windows, sem o limite de 260 letras no caminho."""
    p = p.resolve()
    s = str(p)
    if os.name != "nt" or s.startswith("\\\\"):
        return p
    return Path("\\\\?\\" + s)


def ask_folder() -> Path:
    print("Arraste a pasta do MUGEN (ou a pasta chars) para esta janela e aperte ENTER.")
    while True:
        s = input("Pasta: ").strip().strip('"').strip("'")
        p = Path(s) if s else None
        if p and p.is_dir():
            sub = next((x for x in p.iterdir() if x.is_dir() and x.name.lower() == "chars"), None)
            return long_path(sub or p)
        print("  Essa pasta não existe. Tente de novo.")


def ask_token() -> Gh:
    print("\nCole o seu token do GitHub e aperte ENTER. Ele não aparece na tela e não é gravado.")
    print("(Para colar nesta janela: botão direito do mouse.)")
    while True:
        t = re.sub(r"[^A-Za-z0-9_]", "", getpass.getpass("Token: "))
        if not t:
            print("  Nada foi colado. Tente de novo.")
            continue
        gh = Gh(t)
        try:
            if gh.api("GET", "").get("permissions", {}).get("push"):
                return gh
            print("  Este token não pode escrever em " + REPO + ".")
        except urllib.error.HTTPError as e:
            print("  O GitHub recusou o token: " + explain(e))


def awake(on: bool) -> None:
    """O computador não dorme durante o envio (só Windows)."""
    if os.name == "nt":
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001 if on else 0x80000000)


def save(path: Path, data) -> None:
    tmp = path.with_suffix(".novo")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def run() -> int:
    print("=" * 62)
    print("  WUGEN - enviar personagens para o Jump Force")
    print("  " + REPO)
    print("=" * 62 + "\n")
    root = ask_folder()
    print("\nProcurando personagens (nada é alterado na sua pasta)...")
    chars, skipped = scan(root)
    total = sum(c["bytes"] for c in chars)
    report = dict(
        chars=[{**{k: c[k] for k in ("rel", "zip", "name", "display", "author", "mugen", "localcoord", "bytes", "left_out")},
                "def": c["def_"]} for c in chars],
        skipped=[dict(rel=r, why=w) for r, w in skipped])
    save(REPORT, report)
    star = sum("stardust" in c["author"].lower() for c in chars)
    print(f"\n  Personagens: {len(chars)}, {human(total)} antes de compactar")
    print(f"  Com autor Stardust Style: {star}")
    print(f"  Pastas que não servem: {len(skipped)}")
    for r, w in skipped[:15]:
        print(f"    - {r}: {w}")
    if len(skipped) > 15:
        print(f"    ... e mais {len(skipped) - 15}")
    print("  Lista completa: relatorio.json, na pasta deste programa")
    if not chars:
        print("\nNenhum personagem encontrado. Confira se escolheu a pasta certa.")
        return 1
    print("\nO repositório é público: qualquer pessoa pode baixar o que for enviado.")
    print("Envie só o que os autores deixam redistribuir.")
    if not yes(f"Enviar estes {len(chars)} personagens?"):
        print("Nada foi enviado.")
        return 0
    store = Store(ask_token())
    sent = {}
    if SENT.is_file():
        try:
            sent = json.loads(SENT.read_text(encoding="utf-8"))
        except ValueError:
            pass
    shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir()
    awake(True)
    begin, done, moved, failed, there = time.time(), 0, 0, [], 0
    try:
        for i, c in enumerate(chars, 1):
            name, done = c["zip"], done + c["bytes"]
            was, own = store.find(name), sent.get(name, {})
            if was and own.get("sign") == c["sign"] and own.get("id") == was[1]["id"]:
                there += 1
                continue
            left = ""
            if moved:
                left = f", falta cerca de {duration((time.time() - begin) / moved * (total - done + c['bytes']))}"
            print(f"\n[{i}/{len(chars)}] {c['folder'].name} ({human(c['bytes'])}{left})")
            if shutil.disk_usage(WORK).free < c["bytes"] + 200 * MIB:
                raise Stop("Falta espaço no disco deste programa. Libere espaço ou mude a pasta dele de disco.")
            z = WORK / name
            try:
                print("  compactando...", end="", flush=True)
                build_zip(c, z)
                print(f" {human(z.stat().st_size)}")
            except (OSError, ValueError) as e:
                print(f"\n  não consegui compactar: {e}")
                failed.append((c["rel"], f"compactar: {e}"))
                z.unlink(missing_ok=True)
                continue
            if z.stat().st_size > ZIP_MAX:
                print("  passa de 2 GB: o GitHub não aceita. Pulado.")
                failed.append((c["rel"], "passa de 2 GB"))
                z.unlink()
                continue
            same = False
            if was and was[1].get("digest"):
                with z.open("rb") as f:
                    same = was[1]["digest"] == "sha256:" + hashlib.file_digest(f, "sha256").hexdigest()
            if same:
                print("  já estava lá, igual")
                there += 1
            else:
                store.put(z, name, "enviando")
            z.unlink()
            moved += c["bytes"]
            sent[name] = dict(sign=c["sign"], id=store.find(name)[1]["id"])
            save(SENT, sent)
        # por último, a lista do que há, para conferir os personagens
        report["failed"] = [dict(rel=r, why=w) for r, w in failed]
        save(REPORT, report)
        store.put(REPORT, REPORT.name, "relatório")
    finally:
        awake(False)
        shutil.rmtree(WORK, ignore_errors=True)
    print("\n" + "=" * 62)
    print(f"  PRONTO: {len(chars) - len(failed)} de {len(chars)} personagens no GitHub"
          f" ({there} já estavam), em {duration(time.time() - begin)}.")
    for r, w in failed:
        print(f"  Não foi: {r} ({w})")
    print(f"  https://github.com/{REPO}/releases")
    return 0


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    try:
        return run()
    except Stop as e:
        print(f"\n{e}")
    except urllib.error.HTTPError as e:
        print(f"\nO GitHub recusou ({e.code}): {explain(e)}")
    except (KeyboardInterrupt, EOFError):
        print("\nInterrompido. Abra de novo para continuar: o que já foi enviado é pulado.")
    except OSError as e:
        print(f"\nErro ao ler ou gravar um arquivo: {e}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
