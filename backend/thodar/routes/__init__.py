from . import auth, clinical, consent, patients

ROUTERS = (auth.router, patients.router, clinical.router, consent.router)
