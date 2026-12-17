# Saves named views + viewport images of the labelled exploded view (run while exploded view is ON).
import adsk.core, adsk.fusion, traceback, os

DIR = r'C:\Users\User\Documents\THODAR_Wearable_v2\Views'
OUT = r'C:\Users\User\Documents\THODAR_Wearable_v2\v2_views_log.txt'
VIEW_DIR = (0.0, 0.958, -0.287)


def mm(v):
    return v / 10.0


def run(context):
    app = adsk.core.Application.get()
    L = []
    try:
        if not os.path.isdir(DIR):
            os.makedirs(DIR)
        des = adsk.fusion.Design.cast(app.activeProduct)
        vp = app.activeViewport
        d = adsk.core.Vector3D.create(*VIEW_DIR)
        d.normalize()
        u = adsk.core.Vector3D.create(0, 0, 1)
        u.subtract(adsk.core.Vector3D.create(d.x * d.z, d.y * d.z, d.z * d.z))
        u.normalize()

        def shoot(name, target_mm, extents_cm, fit=False, save=True):
            cam = vp.camera
            cam.cameraType = adsk.core.CameraTypes.OrthographicCameraType
            t = adsk.core.Point3D.create(mm(target_mm[0]), mm(target_mm[1]), mm(target_mm[2]))
            cam.target = t
            cam.eye = adsk.core.Point3D.create(t.x - d.x * 300, t.y - d.y * 300, t.z - d.z * 300)
            cam.upVector = u
            cam.isFitView = fit
            if not fit:
                cam.viewExtents = extents_cm
            vp.camera = cam
            adsk.doEvents()
            vp.refresh()
            adsk.doEvents()
            if not save:
                return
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
                L.append('namedView failed %s: %s' % (name, e))
            fn = os.path.join(DIR, name.replace(' ', '_') + '.png')
            ok = vp.saveAsImageFile(fn, 2400, 1500)
            L.append('%s -> %s' % (name, ok))

        shoot('07 Exploded - Complete Assembly', (0, 120, 40), 0, fit=True)
        shoot('08 Exploded - Ring Sensor Assembly', (-275, 200, -30), 36.0)
        shoot('09 Exploded - Wearable Electronics', (330, 15, 120), 44.0)
        shoot('reset', (0, 120, 40), 0, fit=True, save=False)
    except:
        L.append(traceback.format_exc())
    with open(OUT, 'a') as f:
        f.write('\n'.join(L) + '\n')
    print(L)
