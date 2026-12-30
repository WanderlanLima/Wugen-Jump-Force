"""Conserta os zips que o jogo não abre, sem mexer nos originais.

  python consertar.py ENTRADA.zip SAIDA.zip common1.cns

- arquivo de estados comuns que o envio descartou (o autor o chamou de .dll):
  volta o original (um .dll, de conserto/originais) ou entra outro no lugar
  (o padrão do MUGEN ou o de outro personagem);
- .def de sobra, que pede arquivos que não estão na pasta: sai;
- .def com acentos em ANSI: passa para UTF-8.
Diz o que fez, uma linha por conserto; código 3 quando não havia o que fazer.
"""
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


def main(src, dst, common):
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
        if "sprite" in lost and whole:
            drop.add(n)
            did.append(f"tirou {n}: pede arquivos que não existem")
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
