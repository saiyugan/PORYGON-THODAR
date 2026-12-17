# Interference check across all visible solid bodies (excluding the decorative screen-UI graphics).
import adsk.core, adsk.fusion, traceback

OUT = r'C:\Users\User\Documents\THODAR_Wearable_v2\v2_check_log.txt'


def path(b):
    try:
        o = b.assemblyContext
        names = []
        while o:
            names.append(o.component.name)
            o = o.assemblyContext
        return ' / '.join(reversed(names)) + ' :: ' + b.name
    except:
        return b.name


def run(context):
    app = adsk.core.Application.get()
    L = []
    try:
        des = adsk.fusion.Design.cast(app.activeProduct)
        root = des.rootComponent
        ents = adsk.core.ObjectCollection.create()
        n = 0
        for occ in root.allOccurrences:
            if occ.component.name == 'Display UI':
                continue
            for b in occ.bRepBodies:
                if b.isSolid and b.isVisible:
                    ents.add(b)
                    n += 1
        L.append('bodies checked: %d' % n)
        ii = des.createInterferenceInput(ents)
        ii.areCoincidentFacesIncluded = False
        res = des.analyzeInterference(ii)
        L.append('interferences: %d' % res.count)
        for i in range(res.count):
            r = res.item(i)
            try:
                vol = r.interferenceBody.volume * 1000
            except:
                vol = -1
            L.append('%.4f mm3 | %s  <->  %s' % (vol, path(r.entityOne), path(r.entityTwo)))
    except:
        L.append(traceback.format_exc())
    with open(OUT, 'w') as f:
        f.write('\n'.join(L))
    print(L[:2])
