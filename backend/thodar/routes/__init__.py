from . import auth, clinical, consent, devices, field, patients, qr, record_extra, ver

ROUTERS = (auth.router, patients.router, clinical.router, consent.router, record_extra.router, devices.router,
           qr.router, ver.router, field.router)
