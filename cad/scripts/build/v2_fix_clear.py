# Clearance fixes found by the interference check. Cuts only.
import adsk.core, adsk.fusion, math, traceback

OUT = r'C:\Users\User\Documents\THODAR_Wearable_v2\v2_fix_clear_log.txt'
L = []
TB = None
RING_SPEC = [(-66.0, 196.0), (-22.0, 220.0), (22.0, 214.0), (66.0, 192.0)]
ZC = 7.0


def mm(v):
    return v / 10.0


def P(x, y, z):
    return adsk.core.Point3D.create(mm(x), mm(y), mm(z))


def V(x, y, z):
    v = adsk.core.Vector3D.create(x, y, z)
    v.normalize()
    return v


def lbox(x0, x1, y0, y1, z0, z1):
    return TB.createBox(adsk.core.OrientedBoundingBox3D.create(P((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2),
                        V(1, 0, 0), V(0, 1, 0), mm(x1 - x0), mm(y1 - y0), mm(z1 - z0)))


def cyl(p0, p1, r):
    return TB.createCylinderOrCone(P(*p0), mm(r), P(*p1), mm(r))


def find_occ(comp, cname):
    for i in range(comp.occurrences.count):
        o = comp.occurrences.item(i)
        if o.component.name == cname:
            return o
    return None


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
        L.append('ok ' + label)
    except:
        L.append('FAILED %s: %s' % (label, traceback.format_exc().splitlines()[-1]))


def run(context):
    global TB
    app = adsk.core.Application.get()
    try:
        TB = adsk.fusion.TemporaryBRepManager.get()
        des = adsk.fusion.Design.cast(app.activeProduct)
        root = des.rootComponent
        cable_asm = find_occ(root, 'Cable Assembly')
        rsc = find_occ(cable_asm.component, 'Ring-side Connectors').component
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
            rc = find_occ(root, 'Ring %d' % n).component
            mc = find_occ(rc, 'Ring %d Sensor Module' % n).component
            shell = mc.bRepBodies.itemByName('Module Shell')
            # channel through the concave module floor + seat for the top window
            cut(mc, shell, [W(cyl((19.9, -3.95, 0), (21.8, -3.95, 0), 0.45)),
                            W(lbox(25.18, 25.45, -3.05, 3.05, -3.55, 3.55))], 'ring %d module clearances' % n)
            sro = find_occ(rc, 'Ring %d Cable Strain Relief' % n)
            if sro and sro.component.bRepBodies.count:
                cut(sro.component, sro.component.bRepBodies.item(0),
                    [W(cyl((21.7, 0, -15.0), (21.7, 0, -6.0), 2.2))], 'ring %d boot bore' % n)
            plug = rsc.bRepBodies.itemByName('Ring-side Connector %d' % n)
            if plug:
                cut(rsc, plug, [W(lbox(19.0, 24.5, -3.0, 3.0, -12.5, -10.9))], 'ring %d plug barrel trim' % n)
        # wearable-side: strain relief starts where the connector ends; wider outer cable bores
        watch = find_occ(root, 'THODAR Watch')
        pcc = find_occ(watch.component, 'Port Connector').component
        sr = pcc.bRepBodies.itemByName('Cable Strain Relief')
        cut(pcc, sr, [lbox(-10.0, 10.0, 56.5, 58.47, 31.0, 39.0),
                      cyl((-6.87, 59.0, 35.0), (-6.87, 65.0, 35.0), 2.1),
                      cyl((6.87, 59.0, 35.0), (6.87, 65.0, 35.0), 2.1)], 'wearable relief clearances')
        app.activeViewport.refresh()
    except:
        L.append(traceback.format_exc())
    with open(OUT, 'w') as f:
        f.write('\n'.join(L))
    print(L[-3:])
