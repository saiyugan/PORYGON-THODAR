# Renames components to the spec's naming (no moves, no deletes).
import adsk.core, adsk.fusion, traceback

OUT = r'C:\Users\User\Documents\THODAR_Wearable_v2\v2_names_log.txt'


def run(context):
    app = adsk.core.Application.get()
    L = []
    try:
        des = adsk.fusion.Design.cast(app.activeProduct)
        m = {'THODAR Watch': 'Central Wearable Assembly',
             'Cable Harness': 'Flexible Cables',
             'Watch Housing & Strap': 'Enclosure Base (with Strap)',
             'Display Glass': 'Display Cover Glass',
             'Display UI': 'Display UI Graphics',
             'Port Connector': 'Wearable-side Connector',
             'Cable Retention Clip': 'Cable Retention Clip'}
        ring_map = [('Band', 'Outer Ring Housing'), ('Photodiode Glass', 'Inner Optical Window'),
                    ('LED Board', 'Sensor PCB (Flex)'), ('Red LED', 'Red LED 660 nm'),
                    ('IR LED', 'Infrared LED 880-940 nm'), ('Photodiode', 'Photodiode'),
                    ('Optical Isolation Barrier', 'Optical Isolation Barrier'),
                    ('Sensor Retaining Frame', 'Sensor Retaining Frame'),
                    ('Window Retaining Lip A', 'Window Retaining Lip A'),
                    ('Window Retaining Lip B', 'Window Retaining Lip B'),
                    ('Sensor Module', 'Sensor Module Housing'), ('Module PCB', 'Module PCB'),
                    ('Optical AFE', 'Optical AFE MAX86141'), ('Module Receptacle', 'Module Receptacle'),
                    ('Cable Strain Relief', 'Cable Strain Relief')]
        for n in range(1, 5):
            m['Ring %d' % n] = 'Ring Sensor Assembly %02d' % n
            for a, b in ring_map:
                m['Ring %d %s' % (n, a)] = '%s - R%02d' % (b, n)
        cnt = 0
        for c in des.allComponents:
            if c.name in m and m[c.name] != c.name:
                old = c.name
                try:
                    c.name = m[old]
                    cnt += 1
                except Exception as e:
                    L.append('rename failed %s: %s' % (old, e))
        L.append('renamed %d components' % cnt)
    except:
        L.append(traceback.format_exc())
    with open(OUT, 'w') as f:
        f.write('\n'.join(L))
    print(L)
