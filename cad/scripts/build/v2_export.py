# Exports the active THODAR working copy to a NEW folder for GitHub.
# Never overwrites: if a target file exists, a numbered suffix is added.
import adsk.core, adsk.fusion, os, traceback

OUT = r'C:\Users\User\Documents\THODAR_Wearable_v2\GitHub_Package\CAD'
LOG = r'C:\Users\User\Documents\THODAR_Wearable_v2\v2_export_log.txt'

def _free(path):
    if not os.path.exists(path):
        return path
    base, ext = os.path.splitext(path)
    n = 2
    while os.path.exists(f'{base}_{n}{ext}'):
        n += 1
    return f'{base}_{n}{ext}'

def run(context):
    app = adsk.core.Application.get()
    res = []
    try:
        des = adsk.fusion.Design.cast(app.activeProduct)
        doc = app.activeDocument
        res.append('doc: ' + doc.name)
        if 'Working Copy' not in doc.name:
            res.append('ABORT: active document is not the working copy')
            return
        if des.attributes.itemByName('THODAR_v2', 'explode_state'):
            res.append('ABORT: exploded view is ON - turn it off first')
            return
        os.makedirs(OUT, exist_ok=True)
        em = des.exportManager
        f3d = _free(os.path.join(OUT, 'THODAR_Wearable_v2.f3d'))
        res.append('f3d -> %s : %s' % (f3d, em.execute(em.createFusionArchiveExportOptions(f3d))))
        stp = _free(os.path.join(OUT, 'THODAR_Wearable_v2.step'))
        res.append('step -> %s : %s' % (stp, em.execute(em.createSTEPExportOptions(stp))))
    except Exception:
        res.append('ERR ' + traceback.format_exc())
    finally:
        try:
            with open(LOG, 'w') as f:
                f.write('\n'.join(res))
        except Exception:
            pass
        print(res)
