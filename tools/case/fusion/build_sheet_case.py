"""Arare の板金版ケース (primary / secondary のスイッチプレートと枠) を Fusion の新規 Design 文書に作る。

Fusion MCP の script 機能から run() を呼ぶ。既存の文書には触れない。
座標は KiCad 座標 (mm) で書き、局所座標 (X = KiCad x, Y = 回転軸からの奥行き, Z = 上) に変換して作る。
Fusion の API は長さを cm で扱うため、API に渡す直前に mm から変換する。
外形のスケッチは枠とスイッチプレートで 1 つずつ。primary と secondary の 4 部品はこの 2 つのスケッチから作る。
"""

import math

import adsk.core
import adsk.fusion


DOC_NAME = "arare_case_sheet_primary"
SHEET_RULE_NAME = "arare_sheet_1p2"
PLATE_SKETCH_NAME = "switch_plate_outline"
FRAME_SKETCH_NAME = "frame_outline"

# 曲げ線に枠の上面の辺を選ぶため、isFlipped = False だと脚が上へ出る
LEG_FLIPPED = True

# 寸法の初期値。arare-case.md と arare-case-sheet.md の値
P = {
    "border": 7.0,
    "back_ext": 20.0,
    "frame_open_clear": 0.5,
    "j1_notch_clear": 3.0,
    "j1_notch_r": 1.0,
    "tilt_deg": 9.0,
    "main_raise": 4.0,
    "under_pcb_clear": 3.0,
    "pcb_t": 1.6,
    "plate_top_to_pcb_top": 2.2,
    "key_unit": 19.0,
    "switch_hole": 14.0,
    "plug_w": 13.0,
    "leg_len": 7.0,
}

# ユーザーパラメータにするのはここに挙げた値だけ。P のそれ以外はスクリプトの定数で、
# スケッチには数値で入るため、Fusion 上で変える手段を用意しない (変えるときはスクリプトで作り直す)。
# 板厚と曲げの内側 R は板金ルールで持つ。ルールの値はユーザーパラメータの式を受け付けない
USER_PARAM_COMMENTS = {
    "border": "枠の縁の幅",
    "leg_len": "奥の脚の長さ (solve_leg で下端が z = 0 になる値に合わせる)",
}

# KiCad 座標 (mm)。本体基板のスイッチ 15 個
MAIN_SWITCHES_KC = [
    (26.125, 62.9375), (26.125, 81.9375), (26.125, 100.9375),
    (45.125, 29.6875), (45.125, 48.6875), (45.125, 67.6875),
    (64.125, 24.9375), (64.125, 43.9375), (64.125, 62.9375),
    (83.125, 29.6875), (83.125, 48.6875), (83.125, 67.6875),
    (102.125, 34.4375), (102.125, 53.4375), (102.125, 72.4375),
]
PIVOT_KC_Y = 15.4375  # 本体基板の奥端。ここを回転軸とし、局所 Y = 0 にする
J1_OPEN_KC_X = 26.125
J1_END_KC_Y = 44.6  # プラグの上の切り欠きの手前端 (基板の上へ 3mm 延ばした位置)
MAIN_OUTLINE_LEFT_KC = 16.625
MAIN_OUTLINE_RIGHT_KC = 111.625
MAIN_OUTLINE_STEP_KC = 35.625
FRONT_UPPER_KC_Y = 110.4375
FRONT_LOWER_KC_Y = 81.9375

T = None  # 板厚 (mm)。run() で板金ルールから読む
B = P["border"]
TILT = math.radians(P["tilt_deg"])
PIVOT_Z = P["under_pcb_clear"] + P["pcb_t"] + P["plate_top_to_pcb_top"] + P["main_raise"]

X_L = MAIN_OUTLINE_LEFT_KC - B
X_R = MAIN_OUTLINE_RIGHT_KC + B
X_STEP = MAIN_OUTLINE_STEP_KC + B
NOTCH_HALF = P["plug_w"] / 2 + P["j1_notch_clear"]
NOTCH_L = J1_OPEN_KC_X - NOTCH_HALF
NOTCH_R = J1_OPEN_KC_X + NOTCH_HALF
OPEN_HALF = (P["key_unit"] + 2 * P["frame_open_clear"]) / 2
SWITCH_HALF = P["switch_hole"] / 2


def ly(y_kc):
    return PIVOT_KC_Y - y_kc


Y_PLATE_BACK = ly(PIVOT_KC_Y - B)
Y_FRAME_BACK = ly(PIVOT_KC_Y - B - P["back_ext"])
Y_FRONT_UPPER = ly(FRONT_UPPER_KC_Y + B)
Y_FRONT_LOWER = ly(FRONT_LOWER_KC_Y + B)
Y_J1_END = ly(J1_END_KC_Y)


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1])


def _add(a, b):
    return (a[0] + b[0], a[1] + b[1])


def _scale(a, k):
    return (a[0] * k, a[1] * k)


def _unit(a):
    n = math.hypot(a[0], a[1])
    return (a[0] / n, a[1] / n)


def _pt(p):
    # Fusion の内部単位は cm
    return adsk.core.Point3D.create(p[0] / 10.0, p[1] / 10.0, 0)


def _mm(v):
    return f"{v:.6f} mm"


def add_point(sk, xy):
    return sk.sketchPoints.add(_pt(xy))


def add_ref_point(sk, xy):
    p = add_point(sk, xy)
    p.isFixed = True
    return p


def add_axis_line(sk, p1, p2, horizontal):
    line = sk.sketchCurves.sketchLines.addByTwoPoints(p1, p2)
    # 軸に平行に描いた線には水平・垂直の拘束が自動で付くことがあり、重ねて付けると過拘束になる
    cls = adsk.fusion.HorizontalConstraint if horizontal else adsk.fusion.VerticalConstraint
    for c in line.geometricConstraints:
        if c.objectType == cls.classType():
            return line
    if horizontal:
        sk.geometricConstraints.addHorizontal(line)
    else:
        sk.geometricConstraints.addVertical(line)
    return line


def add_dim(sk, p1, p2, horizontal, expr):
    o = adsk.fusion.DimensionOrientations
    orient = o.HorizontalDimensionOrientation if horizontal else o.VerticalDimensionOrientation
    g1 = p1.geometry
    g2 = p2.geometry
    text = adsk.core.Point3D.create((g1.x + g2.x) / 2 + 0.3, (g1.y + g2.y) / 2 + 0.3, 0)
    d = sk.sketchDimensions.addDistanceDimension(p1, p2, orient, text)
    d.parameter.expression = expr
    return d


def add_corner_arc(sk, p_start, start_xy, corner_xy, p_end, end_xy, r):
    """直角の角 corner_xy を半径 r で丸める円弧を、接点 2 つの既存の点の間に描く。"""
    c = _sub(_add(start_xy, end_xy), corner_xy)
    m = _add(c, _scale(_unit(_sub(corner_xy, c)), r))
    arc = sk.sketchCurves.sketchArcs.addByThreePoints(p_start, _pt(m), p_end)
    sk.sketchDimensions.addRadialDimension(arc, _pt(m)).parameter.expression = _mm(r)
    return arc


def draw_outline(sk, back_y, back_expr):
    """枠とスイッチプレートに共通の外形を描き、奥の辺の J1 の切り欠きの両端の点と基準点 J を返す。

    外形の各辺は、基板外形の位置に固定した基準点からの距離 (式 border) で決まる。
    奥の辺は J1 の切り欠きの両端で 3 本に分けておき、切り欠きの領域を別のプロファイルにする。
    """
    # 基準点は外形・切り欠き・穴の線に載らない位置に置く。線上に載ると一致拘束で線が固定され、寸法と衝突する
    ref_j = add_ref_point(sk, (J1_OPEN_KC_X, ly(PIVOT_KC_Y)))
    ref_left_front = add_ref_point(sk, (MAIN_OUTLINE_LEFT_KC, ly(FRONT_UPPER_KC_Y)))
    ref_right_front = add_ref_point(sk, (MAIN_OUTLINE_RIGHT_KC, ly(FRONT_LOWER_KC_Y)))
    ref_step = add_ref_point(sk, (MAIN_OUTLINE_STEP_KC, ly(FRONT_LOWER_KC_Y)))

    bl = add_point(sk, (X_L, back_y))
    nl = add_point(sk, (NOTCH_L, back_y))
    nr = add_point(sk, (NOTCH_R, back_y))
    br = add_point(sk, (X_R, back_y))
    fr = add_point(sk, (X_R, Y_FRONT_LOWER))
    fs1 = add_point(sk, (X_STEP, Y_FRONT_LOWER))
    fs2 = add_point(sk, (X_STEP, Y_FRONT_UPPER))
    fl = add_point(sk, (X_L, Y_FRONT_UPPER))

    add_axis_line(sk, bl, nl, True)
    add_axis_line(sk, nl, nr, True)
    add_axis_line(sk, nr, br, True)
    add_axis_line(sk, br, fr, False)
    add_axis_line(sk, fr, fs1, True)
    add_axis_line(sk, fs1, fs2, False)
    add_axis_line(sk, fs2, fl, True)
    add_axis_line(sk, fl, bl, False)

    add_dim(sk, ref_left_front, bl, True, "border")
    add_dim(sk, ref_j, bl, False, back_expr)
    add_dim(sk, ref_right_front, br, True, "border")
    add_dim(sk, ref_right_front, fr, False, "border")
    add_dim(sk, ref_step, fs1, True, "border")
    add_dim(sk, ref_left_front, fl, False, "border")
    return ref_j, nl, nr


def draw_squares(sk, half):
    for x, y in MAIN_SWITCHES_KC:
        cx, cy = x, ly(y)
        corners = [
            (cx - half, cy - half), (cx + half, cy - half),
            (cx + half, cy + half), (cx - half, cy + half),
        ]
        for i in range(4):
            line = sk.sketchCurves.sketchLines.addByTwoPoints(_pt(corners[i]), _pt(corners[(i + 1) % 4]))
            line.isFixed = True


def offset_plane(root, expr):
    cpi = root.constructionPlanes.createInput()
    cpi.setByOffset(root.xYConstructionPlane, adsk.core.ValueInput.createByString(expr))
    return root.constructionPlanes.add(cpi)


def build_plate_sketch(root):
    sk = root.sketches.add(offset_plane(root, f"{-T / 2} mm"))
    sk.name = PLATE_SKETCH_NAME
    ref_j, nl, nr = draw_outline(sk, Y_PLATE_BACK, "border")

    pl = add_point(sk, (NOTCH_L, Y_J1_END))
    pr = add_point(sk, (NOTCH_R, Y_J1_END))
    add_axis_line(sk, nl, pl, False)
    add_axis_line(sk, pl, pr, True)
    add_axis_line(sk, pr, nr, False)
    add_dim(sk, ref_j, pl, True, _mm(NOTCH_HALF))
    add_dim(sk, ref_j, pr, True, _mm(NOTCH_HALF))
    add_dim(sk, ref_j, pl, False, _mm(J1_END_KC_Y - PIVOT_KC_Y))

    draw_squares(sk, SWITCH_HALF)
    return sk


def build_frame_sketch(root):
    sk = root.sketches.add(offset_plane(root, f"{T / 2} mm"))
    sk.name = FRAME_SKETCH_NAME
    # 奥の延長の起点はスイッチプレートの奥の辺なので、border に back_ext を足した距離にする
    ref_j, nl, nr = draw_outline(sk, Y_FRAME_BACK, f"border + {_mm(P['back_ext'])}")

    r = P["j1_notch_r"]
    t1l_xy = (NOTCH_L, Y_PLATE_BACK + r)
    t2l_xy = (NOTCH_L + r, Y_PLATE_BACK)
    t2r_xy = (NOTCH_R - r, Y_PLATE_BACK)
    t1r_xy = (NOTCH_R, Y_PLATE_BACK + r)
    t1l = add_point(sk, t1l_xy)
    t2l = add_point(sk, t2l_xy)
    t2r = add_point(sk, t2r_xy)
    t1r = add_point(sk, t1r_xy)

    vl = add_axis_line(sk, nl, t1l, False)
    arc_l = add_corner_arc(sk, t1l, t1l_xy, (NOTCH_L, Y_PLATE_BACK), t2l, t2l_xy, r)
    hb = add_axis_line(sk, t2l, t2r, True)
    arc_r = add_corner_arc(sk, t2r, t2r_xy, (NOTCH_R, Y_PLATE_BACK), t1r, t1r_xy, r)
    vr = add_axis_line(sk, t1r, nr, False)
    gc = sk.geometricConstraints
    gc.addTangent(arc_l, vl)
    gc.addTangent(arc_l, hb)
    gc.addTangent(arc_r, hb)
    gc.addTangent(arc_r, vr)

    add_dim(sk, ref_j, t1l, True, _mm(NOTCH_HALF))
    add_dim(sk, ref_j, t1r, True, _mm(NOTCH_HALF))
    add_dim(sk, ref_j, t2l, False, "border")

    draw_squares(sk, OPEN_HALF)
    return sk


def find_body(root, name):
    body = root.bRepBodies.itemByName(name)
    if body is None:
        raise RuntimeError(f"ボディが見つからない: {name}")
    return body


def pick_profiles(sk, notch, notch_center):
    """板にするプロファイルを返す。notch = False のときは J1 の切り欠きの領域も含める。"""
    # 外形と穴を同じスケッチに描き、外形から穴を除いた領域 (面積最大のプロファイル) を板にする。
    # 枠の開口は隣どうしが重なり、板金ボディに重なる切り抜きを順に掛けると切れないため
    profs = sorted(sk.profiles, key=lambda p: p.areaProperties().area, reverse=True)
    if notch:
        return [profs[0]]

    def dist(p):
        c = p.areaProperties().centroid
        return math.hypot(c.x * 10 - notch_center[0], c.y * 10 - notch_center[1])

    notch_prof = min(profs[1:], key=dist)
    if dist(notch_prof) > 1.0:
        raise RuntimeError(f"{sk.name}: J1 の切り欠きの領域のプロファイルが見つからない")
    return [profs[0], notch_prof]


def base_flange(root, profiles, name):
    bfi = root.features.flangeFeatures.createBaseFlangeInput(profiles)
    # Centered にして、板の位置は sketch の平面オフセットだけで決める (片側押し出しだと向きが不定)
    bfi.orientation = adsk.fusion.FlangeOrientations.CenteredFlangeOrientation
    feat = root.features.flangeFeatures.add(bfi)
    if feat.bodies.count != 1:
        raise RuntimeError(f"{name}: Base Flange のボディ数が {feat.bodies.count}")
    body = feat.bodies.item(0)
    body.name = name
    return body


def build_plate(root, sk, name, notch):
    center = (J1_OPEN_KC_X, (Y_PLATE_BACK + Y_J1_END) / 2)
    base_flange(root, pick_profiles(sk, notch, center), name)


def build_frame(root, sk, name, notch):
    center = (J1_OPEN_KC_X, (Y_FRAME_BACK + Y_PLATE_BACK) / 2)
    body = base_flange(root, pick_profiles(sk, notch, center), name)
    edges = []
    total = 0.0
    for e in body.edges:
        pts = [e.startVertex.geometry, e.endVertex.geometry]
        if all(abs(p.y * 10 - Y_FRAME_BACK) < 1e-3 and abs(p.z * 10 - T) < 1e-3 for p in pts):
            edges.append(e)
            total += pts[0].distanceTo(pts[1]) * 10
    # 切り欠きの領域を合わせて作ったボディでは、奥の辺が 1 本にまとまるか分かれるかが Fusion 次第なので長さで確かめる
    expected = X_R - X_L - (2 * NOTCH_HALF if notch else 0)
    print(f"{name}: 奥の曲げ線 {len(edges)} 本, 長さの合計 = {total:.4f} mm (期待値 {expected:.4f} mm)")
    if abs(total - expected) > 1e-3:
        raise RuntimeError(f"{name}: 曲げ線の長さが違う")

    fi = root.features.flangeFeatures.createEdgeFlangeInput(
        edges, adsk.core.ValueInput.createByString("leg_len"))
    fi.angle = adsk.core.ValueInput.createByString("90 deg")
    fi.bendPositionType = adsk.fusion.BendPositionTypes.OutsideBendPositionType
    fi.isFlipped = LEG_FLIPPED
    root.features.flangeFeatures.add(fi)


def world_z_mm(local_y_mm, local_z_mm):
    # place_in_tilt_pose の変換と同じ式。Fusion 側で動かす前に脚の長さを決めるために使う
    return PIVOT_Z - local_y_mm * math.sin(TILT) + local_z_mm * math.cos(TILT)


def min_world_z_mm(body):
    zs = []
    for v in body.vertices:
        g = v.geometry
        zs.append(world_z_mm(g.y * 10, g.z * 10))
    return min(zs)


def solve_leg(design, root, body_name):
    param = design.userParameters.itemByName("leg_len")
    leg = P["leg_len"]
    param.expression = f"{leg:.6f} mm"
    for it in range(8):
        zmin = min_world_z_mm(find_body(root, body_name))
        print(f"脚の調整 {it}: leg_len = {leg:.4f} mm, 最下点 z = {zmin:.4f} mm")
        if abs(zmin) < 1e-3:
            return leg
        leg += zmin / math.cos(TILT)
        if not (0 < leg < 60):
            raise RuntimeError("脚の長さが範囲外。脚が下向きに出ていない可能性があるので LEG_FLIPPED を確認する")
        param.expression = f"{leg:.6f} mm"
    raise RuntimeError("脚の長さが収束しなかった")


def mirror_to_secondary(root, src_names):
    before = root.bRepBodies.count
    coll = adsk.core.ObjectCollection.create()
    for n in src_names:
        coll.add(find_body(root, n))
    mi = root.features.mirrorFeatures.createInput(coll, root.yZConstructionPlane)
    mi.isCombine = False
    root.features.mirrorFeatures.add(mi)
    if root.bRepBodies.count != before + len(src_names):
        raise RuntimeError("ミラーで増えたボディの数が想定と違う")

    for i in range(before, root.bRepBodies.count):
        body = root.bRepBodies.item(i)
        # 枠は脚が奥へ延びるので、局所 Y の最大値で板と区別する
        if body.boundingBox.maxPoint.y * 10 > Y_PLATE_BACK + 1:
            body.name = "secondary_frame"
        else:
            body.name = "secondary_switch_plate"


def place_in_tilt_pose(root, names):
    objs = adsk.core.ObjectCollection.create()
    for n in names:
        objs.add(find_body(root, n))
    m = adsk.core.Matrix3D.create()
    c = math.cos(TILT)
    s = math.sin(TILT)
    # 局所 (X, Y, Z) を (X, Y c + Z s, PIVOT_Z - Y s + Z c) へ写す。奥 (Y > 0) ほど低い
    m.setWithCoordinateSystem(
        adsk.core.Point3D.create(0, 0, PIVOT_Z / 10.0),
        adsk.core.Vector3D.create(1, 0, 0),
        adsk.core.Vector3D.create(0, c, -s),
        adsk.core.Vector3D.create(0, s, c),
    )
    mv = root.features.moveFeatures.createInput(objs, m)
    root.features.moveFeatures.add(mv)


def add_user_params(design):
    for name, comment in USER_PARAM_COMMENTS.items():
        if design.userParameters.itemByName(name) is not None:
            continue
        design.userParameters.add(
            name, adsk.core.ValueInput.createByString(f"{P[name]} mm"), "mm", comment)


def setup_sheet_rule(design, root):
    # ルールは Fusion の UI で作っておく (新規文書では API からデータ置き場を作れないため)
    rule = design.designSheetMetalRules.itemByName(SHEET_RULE_NAME)
    if rule is None:
        raise RuntimeError(f"板金ルール {SHEET_RULE_NAME} がない。UI で作ってから実行する")
    root.activeSheetMetalRule = rule
    print(f"板金ルール: 板厚 = {rule.thickness.value * 10:.3f} mm, 内側 R = {rule.bendRadius.value * 10:.3f} mm")
    return rule.thickness.value * 10


def get_or_create_doc(app):
    for d in app.documents:
        if d.name == DOC_NAME:
            d.activate()
            return d
    doc = app.documents.add(adsk.core.DocumentTypes.FusionDesignDocumentType)
    doc.name = DOC_NAME
    return doc


def run(_context: str):
    global T
    app = adsk.core.Application.get()
    doc = get_or_create_doc(app)
    design = adsk.fusion.Design.cast(doc.products.itemByProductType("DesignProductType"))
    root = design.rootComponent

    add_user_params(design)
    T = setup_sheet_rule(design, root)

    print(f"回転軸の高さ PIVOT_Z = {PIVOT_Z:.3f} mm, 傾き = {P['tilt_deg']} deg")

    plate_sk = build_plate_sketch(root)
    frame_sk = build_frame_sketch(root)

    build_frame(root, frame_sk, "src_frame_unnotched", notch=False)
    solve_leg(design, root, "src_frame_unnotched")
    build_plate(root, plate_sk, "src_switch_plate_unnotched", notch=False)

    build_plate(root, plate_sk, "primary_switch_plate", notch=True)
    build_frame(root, frame_sk, "primary_frame", notch=True)

    mirror_to_secondary(root, ["src_switch_plate_unnotched", "src_frame_unnotched"])

    for src in ["src_switch_plate_unnotched", "src_frame_unnotched"]:
        find_body(root, src).isLightBulbOn = False

    names = ["primary_switch_plate", "primary_frame", "secondary_switch_plate", "secondary_frame"]
    place_in_tilt_pose(root, names)

    for n in names:
        body = find_body(root, n)
        zs = [v.geometry.z * 10 for v in body.vertices]
        print(f"{n}: 最下点 z = {min(zs):.4f} mm, 最上点 z = {max(zs):.4f} mm")
    print(f"完了: 文書 {DOC_NAME} に 4 部品を作成した")
