"""Conserta os zips que o jogo não abre, sem mexer nos originais.

  python consertar.py ENTRADA.zip SAIDA.zip common1.cns

- arquivo de estados comuns que o envio descartou (o autor o chamou de .dll):
  volta o original (um .dll, de conserto/originais) ou entra outro no lugar
  (o padrão do MUGEN ou o de outro personagem);
- .def de sobra, que pede arquivos que não estão na pasta: sai;
- .def com acentos em ANSI: passa para UTF-8;
- o que conserto/remendos.json diz do personagem.
Diz o que fez, uma linha por conserto; código 3 quando não havia o que fazer.
"""
import json
import pathlib
import re
import sys
import zipfile

FILES = re.compile(r"(?is)\[files\](.*?)(?:\n\s*\[|\Z)")
KEY = re.compile(r"(?i)\s*(cmd|cns|st\w*|sprite|anim|sound)\s*=\s*([^;\r\n]*)")


def asks(text):
    """{key: path} of a fighter's def; {} for any other."""
    m = FILES.search(text)
    out = {}
    for line in m[1].splitlines() if m else []:
        k = KEY.match(line)
        if k and k[2].strip():
            out[k[1].lower()] = k[2].strip().replace("\\", "/")
    return out if "sprite" in out and "cmd" in out else {}


def text_of(raw):
    try:
        return raw.decode("utf-8"), False
    except UnicodeDecodeError:
        return raw.decode("cp1252", "replace"), True


def header(no):
    return re.compile(r"(?im)^[ \t]*\[[ \t]*statedef[ \t]+" + str(no) + r"[ \t]*(?:,[^\]\n]*)?\][^\n]*\n(?:(?![ \t]*\[).*\n)*")


def patched(texts, first, fix, did):
    """`texts` ({name: states}) with the fixes; what is new goes to the end of `first`."""
    for find, put in fix.get("troca", []):
        for n, t in texts.items():
            if find in t:
                texts[n] = t.replace(find, put)
                did.append(f"trocou «{find}» por «{put}»")
    new = {}
    for no, (after, to, *anim) in fix.get("sair", {}).items():
        new[no] = (f"[State {no}, Wugen: a CPU sai]\ntype = ChangeState\ntriggerall = !ishelper\n"
                   f"trigger1 = ailevel > 0 && time >= {after}\nvalue = {to}\nctrl = 1\n" + "".join(f"anim = {a}\n" for a in anim) + "\n")
    for no in fix.get("virar", []):
        new[no] = (f"[State {no}, Wugen: vira]\ntype = Turn\ntriggerall = !ishelper\n"
                   f"trigger1 = time = 1 && p2bodydist x < 0\n\n")
    for no, block in new.items():
        for n, t in texts.items():
            if header(no).search(t):
                texts[n] = header(no).sub(lambda m: m[0] + "\n" + block, t)
                did.append(f"deu saída ao estado {no}")
    there = "\n".join(texts.values())
    for no in fix.get("vazio", []):
        if not header(no).search(there + "\n"):
            texts[first] += (f"\n\n[Statedef {no}]\ntype = U\nmovetype = I\nphysics = U\n\n[State {no}, Wugen: o autor não fez]\n"
                             "type = ChangeState\ntrigger1 = !ishelper\nvalue = ifelse(pos y < 0, 50, 0)\nctrl = 1\n\n"
                             f"[State {no}, Wugen: ajudante]\ntype = DestroySelf\ntrigger1 = ishelper\n")
            did.append(f"estado {no} vazio volta ao parado")


def main(src, dst, common):
    here = pathlib.Path(__file__).parent / "conserto/remendos.json"
    fix = json.loads(here.read_text(encoding="utf-8")).get(pathlib.Path(src).stem, {})
    z = zipfile.ZipFile(src)
    names = [n for n in z.namelist() if not n.endswith("/")]
    there = {n.lower() for n in names}
    new, drop, add, did = {}, set(), {}, []
    defs = {}
    for n in names:
        if n.lower().endswith(".def"):
            text, ansi = text_of(z.read(n))
            want = asks(text)
            if want:
                base = n.rsplit("/", 1)[0] + "/" if "/" in n else ""
                lost = {k: base + v for k, v in want.items() if (base + v).lower() not in there}
                defs[n] = (lost, text, ansi)
    whole = [n for n, d in defs.items() if "sprite" not in d[0]]
    for n, (lost, text, ansi) in defs.items():
        if "sprite" in lost and whole or n.rsplit("/", 1)[-1] != fix.get("def", n.rsplit("/", 1)[-1]):
            drop.add(n)
            did.append(f"tirou {n}: .def de sobra")
            continue
        if ansi:
            new[n] = text.encode("utf-8")
            did.append(f"passou {n} para UTF-8")
        if common.lower().endswith(".dll"):  # the author's own file, wherever it was asked for
            for path in {v for v in lost.values() if v.lower().endswith(".dll")}:
                add[path] = open(common, "rb").read()
                did.append(f"devolveu o original {path}")
        elif "stcommon" in lost and "cns" not in lost:
            add[lost["stcommon"]] = open(common, "rb").read()
            did.append(f"stcommon: pôs {common.replace(chr(92), '/').split('/')[-1]} como {lost['stcommon']}")
    if fix.keys() - {"aceito", "def"}:
        texts, first = {}, None
        for n, (lost, text, _) in defs.items():
            if n in drop:
                continue
            base = n.rsplit("/", 1)[0] + "/" if "/" in n else ""
            for k, v in asks(text).items():
                f = next((x for x in names if x.lower() == (base + v).lower()), None)
                if f and k.startswith("st") and k != "stcommon":
                    first = first or f
                if f and (k == "cmd" or k.startswith("st") or k == "cns") and f not in texts:
                    texts[f] = z.read(f).decode("latin-1").replace("\r\n", "\n") + "\n"
        before = dict(texts)
        patched(texts, first, fix, did)
        new |= {n: t.encode("latin-1", "replace") for n, t in texts.items() if t != before[n]}
    if not did:
        return 3
    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as o:
        for i in z.infolist():
            if i.filename in drop:
                continue
            o.writestr(i, new.get(i.filename) or z.read(i.filename), zipfile.ZIP_DEFLATED)
        for n, b in add.items():
            o.writestr(zipfile.ZipInfo(n), b, zipfile.ZIP_DEFLATED)
    print("; ".join(did))
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:4]))
