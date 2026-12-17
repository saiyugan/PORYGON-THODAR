# Saves the active design into the 'THODAR Wearable v2' cloud folder under the given name.
# Run with NAME set; never overwrites an existing file of that name (adds a suffix instead).
import adsk.core, adsk.fusion, traceback

OUT = r'C:\Users\User\Documents\THODAR_Wearable_v2\save_log.txt'
FOLDER = 'THODAR Wearable v2'


def run(name, description):
    app = adsk.core.Application.get()
    L = []
    try:
        ps = app.data.dataProjects
        proj = None
        for i in range(ps.count):
            if ps.item(i).name == 'Default Project':
                proj = ps.item(i)
        if proj is None:
            proj = ps.item(0)
        rf = proj.rootFolder
        folder = None
        for i in range(rf.dataFolders.count):
            if rf.dataFolders.item(i).name == FOLDER:
                folder = rf.dataFolders.item(i)
        if folder is None:
            folder = rf.dataFolders.add(FOLDER)
            L.append('created folder %s in %s' % (FOLDER, proj.name))
        existing = [folder.dataFiles.item(i).name for i in range(folder.dataFiles.count)]
        final = name
        k = 2
        while final in existing:
            final = '%s (%d)' % (name, k)
            k += 1
        ok = app.activeDocument.saveAs(final, folder, description, '')
        L.append('saveAs %s -> %s' % (final, ok))
        try:
            des = adsk.fusion.Design.cast(app.activeProduct)
            am = des.animationManager
            L.append('animationManager: %s' % [x for x in dir(am) if not x.startswith('_')])
        except Exception as e:
            L.append('anim err %s' % e)
    except:
        L.append(traceback.format_exc())
    with open(OUT, 'a') as f:
        f.write('\n'.join(L) + '\n')
    print(L)
