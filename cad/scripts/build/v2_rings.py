# THODAR v2 - Ring Sensor internals + cable assembly parts. Adds/cuts; deletes nothing.
# Geometry is built in each ring's LOCAL frame: +X' = towards LED cavity (up), Z' = finger axis, Y' = Z' x X'.
import adsk.core, adsk.fusion, math, traceback

OUT = r'C:\Users\User\Documents\THODAR_Wearable_v2\v2_rings_log.txt'
L = []
TB = None
RING_SPEC = [(-66.0, 196.0), (-22.0, 220.0), (22.0, 214.0), (66.0, 192.0)]
ZC = 7.0
# ring-local dimensions (mm) - from ring_concept x 2.4286
R_IN, R_OUT = 17.0, 20.643
UF = 19.186            # LED cavity floor (radial)
HC2 = 1.894            # cavity half height (axial)
PCB_T = 0.262
G_O, G_I, G_Z = 16.927, 16.198, 2.865   # optical window outer/inner radius, half length
GAP_G = 43.78          # window gap angle (deg), centred on -X'
MX = 22.243            # sensor module centre (radial)


def mm(v):
    return v / 10.0


def P(x, y, z):
    return adsk.core.Point3D.create(mm(x), mm(y), mm(z))


def V(x, y, z):
    v = adsk.core.Vector3D.create(x, y, z)
    v.normalize()
    return v


def op(a, b, kind):
    t = {'u': adsk.fusion.BooleanTypes.UnionBooleanType, 'd': adsk.fusion.BooleanTypes.DifferenceBooleanType,
         'i': adsk.fusion.BooleanTypes.IntersectionBooleanType}[kind]
    TB.booleanOperation(a, b, t)
    return a


def obox(cx, cy, cz, ld, wd, l, w, h):
    return TB.createBox(adsk.core.OrientedBoundingBox3D.create(P(cx, cy, cz), ld, wd, mm(l), mm(w), mm(h)))


def lbox(x0, x1, y0, y1, z0, z1):
    return obox((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2, V(1, 0, 0), V(0, 1, 0), x1 - x0, y1 - y0, z1 - z0)


def cyl(p0, p1, r):
    return TB.createCylinderOrCone(P(*p0), mm(r), P(*p1), mm(r))


def annulus(r0, r1, z0, z1):
    a = cyl((0, 0, z0), (0, 0, z1), r1)
    if r0 > 0:
        op(a, cyl((0, 0, z0 - 1), (0, 0, z1 + 1), r0), 'd')
    return a


def halfspace(a_deg, keep_ge=True):
    a = math.radians(a_deg)
    if keep_ge:
        n = V(-math.sin(a), math.cos(a), 0)
    else:
        n = V(math.sin(a), -math.cos(a), 0)
    d = V(math.cos(a), math.sin(a), 0)
    return obox(n.x * 60, n.y * 60, 0, n, d, 120, 240, 120)


def sector(r0, r1, z0, z1, a0, a1):
    s = annulus(r0, r1, z0, z1)
    op(s, halfspace(a0, True), 'i')
    op(s, halfspace(a1, False), 'i')
    return s


def rbox(theta, r0, r1, tang, z0, z1):
    t = math.radians(theta)
    rc = (r0 + r1) / 2
    return obox(rc * math.cos(t), rc * math.sin(t), (z0 + z1) / 2, V(math.cos(t), math.sin(t), 0),
                V(-math.sin(t), math.cos(t), 0), r1 - r0, tang, z1 - z0)


def gap_box(h_extra=1.0):
    g = math.radians(GAP_G) / 2
    sa = G_I * math.cos(g) - 1.214
    sb = R_IN + 1.214
    return obox(-(sa + sb) / 2, 0, 0, V(-1, 0, 0), V(0, 1, 0), sb - sa, 2 * R_IN * math.sin(g), 2 * G_Z + 2 * h_extra)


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


def appearance(app, des, name, sets, rgb, rough=None):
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
        L.append('no appearance ' + name)
        return None
    a = des.appearances.addByCopy(src, name)
    props = a.appearanceProperties
    for i in range(props.count):
        p = props.item(i)
        pid = (p.id or '').lower()
        cp = adsk.core.ColorProperty.cast(p)
        if cp and 'reflect' not in pid and 'specular' not in pid:
            try:
                cp.value = adsk.core.Color.create(rgb[0], rgb[1], rgb[2], 255)
            except:
                pass
        fp = adsk.core.FloatProperty.cast(p)
        if fp and rough is not None and pid == 'surface_roughness':
            try:
                fp.value = rough
            except:
                pass
    return a


# ---------- component helpers ----------
def find_occ(comp, cname):
    for i in range(comp.occurrences.count):
        o = comp.occurrences.item(i)
        if o.component.name == cname:
            return o
    return None


def new_comp(parent_comp, parent_occ, name, items):
    occ = parent_comp.occurrences.addNewComponent(adsk.core.Matrix3D.create())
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
    return occ.createForAssemblyContext(parent_occ) if parent_occ else occ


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
        return True
    except:
        L.append('cut FAILED %s: %s' % (label, traceback.format_exc().splitlines()[-1]))
        return False


def fillet_all(comp, body, r, label):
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
        L.append('fillet skipped ' + label)


def run(context):
    global TB
    app = adsk.core.Application.get()
    try:
        TB = adsk.fusion.TemporaryBRepManager.get()
        des = adsk.fusion.Design.cast(app.activeProduct)
        root = des.rootComponent
        A = {
            'flex': appearance(app, des, 'V2 Flex PCB Polyimide', [['plastic', 'glossy'], ['plastic']], (196, 122, 32), 0.25),
            'pcb': des.appearances.itemByName('V2 PCB Soldermask'),
            'ic': des.appearances.itemByName('V2 IC Black'),
            'pd': appearance(app, des, 'V2 Photodiode Silicon', [['plastic', 'glossy'], ['plastic']], (52, 58, 84), 0.1),
            'pda': appearance(app, des, 'V2 Photodiode Active Area', [['glass'], ['plastic', 'glossy']], (40, 70, 160), 0.02),
            'black': des.appearances.itemByName('V2 Black Polymer'),
            'ti': des.appearances.itemByName('THODAR Titanium'),
            'nylon': des.appearances.itemByName('V2 Connector Nylon'),
            'metal': des.appearances.itemByName('V2 Connector Steel'),
            'white': des.appearances.itemByName('THODAR White Gloss'),
        }
        cable_asm = new_comp(root, None, 'Cable Assembly', [])
        ring_plugs = []
        for i, (rx, ry) in enumerate(RING_SPEC):
            n = i + 1
            F = V(0.10 * rx / 60.0, 1.0, -0.06)
            U = adsk.core.Vector3D.create(-F.x * F.z, -F.y * F.z, 1 - F.z * F.z)
            U.normalize()
            Yv = F.crossProduct(U)
            Yv.normalize()
            M = adsk.core.Matrix3D.create()
            M.setToAlignCoordinateSystems(adsk.core.Point3D.create(0, 0, 0), V(1, 0, 0), V(0, 1, 0), V(0, 0, 1),
                                          P(rx, ry, ZC), U, Yv, F)

            def W(t):
                TB.transform(t, M)
                return t

            ring_occ = find_occ(root, 'Ring %d' % n)
            rc = ring_occ.component
            band_occ = find_occ(rc, 'Ring %d Band' % n)
            band = band_occ.component.bRepBodies.item(0)
            mod_occ = find_occ(rc, 'Ring %d Sensor Module' % n)
            mc = mod_occ.component
            shell = mc.bRepBodies.itemByName('Module Shell')
            boot = mc.bRepBodies.itemByName('Ring %d Cable Boot' % n)

            # --- housing cuts: photodiode pocket + cable channel ---
            cut(band_occ.component, band, [W(sector(16.4, UF, -HC2, HC2, 12.0, 40.0)),
                                           W(cyl((18.9, -3.95, 0), (21.0, -3.95, 0), 0.45))], 'ring %d pocket' % n)
            # --- sensor module: hollow interior, cable entry hole, channel; boot sleeve bore ---
            if shell:
                cut(mc, shell, [W(lbox(21.49, 24.44, -5.2, 5.2, -6.7, 6.7)),
                                W(cyl((21.7, 0, -8.0), (21.7, 0, -6.4), 1.9)),
                                W(cyl((20.4, -3.95, 0), (21.8, -3.95, 0), 0.45))], 'ring %d module' % n)
            if boot:
                cut(mc, boot, [W(cyl((21.7, 0, -14.5), (21.7, 0, -6.0), 1.85))], 'ring %d boot bore' % n)

            # --- optical stack ---
            pdsec = sector(18.924, UF, -1.515, 1.515, 11.0, 39.5)
            tail = lbox(19.18, 21.6, -4.15, -3.75, -0.25, 0.25)
            op(tail, lbox(18.924, 19.18, -4.15, -3.485, -0.25, 0.25), 'u')
            led_board_occ = find_occ(rc, 'Ring %d LED Board' % n)
            # add the PD section + flex tail into the existing Sensor PCB component
            lc = led_board_occ.component
            bf = lc.features.baseFeatures.add()
            bf.startEdit()
            lc.bRepBodies.add(W(pdsec), bf)
            lc.bRepBodies.add(W(tail), bf)
            bf.finishEdit()
            bf.bodies.item(0).name = 'Flex PCB - Photodiode Section'
            bf.bodies.item(1).name = 'Flex PCB - Cable Tail'
            for b in lc.bRepBodies:
                try:
                    b.appearance = A['flex']
                except:
                    pass
            ob = lc.bRepBodies.itemByName('LED Board')
            if ob:
                ob.name = 'Flex PCB - LED Section'

            pd = rbox(30.5, 17.58, 18.82, 3.89, -1.46, 1.46)
            pda = rbox(30.5, 17.52, 17.58, 2.6, -1.0, 1.0)
            new_comp(rc, ring_occ, 'Ring %d Photodiode' % n, [('Si Photodiode (provisional)', W(pd), A['pd']),
                                                               ('PD Active Area', W(pda), A['pda'])])
            barrier = sector(16.96, 18.92, -1.88, 1.88, 15.5, 20.5)
            new_comp(rc, ring_occ, 'Ring %d Optical Isolation Barrier' % n, [('Opaque Barrier Wall', W(barrier), A['black'])])

            mouth = lbox(15.25, UF, -4.25, 4.25, -HC2, HC2)
            op(mouth, sector(16.4, UF, -HC2, HC2, 12.0, 40.0), 'u')
            op(mouth, annulus(17.02, 17.42, -3, 3), 'i')
            inner = lbox(15.25, UF, -3.65, 3.65, -1.294, 1.294)
            op(inner, sector(16.4, UF, -1.294, 1.294, 13.5, 38.0), 'u')
            op(mouth, inner, 'd')
            op(mouth, sector(16.9, 18.95, -1.9, 1.9, 15.4, 20.6), 'd')
            new_comp(rc, ring_occ, 'Ring %d Sensor Retaining Frame' % n, [('Retaining Frame', W(mouth), A['black'])])

            for tag, sgn in (('A', 1), ('B', -1)):
                z0, z1 = (2.515, 3.315) if sgn > 0 else (-3.315, -2.515)
                lip = annulus(15.898, 17.0, z0, z1)
                gs = annulus(16.19, 16.935, -G_Z - 0.001, G_Z + 0.001)
                op(lip, gs, 'd')
                op(lip, gap_box(), 'd')
                new_comp(rc, ring_occ, 'Ring %d Window Retaining Lip %s' % (n, tag), [('Window Lip ' + tag, W(lip), A['ti'])])

            # --- module electronics ---
            new_comp(rc, ring_occ, 'Ring %d Module PCB' % n, [('Module PCB', W(lbox(21.6, 22.2, -4.8, 4.8, -1.9, 6.2)), A['pcb'])])
            new_comp(rc, ring_occ, 'Ring %d Optical AFE' % n, [('MAX86141-class AFE (provisional)', W(lbox(22.2, 23.76, -2.55, 2.55, 0.2, 5.06)), A['ic'])])
            new_comp(rc, ring_occ, 'Ring %d Module Receptacle' % n, [('Board-to-Wire Receptacle (provisional)', W(lbox(21.6, 23.6, -2.6, 2.6, -4.2, -1.9)), A['nylon'])])
            plug = lbox(21.8, 23.4, -2.0, 2.0, -6.6, -4.2)
            op(plug, cyl((21.7, 0, -11.5), (21.7, 0, -6.55), 1.8), 'u')
            ring_plugs.append(('Ring-side Connector %d' % n, W(plug), A['nylon']))

            # strain relief boot -> its own component
            if boot:
                sr = new_comp(rc, ring_occ, 'Ring %d Cable Strain Relief' % n, [])
                boot.moveToComponent(sr)

        # ---------- cable assembly parts ----------
        new_comp(cable_asm.component, cable_asm, 'Ring-side Connectors', ring_plugs)
        clip = lbox(-11.5, 11.5, 69.0, 71.5, 32.2, 38.0)
        op(clip, lbox(-10.0, 10.0, 68.0, 72.5, 32.9, 37.3), 'd')
        cocc = new_comp(cable_asm.component, cable_asm, 'Cable Retention Clip', [('Bundling Clip', clip, A['black'])])
        # sleeve bores in the wearable-side strain relief so cables pass through it
        watch = find_occ(root, 'THODAR Watch')
        pc_occ = find_occ(watch.component, 'Port Connector')
        if pc_occ:
            pcc = pc_occ.component
            sr = pcc.bRepBodies.itemByName('Cable Strain Relief')
            if sr:
                cut(pcc, sr, [cyl((x, 60.0, 35.0), (x, 64.6, 35.0), 2.0) for x in (-6.75, -2.25, 2.25, 6.75)], 'wearable relief bores')
        L.append('rings done')
        app.activeViewport.refresh()
    except:
        L.append(traceback.format_exc())
    with open(OUT, 'w') as f:
        f.write('\n'.join(L))
    print(L[-5:])
