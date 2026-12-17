# THODAR v2 - Central Wearable Electronics build. Adds/cuts; deletes nothing.
# All electronic parts are PROVISIONAL placeholders at K_W x real size (see inventory).
import adsk.core, adsk.fusion, math, traceback

OUT = r'C:\Users\User\Documents\THODAR_Wearable_v2\v2_wearable_log.txt'
L = []
TB = None
X = adsk.core.Vector3D.create(1, 0, 0)
Y = adsk.core.Vector3D.create(0, 1, 0)
Z = adsk.core.Vector3D.create(0, 0, 1)
CY, SEP = 15.0, 20.0
R_OUT, WALL = 33.47, 2.5
R_INT = R_OUT - WALL
FLOOR_Z, SPLIT_Z, TOP_Z = 31.5, 38.3, 40.1
PCB_Z0, PCB_Z1 = 34.0, 35.2
K_W = 1.5


def mm(v):
    return v / 10.0


def P(x, y, z):
    return adsk.core.Point3D.create(mm(x), mm(y), mm(z))


def box(x0, x1, y0, y1, z0, z1):
    obb = adsk.core.OrientedBoundingBox3D.create(P((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2), X, Y,
                                                mm(x1 - x0), mm(y1 - y0), mm(z1 - z0))
    return TB.createBox(obb)


def cylz(x, y, z0, z1, r):
    return TB.createCylinderOrCone(P(x, y, z0), mm(r), P(x, y, z1), mm(r))


def cyly(x, z, y0, y1, r):
    return TB.createCylinderOrCone(P(x, y0, z), mm(r), P(x, y1, z), mm(r))


def op(a, b, kind):
    t = {'u': adsk.fusion.BooleanTypes.UnionBooleanType, 'd': adsk.fusion.BooleanTypes.DifferenceBooleanType,
         'i': adsk.fusion.BooleanTypes.IntersectionBooleanType}[kind]
    TB.booleanOperation(a, b, t)
    return a


def stadium(r, z0, z1):
    b = box(-SEP, SEP, CY - r, CY + r, z0, z1)
    op(b, cylz(-SEP, CY, z0, z1, r), 'u')
    op(b, cylz(SEP, CY, z0, z1, r), 'u')
    return b


# ---------- appearances ----------
_LIB = None


def lib(app):
    global _LIB
    if _LIB is None:
        _LIB = []
        ls = app.materialLibraries
        for i in range(ls.count):
            try:
                aps = ls.item(i).appearances
                for j in range(aps.count):
                    _LIB.append((aps.item(j).name.lower(), aps.item(j)))
            except:
                pass
    return _LIB


def appearance(app, des, name, sets, rgb, rough=None, lum=None):
    a = des.appearances.itemByName(name)
    if a:
        return a
    src = None
    for keys in sets:
        for n, ap in lib(app):
            if all(k in n for k in keys):
                src = ap
                break
        if src:
            break
    if not src:
        L.append('no appearance for ' + name)
        return None
    a = des.appearances.addByCopy(src, name)
    props = a.appearanceProperties
    for i in range(props.count):
        p = props.item(i)
        pid = (p.id or '').lower()
        cp = adsk.core.ColorProperty.cast(p)
        if cp and 'reflect' not in pid and 'specular' not in pid and rgb:
            try:
                cp.value = adsk.core.Color.create(rgb[0], rgb[1], rgb[2], 255)
            except:
                pass
        fp = adsk.core.FloatProperty.cast(p)
        if fp:
            try:
                if rough is not None and pid == 'surface_roughness':
                    fp.value = rough
                if lum is not None and 'luminance' in pid and 'modifier' not in pid:
                    fp.value = lum
            except:
                pass
    return a


# ---------- component helpers ----------
def new_comp(parent_occ, name, items, occ_app=None):
    """items: [(bodyName, temp, appearance)]. Returns occurrence proxy in root context."""
    pc = parent_occ.component
    occ = pc.occurrences.addNewComponent(adsk.core.Matrix3D.create())
    c = occ.component
    c.name = name
    if items:
        bf = c.features.baseFeatures.add()
        bf.startEdit()
        for bn, t, ap in items:
            c.bRepBodies.add(t, bf)
        bf.finishEdit()
        for i, (bn, t, ap) in enumerate(items):
            b = bf.bodies.item(i)
            b.name = bn
            if ap:
                try:
                    b.appearance = ap
                except:
                    pass
    if occ_app:
        try:
            occ.appearance = occ_app
        except:
            pass
    return occ.createForAssemblyContext(parent_occ)


def cut(comp, body, tools, label):
    try:
        bf = comp.features.baseFeatures.add()
        bf.startEdit()
        for t in tools:
            comp.bRepBodies.add(t, bf)
        bf.finishEdit()
        coll = adsk.core.ObjectCollection.create()
        for i in range(bf.bodies.count):
            coll.add(bf.bodies.item(i))
        ci = comp.features.combineFeatures.createInput(body, coll)
        ci.operation = adsk.fusion.FeatureOperations.CutFeatureOperation
        ci.isKeepToolBodies = False
        comp.features.combineFeatures.add(ci)
        L.append('cut ok: ' + label)
        return True
    except:
        L.append('cut FAILED: %s %s' % (label, traceback.format_exc().splitlines()[-1]))
        return False


def fillet_all(comp, body, r, label):
    if not body:
        return
    try:
        coll = adsk.core.ObjectCollection.create()
        for e in body.edges:
            coll.add(e)
        fi = comp.features.filletFeatures.createInput()
        try:
            fi.edgeSetInputs.addConstantRadiusEdgeSet(coll, adsk.core.ValueInput.createByReal(mm(r)), True)
        except:
            fi.addConstantRadiusEdgeSet(coll, adsk.core.ValueInput.createByReal(mm(r)), True)
        comp.features.filletFeatures.add(fi)
    except:
        L.append('fillet skipped: ' + label)


def find_occ(comp, cname):
    for i in range(comp.occurrences.count):
        o = comp.occurrences.item(i)
        if o.component.name == cname:
            return o
    return None


def doc_param(des, name, expr, comment):
    try:
        if not des.userParameters.itemByName(name):
            des.userParameters.add(name, adsk.core.ValueInput.createByString(expr), expr.split()[-1] if ' ' in expr else '', comment)
    except:
        L.append('param failed ' + name)


def run(context):
    global TB
    app = adsk.core.Application.get()
    ui = app.userInterface
    try:
        TB = adsk.fusion.TemporaryBRepManager.get()
        des = adsk.fusion.Design.cast(app.activeProduct)
        root = des.rootComponent
        watch = find_occ(root, 'THODAR Watch')
        h_native = find_occ(watch.component, 'Watch Housing & Strap')
        h_occ = h_native.createForAssemblyContext(watch)
        hc = h_native.component
        hbody = hc.bRepBodies.item(0)
        L.append('housing body: %s' % hbody.name)

        # appearances
        A = {}
        A['alu'] = des.appearances.itemByName('THODAR Aluminium')
        A['pcb'] = appearance(app, des, 'V2 PCB Soldermask', [['plastic', 'glossy'], ['plastic']], (18, 92, 48), rough=0.2)
        A['ic'] = appearance(app, des, 'V2 IC Black', [['plastic', 'matte'], ['plastic']], (24, 24, 27))
        A['metal'] = appearance(app, des, 'V2 Connector Steel', [['steel', 'polished'], ['steel'], ['aluminum']], (205, 207, 210), rough=0.15)
        A['nylon'] = appearance(app, des, 'V2 Connector Nylon', [['plastic', 'matte'], ['plastic']], (228, 222, 205))
        A['batt'] = appearance(app, des, 'V2 LiPo Pouch', [['aluminum', 'satin'], ['aluminum'], ['metal']], (168, 178, 196), rough=0.35)
        A['black'] = appearance(app, des, 'V2 Black Polymer', [['plastic', 'matte'], ['plastic']], (30, 31, 34))
        A['brass'] = appearance(app, des, 'V2 Brass Standoff', [['brass'], ['bronze'], ['copper'], ['aluminum']], (190, 155, 80), rough=0.25)
        A['ceramic'] = appearance(app, des, 'V2 Ceramic Antenna', [['plastic', 'glossy'], ['plastic']], (238, 236, 228))
        A['clear'] = appearance(app, des, 'V2 Light Pipe Clear', [['plastic', 'clear'], ['acrylic'], ['polycarbonate'], ['glass']], (235, 245, 240))
        A['green'] = des.appearances.itemByName('THODAR UI Green Glow')
        A['panel'] = appearance(app, des, 'V2 Display Panel', [['glossy', 'black'], ['plastic', 'glossy'], ['plastic']], (10, 12, 16), rough=0.05)

        # ---------- 1. enclosure cavity + openings (in the existing housing body) ----------
        tools = [stadium(R_INT, FLOOR_Z, SPLIT_Z)]
        # USB-C opening, power-button opening, status-LED light-pipe hole on the -Y flat wall
        tools.append(box(1.8, 16.2, -19.6, -15.0, 32.0, 37.4))
        tools.append(box(-17.6, -10.4, -19.6, -15.0, 34.9, 37.9))
        tools.append(cyly(-5.0, 35.7, -19.6, -15.0, 1.3))
        cut(hc, hbody, tools, 'enclosure cavity + openings')

        # ---------- 2. split into Enclosure Base and removable Top Cover ----------
        top_body = None
        try:
            cpi = hc.constructionPlanes.createInput()
            cpi.setByOffset(hc.xYConstructionPlane, adsk.core.ValueInput.createByReal(mm(SPLIT_Z)))
            pl = hc.constructionPlanes.add(cpi)
            pl.name = 'Cover Split Plane'
            pl.isLightBulbOn = False
            si = hc.features.splitBodyFeatures.createInput(hbody, pl, True)
            hc.features.splitBodyFeatures.add(si)
            for b in hc.bRepBodies:
                if b.boundingBox.minPoint.z > mm(SPLIT_Z - 0.05):
                    top_body = b
            L.append('split ok, bodies now %d' % hc.bRepBodies.count)
        except:
            L.append('split FAILED ' + traceback.format_exc().splitlines()[-1])
        cover_occ = new_comp(watch, 'Top Cover', [])
        if top_body:
            top_body.name = 'Top Cover'
            moved = top_body.moveToComponent(cover_occ)
            cover_body = cover_occ.component.bRepBodies.item(0)
            for b in hc.bRepBodies:
                b.name = 'Enclosure Base'
            # display panel recess in the cover
            cut(cover_occ.component, cover_body, [stadium(POD_SCREEN_R() - 0.7, 39.55, 40.3)], 'display recess')

        # ---------- 3. structural parts ----------
        sup = []
        for (x, y) in [(-32, -4), (-32, 34), (8, -4), (8, 36)]:
            sup.append(('Standoff', cylz(x, y, FLOOR_Z, PCB_Z0, 1.5), A['brass']))
        new_comp(watch, 'PCB Mounting Supports', sup)

        frame = box(12.5, 45.5, -1.5, 31.5, FLOOR_Z, 34.5)
        op(frame, box(13.5, 44.5, -0.5, 30.5, FLOOR_Z - 1, 35.5), 'd')
        new_comp(watch, 'Battery Compartment', [('Battery Compartment Frame', frame, A['black'])])

        cell = box(14, 44, 0, 30, FLOOR_Z, FLOOR_Z + 3.5 * K_W)
        leads = box(11.0, 14.0, 15.2, 18.2, 35.25, 35.6)
        new_comp(watch, 'Battery', [('LiPo Cell (provisional)', cell, A['batt']), ('Battery Leads', leads, A['nylon'])])

        # ---------- 4. main PCB sub-assembly ----------
        pcb_asm = new_comp(watch, 'Main PCB', [])
        board = box(-39.5, 12.0, -12.0, 40.5, PCB_Z0, PCB_Z1)
        op(board, stadium(R_INT - 1.0, PCB_Z0 - 1, PCB_Z1 + 1), 'i')
        op(board, box(1.8, 16.2, -13.0, -7.5, PCB_Z0 - 1, PCB_Z1 + 1), 'd')
        new_comp(pcb_asm, 'Main PCB Board', [('Main PCB', board, A['pcb'])])
        z = PCB_Z1

        def ic(cx, cy, lx, ly, h):
            return box(cx - lx / 2, cx + lx / 2, cy - ly / 2, cy + ly / 2, z, z + h)

        new_comp(pcb_asm, 'Microcontroller nRF52840', [('nRF52840 (aQFN73, provisional)', ic(-14, 24, 10.5, 10.5, 1.3), A['ic'])])
        new_comp(pcb_asm, 'Optical AFE Interface', [('SPI Bus Buffer (provisional)', ic(-2, 33, 4.5, 4.5, 1.2), A['ic'])])
        new_comp(pcb_asm, 'Voltage Regulator', [('Buck Regulator (provisional)', ic(-28, 6, 4.35, 2.4, 1.65), A['ic'])])
        new_comp(pcb_asm, 'Charging Circuit', [('Li-Po Charger IC (provisional)', ic(-34, 14, 4.35, 2.4, 1.65), A['ic'])])
        new_comp(pcb_asm, 'Battery Protection Circuit', [('Protection IC (provisional)', ic(6, 6, 4.35, 2.4, 1.65), A['ic']),
                                                          ('Dual MOSFET (provisional)', ic(6, -0.5, 4.5, 6.6, 1.65), A['ic'])])
        new_comp(pcb_asm, 'BLE Antenna', [('Chip Antenna (provisional)', ic(-30, 34, 4.8, 2.4, 1.65), A['ceramic'])])
        new_comp(pcb_asm, 'Battery Connector', [('2-pin Battery Connector (provisional)', ic(8, 18, 6.0, 6.4, 2.25), A['nylon'])])
        usb = box(2.3, 15.7, -18.4, -8.0, 32.15, 37.05)
        new_comp(pcb_asm, 'USB-C Connector', [('USB-C Receptacle (provisional)', usb, A['metal'])])
        sw = box(-17.5, -10.5, -12.0, -8.5, z, z + 2.2)
        op(sw, box(-15.2, -12.8, -15.6, -11.9, 35.7, 36.9), 'u')
        new_comp(pcb_asm, 'Power Button Switch', [('Side Tactile Switch (provisional)', sw, A['metal'])])
        new_comp(pcb_asm, 'Status LED', [('Side-view LED (provisional)', box(-6.0, -4.0, -12.0, -10.8, z, z + 1.0), A['green'])])
        new_comp(pcb_asm, 'Ring Cable Receptacle', [('4-Ring Receptacle (provisional)', box(-11.5, 11.5, 40.5, 45.45, 32.3, 37.7), A['nylon'])])

        # ---------- 5. user-interface parts through the enclosure ----------
        cap = box(-17.0, -11.0, -19.3, -15.6, 35.2, 37.6)
        bocc = new_comp(watch, 'Power Button', [('Power Button Cap', cap, A['alu'])])
        fillet_all(bocc.component, bocc.component.bRepBodies.item(0), 0.6, 'button cap')
        new_comp(watch, 'Status LED Light Pipe', [('Light Pipe', cyly(-5.0, 35.7, -18.9, -12.05, 1.2), A['clear'])])
        new_comp(watch, 'Display Panel', [('Display Panel (provisional)', stadium(POD_SCREEN_R() - 0.8, 39.6, 40.08), A['panel'])])

        # ---------- 6. documented dimensions as user parameters ----------
        doc_param(des, 'v2_k_wearable', '1.5', 'Provisional placeholder scale for wearable electronics (x real size)')
        doc_param(des, 'v2_enc_wall', '2.5 mm', 'Enclosure side wall')
        doc_param(des, 'v2_enc_floor', '1.5 mm', 'Enclosure floor')
        doc_param(des, 'v2_cover_split_z', '38.3 mm', 'Top cover split height')
        doc_param(des, 'v2_pcb_t', '1.2 mm', 'Main PCB thickness (0.8 mm real x1.5)')
        doc_param(des, 'v2_standoff_h', '2.5 mm', 'PCB standoff height')
        app.activeViewport.refresh()
    except:
        L.append(traceback.format_exc())
    with open(OUT, 'w') as f:
        f.write('\n'.join(L))
    print(L[-6:])


def POD_SCREEN_R():
    return R_OUT - 4.8
