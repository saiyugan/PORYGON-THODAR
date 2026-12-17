# THODAR v2 - Labelled Exploded View toggle.
# Run once  -> parts move to their exploded positions (3 groups) and labels + leader lines appear.
# Run again -> parts return to their stored assembled positions and labels are removed.
# Touches only occurrence positions and temporary on-screen graphics; never deletes design data.
import adsk.core, adsk.fusion, json, math, traceback

ATTR_GROUP, ATTR_NAME = 'THODAR_v2', 'explode_state'
CG_ID = 'THODAR_EXPLODE_LABELS'
RING_SPEC = [(-66.0, 196.0), (-22.0, 220.0), (22.0, 214.0), (66.0, 192.0)]
TXT_H = 6.0            # label text height (mm)
HDR_H = 8.0            # group header text height (mm)
ROW = 1.85 * TXT_H     # minimum label pitch
G1_SHIFT = (-170.0, 0.0, 0.0)
G2_SHIFT = (0.0, 0.0, 130.0)
G3_SHIFT = (230.0, 0.0, 0.0)
VIEW_DIR = (0.0, 0.958, -0.287)      # presentation camera direction (looking +Y, slightly down)
BILLBOARD = True
COL = {1: (90, 200, 255), 2: (255, 170, 60), 3: (130, 230, 120)}

# ring-local exploded offsets: (radial X', axial Z')   (+X' = towards the LED cavity / up)
RING_OFF = {
    'Outer Ring Housing': (0, 0),
    'Sensor PCB (Flex)': (-50, 0),
    'Red LED 660 nm': (-62, 0),
    'Infrared LED 880-940 nm': (-62, 0),
    'Photodiode': (-62, 0),
    'Optical Isolation Barrier': (-72, 0),
    'Sensor Retaining Frame': (-82, 0),
    'Inner Optical Window': (-98, 0),
    'Window Retaining Lip A': (-136, 0),
    'Window Retaining Lip B': (-174, 0),
    'Module PCB': (14, 0),
    'Module Receptacle': (14, 0),
    'Optical AFE MAX86141': (21, 0),
    'Sensor Module Housing': (30, 0),
    'Cable Strain Relief': (0, -16),
}
# wearable offsets (world, mm) before the group shift
WEAR_OFF = {
    'Enclosure Base (with Strap)': (0, 0, 0),
    'PCB Mounting Supports': (0, 0, 14),
    'Battery Compartment': (0, 0, 26),
    'Battery': (0, 0, 38),
    'Main PCB Board': (0, 0, 54),
    'Power Button': (0, -22, 0),
    'Status LED Light Pipe': (0, -34, 0),
}
# every PCB-mounted part gets its own level so each leader runs almost horizontally to its label
PCB_PARTS = ['Ring Cable Receptacle', 'USB-C Connector', 'Power Button Switch', 'Status LED', 'Battery Connector',
             'Battery Protection Circuit', 'Charging Circuit', 'Voltage Regulator', 'BLE Antenna',
             'Optical AFE Interface', 'Microcontroller nRF52840']
for _k, _n in enumerate(PCB_PARTS):
    WEAR_OFF[_n] = (0, 0, 68 + 12 * _k)
_top = 68 + 12 * len(PCB_PARTS)
WEAR_OFF['Top Cover'] = (0, 0, _top + 8)
WEAR_OFF['Display Panel'] = (0, 0, _top + 22)
WEAR_OFF['Display Cover Glass'] = (0, 0, _top + 34)
WEAR_OFF['Display UI Graphics'] = (0, 0, _top + 46)
CABLE_COMPS = ('Flexible Cables', 'Ring-side Connectors', 'Cable Retention Clip', 'Wearable-side Connector')


def mm(v):
    return v / 10.0


def vec(t):
    return adsk.core.Vector3D.create(*t)


def ring_frame(n):
    rx, ry = RING_SPEC[n - 1]
    F = adsk.core.Vector3D.create(0.10 * rx / 60.0, 1.0, -0.06)
    F.normalize()
    U = adsk.core.Vector3D.create(-F.x * F.z, -F.y * F.z, 1 - F.z * F.z)
    U.normalize()
    return F, U


def classify(occ):
    """Returns (group, offset_mm_tuple, label_text, ring_no) or None."""
    name = occ.component.name
    if occ.bRepBodies.count == 0:
        return None
    if ' - R0' in name:
        base, tag = name.rsplit(' - R0', 1)
        n = int(tag[0])
        if base not in RING_OFF:
            return None
        F, U = ring_frame(n)
        ox, oz = RING_OFF[base]
        spread = (n - 2.5) * 20.0
        off = (U.x * ox + F.x * oz + G1_SHIFT[0] + spread, U.y * ox + F.y * oz + G1_SHIFT[1],
               U.z * ox + F.z * oz + G1_SHIFT[2])
        return (1, off, name, n)
    if name in CABLE_COMPS:
        return (2, G2_SHIFT, name, 0)
    if name in WEAR_OFF:
        o = WEAR_OFF[name]
        return (3, (o[0] + G3_SHIFT[0], o[1] + G3_SHIFT[1], o[2] + G3_SHIFT[2]), name, 0)
    return None


def run(context):
    app = adsk.core.Application.get()
    ui = app.userInterface
    try:
        des = adsk.fusion.Design.cast(app.activeProduct)
        root = des.rootComponent
        attr = des.attributes.itemByName(ATTR_GROUP, ATTR_NAME)
        if attr:
            collapse(des, root, attr)
            ui.messageBox('Exploded view OFF - all components returned to their assembled positions.')
        else:
            explode(app, des, root)
    except:
        ui.messageBox('Exploded view failed:\n' + traceback.format_exc())


def clear_labels(root):
    g = root.customGraphicsGroups
    for i in range(g.count - 1, -1, -1):
        try:
            if g.item(i).id == CG_ID:
                g.item(i).deleteMe()
        except:
            pass


def collapse(des, root, attr):
    state = json.loads(attr.value)
    occs = dict((o.fullPathName, o) for o in root.allOccurrences)
    for path, arr in state.items():
        o = occs.get(path)
        if o:
            m = adsk.core.Matrix3D.create()
            m.setWithArray(arr)
            o.transform2 = m
    attr.deleteMe()          # only the toggle's own bookkeeping attribute
    clear_labels(root)
    adsk.core.Application.get().activeViewport.refresh()


def explode(app, des, root):
    items = []
    state = {}
    for o in root.allOccurrences:
        c = classify(o)
        if not c:
            continue
        m = o.transform2
        state[o.fullPathName] = list(m.asArray())
        g, off, label, n = c
        t = m.translation
        t.add(vec((mm(off[0]), mm(off[1]), mm(off[2]))))
        m.translation = t
        o.transform2 = m
        items.append((g, o, label, n))
    des.attributes.add(ATTR_GROUP, ATTR_NAME, json.dumps(state))
    clear_labels(root)
    draw_labels(app, root, items)


def draw_labels(app, root, items):
    d = vec(VIEW_DIR)
    d.normalize()
    u = adsk.core.Vector3D.create(0, 0, 1)
    u.subtract(adsk.core.Vector3D.create(d.x * d.z, d.y * d.z, d.z * d.z))
    u.normalize()
    r = d.crossProduct(u)
    r.normalize()

    def scr(p):   # world (cm) -> screen-plane coords (mm)
        return ((p.x * r.x + p.y * r.y + p.z * r.z) * 10, (p.x * u.x + p.y * u.y + p.z * u.z) * 10)

    def world(sx, sy):
        return adsk.core.Point3D.create(mm(r.x * sx + u.x * sy), mm(r.y * sx + u.y * sy), mm(r.z * sx + u.z * sy))

    def bbox(occs):
        xs, ys = [], []
        for o in occs:
            b = o.boundingBox
            for x in (b.minPoint.x, b.maxPoint.x):
                for y in (b.minPoint.y, b.maxPoint.y):
                    for z in (b.minPoint.z, b.maxPoint.z):
                        sx, sy = scr(adsk.core.Point3D.create(x, y, z))
                        xs.append(sx)
                        ys.append(sy)
        return min(xs), max(xs), min(ys), max(ys)

    def anchor(o):
        b = o.boundingBox
        return adsk.core.Point3D.create((b.minPoint.x + b.maxPoint.x) / 2, (b.minPoint.y + b.maxPoint.y) / 2,
                                        (b.minPoint.z + b.maxPoint.z) / 2)

    cg = root.customGraphicsGroups.add()
    cg.id = CG_ID

    def color(rgb):
        return adsk.fusion.CustomGraphicsSolidColorEffect.create(adsk.core.Color.create(rgb[0], rgb[1], rgb[2], 255))

    white = color((245, 245, 245))

    def text(s, sx, sy, h, align, rgb=None):
        m = adsk.core.Matrix3D.create()
        t = cg.addText(s, 'Arial', mm(h), m)
        try:
            w = t.width * 10
        except:
            w = len(s) * h * 0.6
        x0 = sx - w if align == 'right' else (sx - w / 2 if align == 'center' else sx)
        p = world(x0, sy)
        m.setWithCoordinateSystem(p, r, u, adsk.core.Vector3D.create(-d.x, -d.y, -d.z))
        t.transform = m
        if BILLBOARD:
            try:
                bb = adsk.fusion.CustomGraphicsBillBoard.create(p)
                bb.billBoardStyle = adsk.fusion.CustomGraphicsBillBoardStyles.ScreenBillBoardStyle
                t.billBoarding = bb
            except:
                pass
        t.color = color(rgb) if rgb else white
        try:
            t.depthPriority = 2
        except:
            pass
        return w

    def leader(p0, sx, sy, rgb):
        p1 = world(sx, sy)
        coords = adsk.fusion.CustomGraphicsCoordinates.create([p0.x, p0.y, p0.z, p1.x, p1.y, p1.z])
        ln = cg.addLines(coords, [], False)
        ln.color = color(rgb)
        try:
            ln.weight = 1.5
            ln.depthPriority = 2
        except:
            pass

    g1 = [it for it in items if it[0] == 1]
    g2 = [it for it in items if it[0] == 2]
    g3 = [it for it in items if it[0] == 3]
    b1, b2, b3 = bbox([i[1] for i in g1]), bbox([i[1] for i in g2]), bbox([i[1] for i in g3])

    # ---- GROUP 1: Ring 01 parts in a left column; R02-R04 assemblies labelled above their rings ----
    r1 = [it for it in g1 if it[3] == 1]
    col_x = b1[0] - 18.0
    rows = sorted([(scr(anchor(o))[1], scr(anchor(o)), anchor(o), lab) for g, o, lab, n in r1],
                  key=lambda t: (-round(t[0] / 4.0), t[1][0]))
    y_prev = 1e9
    top1 = None
    for sy_a, (sx_a, _), pw, lab in rows:
        y = min(sy_a - TXT_H * 0.35, y_prev - ROW)
        y_prev = y
        top1 = y if top1 is None else max(top1, y)
        text(lab, col_x, y, TXT_H, 'right')
        leader(pw, col_x + 2.0, y + TXT_H * 0.35, COL[1])
    text('GROUP 1: RING SENSOR ASSEMBLY', col_x, (top1 or 0) + 2.2 * HDR_H, HDR_H, 'right', COL[1])
    text('(Ring Sensor Assembly 01 shown component by component)', col_x, (top1 or 0) + 1.2 * HDR_H, TXT_H * 0.8, 'right', COL[1])

    housings = []
    for g, o, lab, n in g1:
        if n > 1 and lab.startswith('Sensor Module Housing'):
            housings.append((n, o))
    housings.sort(key=lambda t: -scr(anchor(t[1]))[0])
    tops = [scr(anchor(o))[1] for n, o in housings]
    base_y = (max(tops) if tops else 0) + 16.0
    for k, (n, o) in enumerate(housings):
        a = anchor(o)
        sx_a, sy_a = scr(a)
        y = base_y + k * ROW
        text('Ring Sensor Assembly %02d' % n, sx_a + 2.0, y, TXT_H, 'left')
        leader(a, sx_a, y - 1.0, COL[1])

    # ---- GROUP 2: cable parts in a column to the right of the lifted cable group ----
    c_items = sorted([(scr(anchor(o)), anchor(o), lab) for g, o, lab, n in g2],
                     key=lambda t: (-round(t[0][1] / 4.0), -t[0][0]))
    col2 = b2[1] + 18.0
    mid = (b2[2] + b2[3]) / 2.0
    nC = len(c_items)
    for k, ((sx_a, sy_a), a, lab) in enumerate(c_items):
        y = mid + ((nC - 1) / 2.0 - k) * ROW
        text(lab, col2, y, TXT_H, 'left')
        leader(a, col2 - 2.0, y + TXT_H * 0.35, COL[2])
    text('GROUP 2: CABLE & INTERCONNECTION ASSEMBLY', (b2[0] + b2[1]) / 2, b2[3] + 14.0, HDR_H, 'center', COL[2])

    # ---- GROUP 3: wearable parts in a right column ----
    col3 = b3[1] + 18.0
    rows = sorted([(scr(anchor(o))[1], anchor(o), lab, scr(anchor(o))[0]) for g, o, lab, n in g3],
                  key=lambda t: (-round(t[0] / 4.0), -t[3]))
    y_prev = 1e9
    top3 = None
    for sy_a, pw, lab, _sx in rows:
        y = min(sy_a - TXT_H * 0.35, y_prev - ROW)
        y_prev = y
        top3 = y if top3 is None else max(top3, y)
        text(lab, col3, y, TXT_H, 'left')
        leader(pw, col3 - 2.0, y + TXT_H * 0.35, COL[3])
    text('GROUP 3: CENTRAL WEARABLE ELECTRONICS ASSEMBLY', col3, (top3 or 0) + 2.2 * HDR_H, HDR_H, 'left', COL[3])

    # presentation camera
    vp = app.activeViewport
    cam = vp.camera
    cam.cameraType = adsk.core.CameraTypes.OrthographicCameraType
    tgt = adsk.core.Point3D.create(0, mm(120), mm(40))
    cam.target = tgt
    cam.eye = adsk.core.Point3D.create(tgt.x - d.x * 300, tgt.y - d.y * 300, tgt.z - d.z * 300)
    cam.upVector = u
    cam.isFitView = True
    vp.camera = cam
    vp.refresh()
