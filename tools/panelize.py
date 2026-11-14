"""Arare の親指基板を裏返し、本体基板とマウスバイトでつないだ面付け用の基板ファイルを生成する。

KiCad 付属の Python で実行する:
    & "C:\\Program Files\\KiCad\\10.0\\bin\\python.exe" tools/panelize.py --board <primary|secondary> <入力.kicad_pcb> <出力.kicad_pcb>
"""

import argparse
import math
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

import pcbnew


@dataclass(frozen=True)
class BoardConfig:
    # 親指基板の範囲 (mm)。x は下限と上限のどちらか一方だけを使う基板もある
    thumb_min_x: float
    thumb_max_x: float
    thumb_min_y: float
    flip_center_y: float
    main_edge_y: float
    thumb_edge_y: float
    # (左端, 右端) のタブの並び
    tabs: tuple


BOARDS = {
    # 本体基板の左列は y = 110.4375 まで伸びるが x <= 35.625 なので親指基板の範囲に入らない。
    # タブは親指基板の下辺 (x 73.625〜111.625) の中で、本体側は右下のソケット、親指側は SW16/SW17 のソケットを避けた位置
    "primary": BoardConfig(
        thumb_min_x=54.0,
        thumb_max_x=math.inf,
        thumb_min_y=83.0,
        flip_center_y=100.75,
        main_edge_y=81.9375,
        thumb_edge_y=83.9375,
        tabs=((76.0, 81.0), (91.0, 96.0)),
    ),
    # primary を左右反転 (x' = 128.25 - x) した値。本体基板の右列は x >= 92.625 なので親指基板の範囲に入らない
    "secondary": BoardConfig(
        thumb_min_x=-math.inf,
        thumb_max_x=74.25,
        thumb_min_y=83.0,
        flip_center_y=100.75,
        main_edge_y=81.9375,
        thumb_edge_y=83.9375,
        tabs=((32.25, 37.25), (47.25, 52.25)),
    ),
}

HOLE_DIAMETER = 0.6
HOLE_PITCH = 0.975
HOLE_OFFSETS = [-2, -1, 0, 1, 2]
# 穴の 1/3 を基板側に食い込ませる
HOLE_INSET = 0.1

mm = pcbnew.FromMM
to_mm = pcbnew.ToMM


def in_thumb(cfg: BoardConfig, item) -> bool:
    # J2 (USB-C) は本体が基板端から外へはみ出しているので、フットプリントは外形ではなく位置で判定する
    if isinstance(item, pcbnew.FOOTPRINT):
        pos = item.GetPosition()
        return (
            cfg.thumb_min_x <= to_mm(pos.x) <= cfg.thumb_max_x
            and to_mm(pos.y) >= cfg.thumb_min_y
        )
    bbox = item.GetBoundingBox()
    return (
        to_mm(bbox.GetLeft()) >= cfg.thumb_min_x
        and to_mm(bbox.GetRight()) <= cfg.thumb_max_x
        and to_mm(bbox.GetTop()) >= cfg.thumb_min_y
    )


def straddles_thumb(cfg: BoardConfig, item) -> bool:
    bbox = item.GetBoundingBox()
    return (
        to_mm(bbox.GetRight()) >= cfg.thumb_min_x
        and to_mm(bbox.GetLeft()) <= cfg.thumb_max_x
        and to_mm(bbox.GetBottom()) >= cfg.thumb_min_y
    )


def flip_thumb(cfg: BoardConfig, board: pcbnew.BOARD) -> int:
    items = (
        list(board.GetFootprints())
        + list(board.GetTracks())
        + list(board.Zones())
        + list(board.GetDrawings())
    )
    centre = pcbnew.VECTOR2I(0, mm(cfg.flip_center_y))
    flipped = 0
    for item in items:
        if in_thumb(cfg, item):
            item.Flip(centre, pcbnew.FLIP_DIRECTION_TOP_BOTTOM)
            flipped += 1
        elif straddles_thumb(cfg, item):
            # 範囲の境界をまたぐものは本体側として残す。想定外の物があれば気付けるように出す
            bbox = item.GetBoundingBox()
            print(
                f"範囲の境界をまたぐため移さない: {item.GetClass()} "
                f"({to_mm(bbox.GetLeft()):.3f}, {to_mm(bbox.GetTop()):.3f})-"
                f"({to_mm(bbox.GetRight()):.3f}, {to_mm(bbox.GetBottom()):.3f})",
                file=sys.stderr,
            )
    return flipped


def find_edge_line(board: pcbnew.BOARD, y: float, x1: float, x2: float) -> pcbnew.PCB_SHAPE:
    for d in board.GetDrawings():
        if d.GetLayer() != pcbnew.Edge_Cuts or not isinstance(d, pcbnew.PCB_SHAPE):
            continue
        if d.GetShape() != pcbnew.SHAPE_T_SEGMENT:
            continue
        s, e = d.GetStart(), d.GetEnd()
        if s.y != mm(y) or e.y != mm(y):
            continue
        if min(s.x, e.x) <= mm(x1) and max(s.x, e.x) >= mm(x2):
            return d
    raise RuntimeError(f"y = {y} に x = {x1}〜{x2} を含む Edge.Cuts の線がない")


def add_edge_line(board: pcbnew.BOARD, start: pcbnew.VECTOR2I, end: pcbnew.VECTOR2I, width: int) -> None:
    line = pcbnew.PCB_SHAPE(board)
    line.SetShape(pcbnew.SHAPE_T_SEGMENT)
    line.SetLayer(pcbnew.Edge_Cuts)
    line.SetWidth(width)
    line.SetStart(start)
    line.SetEnd(end)
    board.Add(line)


def open_edge(board: pcbnew.BOARD, y: float, x1: float, x2: float) -> int:
    line = find_edge_line(board, y, x1, x2)
    # GetStart/GetEnd は内部の座標への参照を返すため、書き換える前に複製しておく
    s = pcbnew.VECTOR2I(line.GetStart().x, line.GetStart().y)
    e = pcbnew.VECTOR2I(line.GetEnd().x, line.GetEnd().y)
    left, right = (s, e) if s.x <= e.x else (e, s)
    width = line.GetWidth()
    line.SetStart(left)
    line.SetEnd(pcbnew.VECTOR2I(mm(x1), mm(y)))
    add_edge_line(board, pcbnew.VECTOR2I(mm(x2), mm(y)), right, width)
    return width


def add_tabs(cfg: BoardConfig, board: pcbnew.BOARD) -> None:
    for x1, x2 in cfg.tabs:
        width = open_edge(board, cfg.main_edge_y, x1, x2)
        open_edge(board, cfg.thumb_edge_y, x1, x2)
        for x in (x1, x2):
            add_edge_line(
                board,
                pcbnew.VECTOR2I(mm(x), mm(cfg.main_edge_y)),
                pcbnew.VECTOR2I(mm(x), mm(cfg.thumb_edge_y)),
                width,
            )


def add_mouse_bite(board: pcbnew.BOARD, ref: str, cx: float, y: float) -> None:
    fp = pcbnew.FOOTPRINT(board)
    fp.SetReference(ref)
    fp.SetValue("MouseBite")
    fp.Reference().SetVisible(False)
    fp.Value().SetVisible(False)
    board.Add(fp)
    fp.SetPosition(pcbnew.VECTOR2I(mm(cx), mm(y)))
    for i in HOLE_OFFSETS:
        pad = pcbnew.PAD(fp)
        pad.SetAttribute(pcbnew.PAD_ATTRIB_NPTH)
        pad.SetShape(pcbnew.PAD_SHAPE_CIRCLE)
        pad.SetSize(pcbnew.VECTOR2I(mm(HOLE_DIAMETER), mm(HOLE_DIAMETER)))
        pad.SetDrillSize(pcbnew.VECTOR2I(mm(HOLE_DIAMETER), mm(HOLE_DIAMETER)))
        pad.SetLayerSet(pcbnew.PAD.UnplatedHoleMask())
        fp.Add(pad)
        pad.SetPosition(pcbnew.VECTOR2I(mm(cx + i * HOLE_PITCH), mm(y)))


def add_mouse_bites(cfg: BoardConfig, board: pcbnew.BOARD) -> None:
    n = 1
    for x1, x2 in cfg.tabs:
        cx = (x1 + x2) / 2
        for y in (cfg.main_edge_y - HOLE_INSET, cfg.thumb_edge_y + HOLE_INSET):
            add_mouse_bite(board, f"MB{n}", cx, y)
            n += 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--board", required=True, choices=sorted(BOARDS), help="基板ごとの座標の設定")
    parser.add_argument("input", type=Path, help="設計の .kicad_pcb")
    parser.add_argument("output", type=Path, help="出力する面付けの .kicad_pcb")
    args = parser.parse_args()

    cfg = BOARDS[args.board]
    src = args.input.resolve()
    dst = args.output.resolve()
    if src == dst:
        print("入力と出力が同じファイルになっている", file=sys.stderr)
        return 1

    board = pcbnew.LoadBoard(str(src))
    flipped = flip_thumb(cfg, board)
    add_tabs(cfg, board)
    add_mouse_bites(cfg, board)

    pcbnew.ZONE_FILLER(board).Fill(board.Zones())

    dst.parent.mkdir(parents=True, exist_ok=True)
    # プロジェクト設定は設計の .kicad_pro をそのまま複製するので、SaveBoard には書かせない
    if not pcbnew.SaveBoard(str(dst), board, True):
        print(f"保存に失敗した: {dst}", file=sys.stderr)
        return 1
    shutil.copyfile(src.with_suffix(".kicad_pro"), dst.with_suffix(".kicad_pro"))
    for table in ("fp-lib-table", "sym-lib-table"):
        shutil.copyfile(src.parent / table, dst.parent / table)

    print(f"親指基板から移した要素: {flipped}")
    print(f"出力: {dst}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
