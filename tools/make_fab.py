"""Arare の面付けファイルと回路図から、JLCPCB の PCBA 発注用のガーバー・BOM・CPL を生成する。

KiCad 付属の Python で実行する:
    & "C:\\Program Files\\KiCad\\10.0\\bin\\python.exe" tools/make_fab.py --board <primary|secondary>
"""

import argparse
import csv
import math
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

KICAD_CLI = Path(r"C:\Program Files\KiCad\10.0\bin\kicad-cli.exe")
REPO = Path(__file__).resolve().parent.parent

GERBER_LAYERS = [
    "F.Cu",
    "B.Cu",
    "F.Paste",
    "B.Paste",
    "F.Silkscreen",
    "B.Silkscreen",
    "F.Mask",
    "B.Mask",
    "Edge.Cuts",
]

# ホットスワップソケットは手はんだ、テストパッドは部品なし、マウスバイトは面付けの穴
NOT_ASSEMBLED = re.compile(r"^(SW\d+|TP1|MB\d+)$")

# JLCPCBのBottom面プレビューに合わせたフットプリント別の補正表:
#   パッケージ名 -> (rot_offset_deg, local_dx_mm, local_dy_mm)
# KiCadのpos出力はBottom面でもTop面視点の回転角を出すため、JLCPCB側の回転角は
# (-rot + rot_offset_deg) % 360 で変換する。local_dx/dyはB面ローカル座標(ピン側が+dy)
CPL_CORRECTIONS = {
    "USB_C_Receptacle_HRO_TYPE-C-31-M-12": (180.0, 0.0, 1.00),
    "JUSHUO_AFC01-S08FCA-00_1x08-1MP_P0.5mm_Horizontal": (0.0, 0.0, 1.75),
    "SOT-23-3": (0.0, 0.0, 0.0),
    "QFN-56-1EP_7x7mm_P0.4mm_EP3.2x3.2mm": (180.0, 0.0, 0.0),
    "SOT-23-6": (90.0, 0.0, 0.0),
    "Winbond_USON-8-2EP_3x4mm_P0.8mm_EP0.2x0.8mm": (90.0, 0.0, 0.0),
    "D_SOD-523": (0.0, 0.0, 0.0),
    "D_SOD-323": (180.0, 0.0, 0.0),
    "Crystal_SMD_3225-4Pin_3.2x2.5mm": (180.0, 0.0, 0.0),
    "SW_SPST_SKQG_WithStem": (180.0, 0.0, 0.0),
    "TSSOP-24_4.4x7.8mm_P0.65mm": (90.0, 0.0, 0.0),
}


def run_cli(*args: str) -> None:
    # kicad-cli の標準出力はコンソールの文字コードで化けるので、失敗したときだけ生のバイト列を読める形で出す
    result = subprocess.run([str(KICAD_CLI), *args], capture_output=True)
    if result.returncode != 0:
        out = (result.stdout + result.stderr).decode("utf-8", errors="replace")
        raise RuntimeError(f"kicad-cli が失敗した ({result.returncode}): {' '.join(args)}\n{out}")


def ref_key(ref: str):
    m = re.match(r"^([A-Za-z#]+)(\d+)$", ref)
    return (m.group(1), int(m.group(2))) if m else (ref, 0)


def make_gerber_zip(pcb: Path, out: Path) -> list:
    with tempfile.TemporaryDirectory() as tmp:
        tmpdir = Path(tmp)
        run_cli(
            "pcb", "export", "gerbers",
            "--output", str(tmpdir),
            "--layers", ",".join(GERBER_LAYERS),
            "--subtract-soldermask",
            "--no-x2",
            "--no-netlist",
            str(pcb),
        )
        run_cli(
            "pcb", "export", "drill",
            "--output", str(tmpdir),
            "--format", "excellon",
            "--excellon-units", "mm",
            "--excellon-separate-th",
            "--excellon-oval-format", "alternate",
            str(pcb),
        )
        # kicad-cli は .gbrjob も出すが、JLCPCB の指針の 9 層とドリルだけを入れる
        files = sorted(p for p in tmpdir.iterdir() if p.suffix.lower() != ".gbrjob")
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for p in files:
                z.write(p, arcname=p.name)
        return [p.name for p in files]


def make_bom(sch: Path, out: Path) -> set:
    with tempfile.TemporaryDirectory() as tmp:
        raw = Path(tmp) / "bom_raw.csv"
        # まとめるのはここでやるので、kicad-cli には部品ごとの行を出させる。番号の範囲表記 (C1-C3) は JLCPCB が読めないので使わない
        run_cli(
            "sch", "export", "bom",
            "--output", str(raw),
            "--fields", "Reference,Value,Footprint,LCSC",
            "--labels", "Reference,Value,Footprint,LCSC",
            "--group-by", "",
            "--ref-range-delimiter", "",
            str(sch),
        )
        with open(raw, encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))

    rows = [r for r in rows if not NOT_ASSEMBLED.match(r["Reference"])]
    missing = sorted((r["Reference"] for r in rows if not r["LCSC"].strip()), key=ref_key)
    if missing:
        raise RuntimeError(f"LCSC 番号が空の部品がある: {', '.join(missing)}")

    groups = {}
    for r in rows:
        footprint = r["Footprint"].split(":", 1)[-1]
        key = (r["Value"], footprint, r["LCSC"])
        groups.setdefault(key, []).append(r["Reference"])

    lines = []
    for (value, footprint, lcsc), refs in groups.items():
        refs.sort(key=ref_key)
        lines.append((refs, value, footprint, lcsc))
    lines.sort(key=lambda x: ref_key(x[0][0]))

    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["Comment", "Designator", "Footprint", "LCSC"])
        for refs, value, footprint, lcsc in lines:
            w.writerow([value, ",".join(refs), footprint, lcsc])
    return {r["Reference"] for r in rows}


def make_cpl(pcb: Path, out: Path) -> set:
    with tempfile.TemporaryDirectory() as tmp:
        raw = Path(tmp) / "pos_raw.csv"
        run_cli(
            "pcb", "export", "pos",
            "--output", str(raw),
            "--format", "csv",
            "--units", "mm",
            "--side", "both",
            str(pcb),
        )
        with open(raw, encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))

    rows = [r for r in rows if not NOT_ASSEMBLED.match(r["Ref"])]
    top = sorted((r["Ref"] for r in rows if r["Side"] != "bottom"), key=ref_key)
    if top:
        raise RuntimeError(f"Bottom 以外にある実装部品がある (片面実装にならない): {', '.join(top)}")
    rows.sort(key=lambda r: ref_key(r["Ref"]))

    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
        for r in rows:
            pkg = r["Package"].split(":", 1)[-1]
            rot_off, lx, ly = CPL_CORRECTIONS.get(pkg, (0.0, 0.0, 0.0))
            rot = float(r["Rot"])
            rad = math.radians(rot)
            x = float(r["PosX"]) + lx * math.cos(rad) + ly * math.sin(rad)
            y = float(r["PosY"]) + lx * math.sin(rad) - ly * math.cos(rad)
            jlc_rot = (-rot + rot_off) % 360.0
            w.writerow([r["Ref"], f"{x:.6f}", f"{y:.6f}", "Bottom", f"{jlc_rot:.6f}"])
    return {r["Ref"] for r in rows}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--board", required=True, choices=["primary", "secondary"])
    args = parser.parse_args()

    name = f"Arare_{args.board}"
    pcb = REPO / f"{name}_panel" / f"{name}_panel.kicad_pcb"
    sch = REPO / name / f"{name}.kicad_sch"
    out_dir = REPO / f"{name}_panel" / "fab"
    out_dir.mkdir(parents=True, exist_ok=True)

    try:
        bom_refs = make_bom(sch, out_dir / "bom.csv")
        cpl_refs = make_cpl(pcb, out_dir / "cpl.csv")
        if bom_refs != cpl_refs:
            only_bom = sorted(bom_refs - cpl_refs, key=ref_key)
            only_cpl = sorted(cpl_refs - bom_refs, key=ref_key)
            raise RuntimeError(f"BOM と CPL の部品番号が一致しない。BOM だけ: {only_bom}、CPL だけ: {only_cpl}")
        gerbers = make_gerber_zip(pcb, out_dir / "gerber.zip")
    except RuntimeError as e:
        print(e, file=sys.stderr)
        return 1

    print(f"実装する部品: {len(bom_refs)} 点")
    print(f"gerber.zip: {', '.join(gerbers)}")
    print(f"出力: {out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
