# Cuts the exact cable path through its sleeves (strain reliefs / connector) for the outer cables. Cuts only.
import adsk.core, adsk.fusion, traceback

OUT = r'C:\Users\User\Documents\THODAR_Wearable_v2\v2_fix_clear2_log.txt'


def find_occ(comp, cname):
    for i in range(comp.occurrences.count):
        o = comp.occurrences.item(i)
        if o.component.name == cname:
            return o
    return None


def run(context):
    app = adsk.core.Application.get()
    L = []
    try:
        TB = adsk.fusion.TemporaryBRepManager.get()
        des = adsk.fusion.Design.cast(app.activeProduct)
        root = des.rootComponent
        harness = find_occ(root, 'Cable Harness')
        cables = {}
        for b in harness.bRepBodies:
            cables[b.name] = b
        watch = find_occ(root, 'THODAR Watch')
        pcc = find_occ(watch.component, 'Port Connector').component
        rsc = find_occ(find_occ(root, 'Cable Assembly').component, 'Ring-side Connectors').component

        def cut_with(comp, body, cable_names, label):
            try:
                bf = comp.features.baseFeatures.add()
                bf.startEdit()
                for cn in cable_names:
                    comp.bRepBodies.add(TB.copy(cables[cn]), bf)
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
                L.append('FAILED %s %s' % (label, traceback.format_exc().splitlines()[-1]))

        cut_with(pcc, pcc.bRepBodies.itemByName('Cable Strain Relief'), ['Cable 1', 'Cable 4'], 'wearable relief')
        for n in (1, 4):
            rc = find_occ(root, 'Ring %d' % n).component
            sro = find_occ(rc, 'Ring %d Cable Strain Relief' % n).component
            cut_with(sro, sro.bRepBodies.item(0), ['Cable %d' % n], 'ring %d boot' % n)
            cut_with(rsc, rsc.bRepBodies.itemByName('Ring-side Connector %d' % n), ['Cable %d' % n], 'ring %d plug' % n)
        app.activeViewport.refresh()
    except:
        L.append(traceback.format_exc())
    with open(OUT, 'w') as f:
        f.write('\n'.join(L))
    print(L)
