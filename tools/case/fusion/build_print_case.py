"""Arare の 3D プリント版ケース (ケース本体とスイッチプレート) を Fusion の新規 Design 文書に作る。

Fusion MCP の script 機能から run() を呼ぶ。実行のたびに新しい文書を作り、既存の文書には触れない。
座標は机の面を z = 0、+Y を奥とする mm で書く。primary は x が負の側 (x = KiCad x - 128.25) にあり、
板金版の文書 arare_case_sheet_primary と同じ位置に来る。
Fusion の API は長さを cm で扱うため、API に渡す直前に mm から変換する。
"""

import math

import adsk.core
import adsk.fusion


DOC_NAME = "arare_case_print"

# kicad-cli pcb export step --user-origin 0x0mm で出した基板の STEP。呼び出し側が run() の前に入れる。
# 空なら基板を置かない
STEP_PATH = ""

TILT = math.radians(9.0)
C = math.cos(TILT)
S = math.sin(TILT)
PIVOT_KC_Y = 15.4375  # 本体基板の奥端。本体の回転軸
PIVOT_Z = 10.8  # 回転軸でのスイッチプレート上面の高さ
X_SHIFT = -128.25
THUMB_SHIFT_Y = 22.5625
THUMB_PLATE_TOP_Z = 10.247

PLATE_T = 1.2
WALL_T = 2.0
STEP_WALL_T = 1.5
DECK_T = 4.0
OPEN_CLEAR = 0.5
PLATE_CLEAR = 0.3
KEY_UNIT = 19.0
SWITCH_HOLE = 14.0
CORNER_R = 2.0
TOP_CHAMFER = 0.5

SCREW_HOLE_D = 2.2
PILOT_D = 1.6
PILOT_DEPTH = 3.0

# 平面視の外形と、親指部の範囲
X0 = -118.625
X1 = -9.625
Y_FRONT = -102.0
Y_BACK = 7.0
X_STEP = -85.625
Y_STEP = -75.5625
Y_MAIN_FRONT_IN = Y_STEP + STEP_WALL_T  # 本体の内側の手前の面 (段差の壁の奥の面)
THUMB_DECK_TOP_Z = THUMB_PLATE_TOP_Z + DECK_T

J1_X = 26.125 + X_SHIFT
J1_SLOT_W = 19.0
J1_PLATE_NOTCH_END_KC_Y = 44.6
J2_Y = -67.6875
J2_SLOT_W = 15.0
J2_SLOT_TOP_Z = 17.2

MAIN_SWITCHES_KC = [
    (26.125, 62.9375), (26.125, 81.9375), (26.125, 100.9375),
    (45.125, 29.6875), (45.125, 48.6875), (45.125, 67.6875),
    (64.125, 24.9375), (64.125, 43.9375), (64.125, 62.9375),
    (83.125, 29.6875), (83.125, 48.6875), (83.125, 67.6875),
    (102.125, 34.4375), (102.125, 53.4375), (102.125, 72.4375),
]
THUMB_SWITCHES_KC = [(83.125, 108.0625), (102.125, 108.0625)]

# 本体のねじ (KiCad 座標、スイッチプレートの面内)。外形から 4.5mm 内側の線上で、頭 (φ3.8) を基板の外形から 0.5mm 以上離す
MAIN_SCREWS_KC = [
    (14.125, 12.9), (64.125, 12.9), (114.125, 12.9),
    (114.125, 50.0), (114.125, 85.9),
    (78.0, 85.9), (46.5, 85.9),
    (14.125, 62.0), (14.125, 113.4), (38.1, 113.4),
]
# 親指部のねじ (机の座標の x, y)
THUMB_SCREWS = [
    (-14.15, -80.0), (-14.15, -97.45), (-50.0, -97.45), (-80.0, -97.45), (-80.0, -78.5),
]

BIG = 60.0


def deck_under_z(y):
    """本体の天面の下面 (= スイッチプレート上面の平面) の、机の座標 y での高さ。"""
    return PIVOT_Z - y * S / C


def deck_top_z(y):
    return deck_under_z(y) + DECK_T / C


def main_world(x, y_local, z_local):
    """本体の面内の座標 (x は机の座標、y_local = 15.4375 - KiCad y、z_local = プレート上面からの高さ) を机の座標へ移す。"""
    return (x, y_local * C + z_local * S, PIVOT_Z - y_local * S + z_local * C)


def kc_main(p_kc):
    return (p_kc[0] + X_SHIFT, PIVOT_KC_Y - p_kc[1])


def kc_thumb(p_kc):
    return (p_kc[0] + X_SHIFT, THUMB_SHIFT_Y - p_kc[1])


def p3(p):
    return adsk.core.Point3D.create(p[0] / 10.0, p[1] / 10.0, p[2] / 10.0)


def real(mm):
    return adsk.core.ValueInput.createByReal(mm / 10.0)


class Builder:
    def __init__(self, root):
        self.root = root
        self._ref_sketch = None

    # --- 平面 ---
    def x_plane(self, x):
        inp = self.root.constructionPlanes.createInput()
        inp.setByOffset(self.root.yZConstructionPlane, real(x))
        return self.root.constructionPlanes.add(inp)

    def z_plane(self, z):
        inp = self.root.constructionPlanes.createInput()
        inp.setByOffset(self.root.xYConstructionPlane, real(z))
        return self.root.constructionPlanes.add(inp)

    def plate_plane(self, z_local, name):
        """スイッチプレート上面の平面から z_local だけ離れた、9° 傾いた平面。"""
        if self._ref_sketch is None:
            self._ref_sketch = self.root.sketches.add(self.root.xYConstructionPlane)
            self._ref_sketch.name = "plate_plane_ref"
        pts = [
            self._ref_sketch.sketchPoints.add(p3(main_world(x, y, z_local)))
            for x, y in [(X1, 0.0), (X0, 0.0), (X0, -100.0)]
        ]
        inp = self.root.constructionPlanes.createInput()
        inp.setByThreePoints(pts[0], pts[1], pts[2])
        plane = self.root.constructionPlanes.add(inp)
        plane.name = name
        return plane

    # --- スケッチ ---
    def sketch(self, plane, name):
        sk = self.root.sketches.add(plane)
        sk.name = name
        return sk

    @staticmethod
    def polygon(sk, world_pts):
        lines = sk.sketchCurves.sketchLines
        pts = [sk.modelToSketchSpace(p3(p)) for p in world_pts]
        first = lines.addByTwoPoints(pts[0], pts[1])
        prev = first
        for p in pts[2:]:
            prev = lines.addByTwoPoints(prev.endSketchPoint, p)
        lines.addByTwoPoints(prev.endSketchPoint, first.startSketchPoint)

    @staticmethod
    def circle(sk, world_center, d):
        sk.sketchCurves.sketchCircles.addByCenterRadius(sk.modelToSketchSpace(p3(world_center)), d / 20.0)

    # --- 押し出し ---
    def extrude(self, sk, total, op, name, body=None, largest_only=False):
        """スケッチの平面の両側へ total / 2 ずつ押し出す。押し出しの向きの正負に依存しないよう、常に対称にする。"""
        profs = sorted(sk.profiles, key=lambda p: p.areaProperties().area, reverse=True)
        if not profs:
            raise RuntimeError(f"{name}: プロファイルがない")
        coll = adsk.core.ObjectCollection.create()
        for p in (profs[:1] if largest_only else profs):
            coll.add(p)
        ext = self.root.features.extrudeFeatures
        inp = ext.createInput(coll, op)
        inp.setSymmetricExtent(real(total), True)
        if body is not None:
            inp.participantBodies = [body]
        feat = ext.add(inp)
        feat.name = name
        return feat

    def side_extrude(self, yz_pts, xa, xb, op, name, body=None):
        xm = (xa + xb) / 2
        sk = self.sketch(self.x_plane(xm), name + "_sk")
        self.polygon(sk, [(xm, y, z) for y, z in yz_pts])
        return self.extrude(sk, abs(xb - xa), op, name, body)

    def plan_extrude(self, xy_pts, za, zb, op, name, body=None):
        zm = (za + zb) / 2
        sk = self.sketch(self.z_plane(zm), name + "_sk")
        self.polygon(sk, [(x, y, zm) for x, y in xy_pts])
        return self.extrude(sk, abs(zb - za), op, name, body)


def rect(xa, ya, xb, yb):
    return [(xa, ya), (xb, ya), (xb, yb), (xa, yb)]


def find_body(root, name):
    body = root.bRepBodies.itemByName(name)
    if body is None:
        raise RuntimeError(f"ボディが見つからない: {name}")
    return body


def check_single_solid(body):
    if body.lumps.count != 1 or not body.isSolid:
        raise RuntimeError(f"{body.name}: 閉じた 1 つの立体になっていない (lumps = {body.lumps.count})")


def build_case(b, name):
    root = b.root
    ops = adsk.fusion.FeatureOperations
    cut = ops.CutFeatureOperation

    feat = b.side_extrude(
        [(Y_FRONT, 0.0), (Y_BACK, 0.0), (Y_BACK, deck_top_z(Y_BACK)), (Y_FRONT, deck_top_z(Y_FRONT))],
        X0, X1, ops.NewBodyFeatureOperation, "case_block")
    body = feat.bodies.item(0)
    body.name = name

    # 隅の R は、くり抜く前の 4 本の鉛直な稜線に付ける。くり抜いた後では稜線が増えて選びにくい
    edges = adsk.core.ObjectCollection.create()
    for e in body.edges:
        a = e.startVertex.geometry
        c = e.endVertex.geometry
        if abs(a.x - c.x) < 1e-6 and abs(a.y - c.y) < 1e-6:
            edges.add(e)
    if edges.count != 4:
        raise RuntimeError(f"鉛直な稜線が {edges.count} 本")
    fillets = root.features.filletFeatures
    fin = fillets.createInput()
    fin.edgeSetInputs.addConstantRadiusEdgeSet(edges, real(CORNER_R), False)
    fillets.add(fin).name = "case_corner_r"

    b.plan_extrude(rect(X_STEP, Y_FRONT - 5, X1 + 5, Y_STEP), THUMB_DECK_TOP_Z, BIG, cut, "thumb_pocket", body)

    xa = X0 + WALL_T
    xb = X1 - WALL_T
    ya = Y_MAIN_FRONT_IN
    yb = Y_BACK - WALL_T
    b.side_extrude([(ya, -1.0), (yb, -1.0), (yb, deck_under_z(yb)), (ya, deck_under_z(ya))],
                   xa, xb, cut, "hollow_main", body)
    yf = Y_FRONT + WALL_T
    yo = ya + 0.5  # hollow_main と重ねて、間に薄い面を残さない
    b.side_extrude([(yf, -1.0), (yo, -1.0), (yo, deck_under_z(yo)), (yf, deck_under_z(yf))],
                   xa, X_STEP - WALL_T, cut, "hollow_left_column", body)
    b.plan_extrude(rect(X_STEP, yf, xb, yo), -1.0, THUMB_PLATE_TOP_Z, cut, "hollow_thumb", body)

    # 天面の開口。本体は天面に垂直に抜く
    half = KEY_UNIT / 2 + OPEN_CLEAR
    sk = b.sketch(b.plate_plane(0.0, "plate_top_plane"), "main_opening")
    for p in MAIN_SWITCHES_KC:
        x, y = kc_main(p)
        b.polygon(sk, [main_world(px, py, 0.0) for px, py in rect(x - half, y - half, x + half, y + half)])
    b.extrude(sk, 2 * (DECK_T + 1.0), cut, "main_opening_cut", body)

    xs = [kc_thumb(p)[0] for p in THUMB_SWITCHES_KC]
    yc = kc_thumb(THUMB_SWITCHES_KC[0])[1]
    b.plan_extrude(rect(min(xs) - half, yc - half, max(xs) + half, Y_STEP),
                   THUMB_PLATE_TOP_Z - 1.0, THUMB_DECK_TOP_Z + 1.0, cut, "thumb_opening_cut", body)

    # 下穴。天面の下面から PILOT_DEPTH だけ入れ、上面へは貫通させない
    sk = b.sketch(b.plate_plane(0.0, "plate_top_plane_pilot"), "main_pilot")
    for p in MAIN_SCREWS_KC:
        x, y = kc_main(p)
        b.circle(sk, main_world(x, y, 0.0), PILOT_D)
    b.extrude(sk, 2 * PILOT_DEPTH, cut, "main_pilot_cut", body)

    sk = b.sketch(b.z_plane(THUMB_PLATE_TOP_Z), "thumb_pilot")
    for x, y in THUMB_SCREWS:
        b.circle(sk, (x, y, THUMB_PLATE_TOP_Z), PILOT_D)
    b.extrude(sk, 2 * PILOT_DEPTH, cut, "thumb_pilot_cut", body)

    # J2 のプラグの切り欠き。長方形の上に半円を載せた形
    xm = X1 - WALL_T / 2 + 0.5
    r = J2_SLOT_W / 2
    zc = J2_SLOT_TOP_Z - r
    sk = b.sketch(b.x_plane(xm), "j2_slot")
    b.polygon(sk, [(xm, y, z) for y, z in rect(J2_Y - r, -1.0, J2_Y + r, zc)])
    b.circle(sk, (xm, J2_Y, zc), J2_SLOT_W)
    b.extrude(sk, WALL_T + 1.0, cut, "j2_slot_cut", body)

    chamfer_top(root, body)
    check_single_solid(body)
    return body


def chamfer_top(root, body):
    """天面の上面のうち、外周と段差の稜線を面取りする。開口の縁は面取りしない。"""
    edges = adsk.core.ObjectCollection.create()
    for f in body.faces:
        if f.geometry.surfaceType != adsk.core.SurfaceTypes.PlaneSurfaceType:
            continue
        ok, n = f.evaluator.getNormalAtPoint(f.pointOnFace)
        p = f.pointOnFace
        py, pz = p.y * 10, p.z * 10
        is_main_top = abs(n.y - S) < 1e-4 and abs(n.z - C) < 1e-4 and abs(pz - deck_top_z(py)) < 1e-3
        is_thumb_top = abs(n.z - 1) < 1e-6 and abs(pz - THUMB_DECK_TOP_Z) < 1e-3
        if not (is_main_top or is_thumb_top):
            continue
        for loop in f.loops:
            if not loop.isOuter:
                continue
            for e in loop.edges:
                if is_thumb_top:
                    # 段差の壁との境は凹の稜線なので外す
                    bb = e.boundingBox
                    on_front = abs(bb.minPoint.y * 10 - Y_FRONT) < CORNER_R + 0.01
                    on_right = abs(bb.maxPoint.x * 10 - X1) < CORNER_R + 0.01
                    if not (on_front or on_right):
                        continue
                edges.add(e)
    chamfers = root.features.chamferFeatures
    cin = chamfers.createInput2()
    cin.chamferEdgeSets.addEqualDistanceChamferEdgeSet(edges, real(TOP_CHAMFER), False)
    chamfers.add(cin).name = "case_top_chamfer"


def build_main_plate(b, name):
    ops = adsk.fusion.FeatureOperations
    xa = X0 + WALL_T + PLATE_CLEAR
    xb = X1 - WALL_T - PLATE_CLEAR
    xs = X_STEP - WALL_T - PLATE_CLEAR
    # プレートの端面は面に垂直なので、奥の壁には上面の縁が、手前の壁には下面の縁が先に近づく
    y_back = (Y_BACK - WALL_T - PLATE_CLEAR) / C
    y_front_right = (Y_MAIN_FRONT_IN + PLATE_CLEAR + PLATE_T * S) / C
    y_front_left = (Y_FRONT + WALL_T + PLATE_CLEAR + PLATE_T * S) / C
    zl = -PLATE_T / 2
    sk = b.sketch(b.plate_plane(zl, "plate_main_mid_plane"), name + "_outline")
    outline = [(xa, y_back), (xb, y_back), (xb, y_front_right), (xs, y_front_right), (xs, y_front_left), (xa, y_front_left)]
    b.polygon(sk, [main_world(x, y, zl) for x, y in outline])
    h = SWITCH_HOLE / 2
    for p in MAIN_SWITCHES_KC:
        x, y = kc_main(p)
        b.polygon(sk, [main_world(px, py, zl) for px, py in rect(x - h, y - h, x + h, y + h)])
    for p in MAIN_SCREWS_KC:
        x, y = kc_main(p)
        b.circle(sk, main_world(x, y, zl), SCREW_HOLE_D)
    feat = b.extrude(sk, PLATE_T, ops.NewBodyFeatureOperation, name, largest_only=True)
    body = feat.bodies.item(0)
    body.name = name
    check_single_solid(body)
    return body


def build_thumb_plate(b, name):
    ops = adsk.fusion.FeatureOperations
    zm = THUMB_PLATE_TOP_Z - PLATE_T / 2
    sk = b.sketch(b.z_plane(zm), name + "_outline")
    b.polygon(sk, [(x, y, zm) for x, y in rect(
        X_STEP + PLATE_CLEAR, Y_FRONT + WALL_T + PLATE_CLEAR,
        X1 - WALL_T - PLATE_CLEAR, Y_MAIN_FRONT_IN - PLATE_CLEAR)])
    h = SWITCH_HOLE / 2
    for p in THUMB_SWITCHES_KC:
        x, y = kc_thumb(p)
        b.polygon(sk, [(px, py, zm) for px, py in rect(x - h, y - h, x + h, y + h)])
    for x, y in THUMB_SCREWS:
        b.circle(sk, (x, y, zm), SCREW_HOLE_D)
    feat = b.extrude(sk, PLATE_T, ops.NewBodyFeatureOperation, name, largest_only=True)
    body = feat.bodies.item(0)
    body.name = name
    check_single_solid(body)
    return body


def mirror_to_secondary(root, names):
    coll = adsk.core.ObjectCollection.create()
    for n in names:
        coll.add(find_body(root, n))
    mi = root.features.mirrorFeatures.createInput(coll, root.yZConstructionPlane)
    mi.isCombine = False
    before = root.bRepBodies.count
    root.features.mirrorFeatures.add(mi).name = "mirror_to_secondary"
    if root.bRepBodies.count != before + len(names):
        raise RuntimeError("ミラーで増えたボディの数が想定と違う")
    # ミラーの結果の並びは保証されないので、体積の近い元のボディの名前を引き継ぐ
    for i in range(before, root.bRepBodies.count):
        body = root.bRepBodies.item(i)
        src = min(names, key=lambda n: abs(find_body(root, n).volume - body.volume))
        body.name = src.replace("primary_", "secondary_")


def cut_j1(b, case, plate):
    cut = adsk.fusion.FeatureOperations.CutFeatureOperation
    half = J1_SLOT_W / 2
    yi = Y_BACK - WALL_T
    yo = Y_BACK + 1.0
    b.side_extrude([(yi, -1.0), (yo, -1.0), (yo, deck_under_z(yo)), (yi, deck_under_z(yi))],
                   J1_X - half, J1_X + half, cut, "j1_slot_cut", case)

    zl = -PLATE_T / 2
    sk = b.sketch(b.plate_plane(zl, "plate_main_mid_plane_j1"), "j1_plate_notch")
    b.polygon(sk, [main_world(x, y, zl) for x, y in rect(
        J1_X - half, PIVOT_KC_Y - J1_PLATE_NOTCH_END_KC_Y, J1_X + half, 10.0)])
    b.extrude(sk, PLATE_T + 2.0, cut, "j1_plate_notch_cut", plate)
    check_single_solid(case)
    check_single_solid(plate)


def main_pose_matrix():
    m = adsk.core.Matrix3D.create()
    m.setWithCoordinateSystem(
        adsk.core.Point3D.create(0, 0, PIVOT_Z / 10.0),
        adsk.core.Vector3D.create(1, 0, 0),
        adsk.core.Vector3D.create(0, C, -S),
        adsk.core.Vector3D.create(0, S, C),
    )
    return m


def translation(x, y, z):
    m = adsk.core.Matrix3D.create()
    m.translation = adsk.core.Vector3D.create(x / 10.0, y / 10.0, z / 10.0)
    return m


def _mul(a, b):
    """a の後に b を掛けた変換を返す。"""
    m = a.copy()
    m.transformBy(b)
    return m


def temp_box(xa, ya, za, xb, yb, zb):
    tm = adsk.fusion.TemporaryBRepManager.get()
    obb = adsk.core.OrientedBoundingBox3D.create(
        p3(((xa + xb) / 2, (ya + yb) / 2, (za + zb) / 2)),
        adsk.core.Vector3D.create(1, 0, 0), adsk.core.Vector3D.create(0, 1, 0),
        abs(xb - xa) / 10.0, abs(yb - ya) / 10.0, abs(zb - za) / 10.0)
    return tm.createBox(obb)


def add_ref_component(root, name, temp_bodies):
    occ = root.occurrences.addNewComponent(adsk.core.Matrix3D.create())
    comp = occ.component
    comp.name = name
    bf = comp.features.baseFeatures.add()
    bf.startEdit()
    for body_name, tb in temp_bodies:
        comp.bRepBodies.add(tb, bf).name = body_name
    bf.finishEdit()
    return occ


def add_ref_keys_and_plugs(root):
    tm = adsk.fusion.TemporaryBRepManager.get()
    pose = main_pose_matrix()

    # スイッチは穴 (14mm 角) に干渉しない太さの胴と、キーキャップの外形だけで表す
    def key_bodies(center_xy, prefix):
        x, y = center_xy
        stem = temp_box(x - 6.9, y - 6.9, 0.0, x + 6.9, y + 6.9, 3.0)
        cap = temp_box(x - 8.75, y - 8.75, 3.0, x + 8.75, y + 8.75, 8.0)
        return [(prefix + "_switch", stem), (prefix + "_keycap", cap)]

    main = []
    for i, p in enumerate(MAIN_SWITCHES_KC):
        for n, tb in key_bodies(kc_main(p), f"k{i + 1}"):
            tm.transform(tb, pose)
            main.append((n, tb))
    add_ref_component(root, "ref_keys_main", main)

    thumb = []
    for i, p in enumerate(THUMB_SWITCHES_KC):
        for n, tb in key_bodies(kc_thumb(p), f"t{i + 1}"):
            tm.transform(tb, translation(0, 0, THUMB_PLATE_TOP_Z))
            thumb.append((n, tb))
    add_ref_component(root, "ref_keys_thumb", thumb)

    # J1 のプラグのオーバーモールド (13 x 7.5 x 30)。差し込み口は KiCad y = 41.525、基板下面から 1.735 下
    y_open = PIVOT_KC_Y - 41.525
    zc = -(2.2 + 1.6) - 1.735
    j1 = temp_box(J1_X - 6.5, y_open, zc - 3.75, J1_X + 6.5, y_open + 30.0, zc + 3.75)
    tm.transform(j1, pose)
    add_ref_component(root, "ref_plug_j1", [("overmold_13x7p5x30", j1)])

    # J2 のプラグ。寸法と位置は板金版の文書の ref_plug_j2 と同じ (持ち手とケーブルは推定)
    yc, zj = -67.688, 9.692
    tip = temp_box(-45.088, -71.858, 8.412, -43.088, -63.517, 10.972)
    block = temp_box(-43.088, -73.188, 6.692, -33.088, -62.188, 12.692)
    grip = tm.createCylinderOrCone(p3((-33.088, yc, zj)), 0.6, p3((-17.088, yc, zj)), 0.6)
    cable = tm.createCylinderOrCone(p3((-17.088, yc, zj)), 0.4, p3((2.912, yc, zj)), 0.4)
    add_ref_component(root, "ref_plug_j2", [
        ("tip_2mm", tip), ("block_11x6x10", block), ("grip_d12x16", grip), ("cable_d8_estimate", cable)])


def add_ref_pcb(app, design, step_path):
    """kicad-cli pcb export step --user-origin 0x0mm の STEP を 2 回読み込み、本体基板と親指基板に分けて姿勢に置く。"""
    root = design.rootComponent
    im = app.importManager

    def is_thumb(occ):
        # 読み込んだ直後の Occurrence.boundingBox は一部の部品で正しい値を返さないため、
        # 部品は配置の原点で、基板 (配置が原点のまま) はボディの範囲で判定する
        t = occ.transform2.translation
        cx, cy = t.x * 10, -t.y * 10
        if abs(cx) < 1e-6 and abs(cy) < 1e-6:
            bb = occ.component.bRepBodies.item(0).boundingBox
            cx = (bb.minPoint.x + bb.maxPoint.x) * 5
            cy = -(bb.minPoint.y + bb.maxPoint.y) * 5
        return cx >= 54 and cy >= 83

    # STEP は基板下面が z = 0。本体は基板下面が局所 z = -(2.2 + 1.6) に来るように置く
    main_m = _mul(translation(X_SHIFT, PIVOT_KC_Y, -(2.2 + 1.6)), main_pose_matrix())
    thumb_m = translation(X_SHIFT, THUMB_SHIFT_Y, THUMB_PLATE_TOP_Z - 2.2 - 1.6)

    for name, keep_thumb, m in [("ref_pcb_main", False, main_m), ("ref_pcb_thumb", True, thumb_m)]:
        before = root.occurrences.count
        im.importToTarget(im.createSTEPImportOptions(step_path), root)
        if root.occurrences.count != before + 1:
            raise RuntimeError("STEP の読み込みで増えたオカレンスの数が想定と違う")
        top = root.occurrences.item(before)
        top.component.name = name
        # 部品が 1 段深い階層に入っていることがある
        holder = top.component
        while holder.occurrences.count == 1 and holder.bRepBodies.count == 0:
            holder = holder.occurrences.item(0).component
        for child in list(holder.occurrences):
            if is_thumb(child) != keep_thumb:
                child.deleteMe()
        print(f"{name}: 部品 {holder.occurrences.count} 個")
        top.transform2 = m
        if design.snapshots.hasPendingSnapshot:
            design.snapshots.add()


def check_clearances(app, design):
    """ケース本体・プレートと参考部品の干渉と最小の隙間を出す。"""
    root = design.rootComponent
    parts = [find_body(root, n) for n in ["primary_case", "primary_plate_main", "primary_plate_thumb"]]
    refs = [o for o in root.occurrences if o.component.name.startswith("ref_")]

    coll = adsk.core.ObjectCollection.create()
    for p in parts:
        coll.add(p)
    for o in refs:
        coll.add(o)
    inp = design.createInterferenceInput(coll)
    inp.areCoincidentFacesIncluded = False
    results = design.analyzeInterference(inp)
    print(f"干渉: {results.count} 件")
    for r in results:
        a, c = r.entityOne, r.entityTwo
        print(f"  {a.name} x {c.name}: {r.interferenceBody.volume * 1000:.3f} mm3")

    mm = app.measureManager
    for p in parts:
        for o in refs:
            best = None
            for body in all_bodies(o):
                d = mm.measureMinimumDistance(p, body).value * 10
                if best is None or d < best[0]:
                    best = (d, body.name)
            print(f"  隙間 {p.name} - {o.component.name}: {best[0]:.3f} mm ({best[1]})")


def all_bodies(occ):
    out = [b for b in occ.bRepBodies]
    for child in occ.childOccurrences:
        out.extend(all_bodies(child))
    return out


def report(root):
    for body in root.bRepBodies:
        bb = body.boundingBox
        print(f"{body.name}: 体積 = {body.volume * 1000:.1f} mm3, "
              f"x = {bb.minPoint.x * 10:.3f}..{bb.maxPoint.x * 10:.3f}, "
              f"y = {bb.minPoint.y * 10:.3f}..{bb.maxPoint.y * 10:.3f}, "
              f"z = {bb.minPoint.z * 10:.3f}..{bb.maxPoint.z * 10:.3f}")


def run(_context: str):
    app = adsk.core.Application.get()
    # 作りかけで残った未保存の同名の文書だけを閉じる。保存済みの文書は閉じない
    for d in list(app.documents):
        if d.name == DOC_NAME and not d.isSaved:
            d.close(False)
    doc = app.documents.add(adsk.core.DocumentTypes.FusionDesignDocumentType)
    doc.name = DOC_NAME
    design = adsk.fusion.Design.cast(doc.products.itemByProductType("DesignProductType"))
    design.designType = adsk.fusion.DesignTypes.ParametricDesignType
    root = design.rootComponent
    b = Builder(root)

    case = build_case(b, "primary_case")
    plate_main = build_main_plate(b, "primary_plate_main")
    build_thumb_plate(b, "primary_plate_thumb")
    mirror_to_secondary(root, ["primary_case", "primary_plate_main", "primary_plate_thumb"])
    cut_j1(b, case, plate_main)
    report(root)

    add_ref_keys_and_plugs(root)
    if STEP_PATH:
        add_ref_pcb(app, design, STEP_PATH)
    check_clearances(app, design)
    for sk in root.sketches:
        sk.isVisible = False
    app.activeViewport.fit()
