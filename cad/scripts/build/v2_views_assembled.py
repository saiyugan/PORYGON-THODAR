# Named views + images of the ASSEMBLED product (run with exploded view OFF).
# Temporarily hides covers for interior views and restores visibility afterwards. Deletes nothing.
import adsk.core, adsk.fusion, traceback, os, math

DIR = r'C:\Users\User\Documents\THODAR_Wearable_v2\Views'
OUT = r'C:\Users\User\Documents\THODAR_Wearable_v2\v2_views_log.txt'


def mm(v):
    return v / 10.0


def P(t):
    return adsk.core.Point3D.create(mm(t[0]), mm(t[1]), mm(t[2]))


def add(a, b, s=1.0):
    return (a[0] + b[0] * s, a[1] + b[1] * s, a[2] + b[2] * s)


def norm(v):
    l = math.sqrt(sum(x * x for x in v))
    return (v[0] / l, v[1] / l, v[2] / l)


def run(context):
    app = adsk.core.Application.get()
    L = []
    try:
        des = adsk.fusion.Design.cast(app.activeProduct)
        root = des.rootComponent
        if des.attributes.itemByName('THODAR_v2', 'explode_state'):
            app.userInterface.messageBox('Exploded view is ON - turn it off first.')
            return
        if not os.path.isdir(DIR):
            os.makedirs(DIR)
        vp = app.activeViewport
        occs = list(root.allOccurrences)

        def set_vis(names, on):
            for o in occs:
                if o.component.name in names:
                    o.isLightBulbOn = on

        def shoot(name, eye, target, hide=(), up=(0, 0, 1)):
            set_vis(hide, False)
            cam = vp.camera
            cam.cameraType = adsk.core.CameraTypes.PerspectiveCameraType
            cam.eye = P(eye)
            cam.target = P(target)
            cam.upVector = adsk.core.Vector3D.create(*up)
            cam.isFitView = False
            vp.camera = cam
            adsk.doEvents()
            vp.refresh()
            adsk.doEvents()
            try:
                ex = None
                for _i in range(des.namedViews.count):
                    if des.namedViews.item(_i).name == name:
                        ex = des.namedViews.item(_i)
                if ex:
                    ex.camera = vp.camera
                else:
                    des.namedViews.add(vp.camera, name)
            except Exception as e:
                L.append('namedView %s: %s' % (name, e))
            fn = os.path.join(DIR, name.replace(' ', '_') + '.png')
            L.append('%s -> %s' % (name, vp.saveAsImageFile(fn, 2400, 1500)))
            set_vis(hide, True)

        # ring 1 frame (same as build scripts)
        rx, ry, zc = -66.0, 196.0, 7.0
        F = norm((0.10 * rx / 60.0, 1.0, -0.06))
        U = norm((-F[0] * F[2], -F[1] * F[2], 1 - F[2] * F[2]))
        Yv = norm((F[1] * U[2] - F[2] * U[1], F[2] * U[0] - F[0] * U[2], F[0] * U[1] - F[1] * U[0]))
        C = (rx, ry, zc)

        shoot('01 Assembled - Complete Product', (-260, 430, 250), (0, 110, 0))
        shoot('02 Ring Sensor - Close-up', add(add(add(C, F, -60), U, 55), Yv, -50), add(C, U, 6))
        shoot('03 Inner Optical Sensor Arrangement',
              add(add(C, F, -30), U, -8), add(add(C, U, 17.6), Yv, 5.0),
              hide=('Inner Optical Window - R01',), up=U)
        shoot('04 Central Wearable Enclosure', (-130, -170, 150), (0, 15, 25))
        shoot('05 Internal PCB Arrangement', (-40, -95, 190), (0, 15, 33),
              hide=('Top Cover', 'Display Panel', 'Display Cover Glass', 'Display UI Graphics'))
        shoot('06 Cable Interconnection Arrangement', (210, -30, 170), (0, 125, 25))

        # 10: section through the ring-1 optical cavity (plane ~perpendicular to the finger axis)
        try:
            pl = None
            for _i in range(root.constructionPlanes.count):
                cp = root.constructionPlanes.item(_i)
                if cp.name == 'Ring 01 Optical Section Plane' and abs(cp.geometry.origin.y - mm(ry)) < 0.01:
                    pl = cp
            if pl is None:
                for _i in range(root.constructionPlanes.count):
                    cp = root.constructionPlanes.item(_i)
                    if abs(cp.geometry.origin.y - mm(ry)) < 0.01 and abs(abs(cp.geometry.normal.y) - 1) < 1e-6:
                        pl = cp
            if pl is None:
                cpi = root.constructionPlanes.createInput()
                cpi.setByOffset(root.xZConstructionPlane, adsk.core.ValueInput.createByReal(mm(ry)))
                pl = root.constructionPlanes.add(cpi)
                if abs(pl.geometry.origin.y - mm(ry)) > 0.01:
                    pl.isLightBulbOn = False
                    cpi = root.constructionPlanes.createInput()
                    cpi.setByOffset(root.xZConstructionPlane, adsk.core.ValueInput.createByReal(-mm(ry)))
                    pl = root.constructionPlanes.add(cpi)
            pl.name = 'Ring 01 Optical Section Plane'
            pl.isLightBulbOn = False
            sas = des.analyses.sectionAnalyses
            si = sas.createInput(pl, 0.0)
            sec = sas.add(si)
            sec.name = 'Section - Ring 01 Optical Cavity'
            shoot('10 Section - Optical Sensor Cavity (from -Y)', add(add(C, (0, -1, 0), 70), U, 6), add(C, U, 6))
            shoot('10 Section - Optical Sensor Cavity (from +Y)', add(add(C, (0, 1, 0), 70), U, 6), add(C, U, 6))
            sec.isLightBulbOn = False
            L.append('section ok')
        except:
            L.append('section failed: ' + traceback.format_exc().splitlines()[-1])
        shoot('01 Assembled - Complete Product', (-260, 430, 250), (0, 110, 0))
    except:
        L.append(traceback.format_exc())
    with open(OUT, 'a') as f:
        f.write('\n'.join(L) + '\n')
    print(L)
