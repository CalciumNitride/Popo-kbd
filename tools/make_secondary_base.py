"""Arare_primary の回路図・基板・プロジェクトを複製し、基板を左右反転して Arare_secondary の土台を生成する。

KiCad 付属の Python で実行する:
    & "C:\\Program Files\\KiCad\\10.0\\bin\\python.exe" tools/make_secondary_base.py <入力ディレクトリ> <出力ディレクトリ>

出力側の既存ファイルを上書きするので、secondary を編集した後に実行し直すと編集が消える。
"""

import argparse
import sys
from pathlib import Path

import pcbnew

SRC_NAME = "Arare_primary"
DST_NAME = "Arare_secondary"
SUFFIXES = (".kicad_sch", ".kicad_pcb", ".kicad_pro")

# x = 64.125 を軸にすると、primary の外形の x 範囲 (16.625〜111.625) とスイッチの列の x の組が保たれる
MIRROR_SUM_X = 128.25

# USB-C は差し込み軸に対して対称なので、鏡像の代わりに 180° 回して差し込み口を内側へ向ける
ROTATE_180_REFS = {"J2"}

MIRROR_LAYERS = (pcbnew.Edge_Cuts, pcbnew.User_1)

mm = pcbnew.FromMM
to_mm = pcbnew.ToMM


def mirror_x(x: int) -> int:
    return mm(MIRROR_SUM_X) - x


def copy_with_rename(src_dir: Path, dst_dir: Path) -> list[Path]:
    copied = []
    for suffix in SUFFIXES:
        src = src_dir / f"{SRC_NAME}{suffix}"
        dst = dst_dir / f"{DST_NAME}{suffix}"
        # 改行コードを変えないよう newline="" で読み書きする
        with open(src, encoding="utf-8", newline="") as f:
            text = f.read()
        with open(dst, "w", encoding="utf-8", newline="") as f:
            f.write(text.replace(SRC_NAME, DST_NAME))
        copied.append(dst)
    return copied


def mirror_footprints(board: pcbnew.BOARD) -> int:
    # Flip は F/B を入れ替えてソケットが表に出るので使わず、位置だけを動かす
    count = 0
    for fp in board.GetFootprints():
        pos = fp.GetPosition()
        fp.SetPosition(pcbnew.VECTOR2I(mirror_x(pos.x), pos.y))
        if fp.GetReference() in ROTATE_180_REFS:
            fp.SetOrientationDegrees(fp.GetOrientationDegrees() + 180)
        count += 1
    return count


def mirror_drawings(board: pcbnew.BOARD) -> int:
    count = 0
    for d in board.GetDrawings():
        if (
            not isinstance(d, pcbnew.PCB_SHAPE)
            or d.GetShape() != pcbnew.SHAPE_T_SEGMENT
            or d.GetLayer() not in MIRROR_LAYERS
        ):
            raise RuntimeError(f"反転の扱いが決まっていない図形がある: {d.GetClass()} ({d.GetLayerName()})")
        # GetStart/GetEnd は内部の座標への参照を返すため、書き換える前に複製しておく
        s = pcbnew.VECTOR2I(mirror_x(d.GetStart().x), d.GetStart().y)
        e = pcbnew.VECTOR2I(mirror_x(d.GetEnd().x), d.GetEnd().y)
        d.SetStart(s)
        d.SetEnd(e)
        count += 1
    return count


def mirror_zones(board: pcbnew.BOARD) -> int:
    count = 0
    for zone in board.Zones():
        outline = zone.Outline()
        for i in range(outline.TotalVertices()):
            v = outline.CVertex(i)
            outline.SetVertex(i, pcbnew.VECTOR2I(mirror_x(v.x), v.y))
        # 配線を消すので元の塗りつぶしは使えない。塗り直しは配線後に KiCad で行う
        zone.UnFill()
        zone.HatchBorder()
        count += 1
    return count


def remove_tracks(board: pcbnew.BOARD) -> int:
    tracks = list(board.GetTracks())
    for t in tracks:
        board.Delete(t)
    return len(tracks)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("input", type=Path, help="primary のディレクトリ")
    parser.add_argument("output", type=Path, help="secondary のディレクトリ")
    args = parser.parse_args()

    src_dir = args.input.resolve()
    dst_dir = args.output.resolve()
    if src_dir == dst_dir:
        print("入力と出力が同じディレクトリになっている", file=sys.stderr)
        return 1

    dst_dir.mkdir(parents=True, exist_ok=True)
    copied = copy_with_rename(src_dir, dst_dir)

    pcb = dst_dir / f"{DST_NAME}.kicad_pcb"
    board = pcbnew.LoadBoard(str(pcb))
    n_fp = mirror_footprints(board)
    n_draw = mirror_drawings(board)
    n_zone = mirror_zones(board)
    n_track = remove_tracks(board)

    # .kicad_pro はテキストで複製したものを使うので、SaveBoard には書かせない
    if not pcbnew.SaveBoard(str(pcb), board, True):
        print(f"保存に失敗した: {pcb}", file=sys.stderr)
        return 1

    for path in copied:
        print(f"出力: {path}")
    print(f"フットプリント: {n_fp}, 線: {n_draw}, ゾーン: {n_zone}, 削除した配線とビア: {n_track}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
