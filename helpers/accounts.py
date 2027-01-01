"""Data akun. Urutan list = urutan pengerjaan."""

ACCOUNTS = [
    {"key": "k1", "email": "uchit.asetiawan.640@gmail.com", "name": "AbiZar Hakim"},
    {"key": "k2", "email": "uchitaset.iawan64.0@gmail.com", "name": "Rudi Santoso"},
    {"key": "k3", "email": "u.chitasetiawan640@gmail.com", "name": "Budi Pratama"},
    {"key": "k4", "email": "uchitasetiawan640+k10@gmail.com", "name": "Janto Wijaya"},
    {"key": "k5", "email": "u.chitaset.iawan640@gmail.com", "name": "Dimas Saputra"},
    {"key": "k6", "email": "uc.hitasetiawan64.0@gmail.com", "name": "Eko Prasetyo"},
    {"key": "k7", "email": "uchitasetiawan640+k7@gmail.com", "name": "Fajar Nugroho"},
    {"key": "k8", "email": "uchitasetiawan640+k8@gmail.com", "name": "Galih Ramadhan"},
    {"key": "k9", "email": "uchitasetiawan640+k9@gmail.com", "name": "Hendra Wijaya"},
]

# Satu profil chromium terisolasi per akun: session agent-browser -> CDP port.
PROFILES = {
    "k1": {"session": "vp1", "cdp": "http://172.22.0.2:9301", "datadir": "/config/profiles/p1"},
    "k2": {"session": "vp2", "cdp": "http://172.22.0.2:9302", "datadir": "/config/profiles/p2"},
    "k3": {"session": "vp3", "cdp": "http://172.22.0.2:9303", "datadir": "/config/profiles/p3"},
    "k4": {"session": "vp4", "cdp": "http://172.22.0.2:9304", "datadir": "/config/profiles/p4"},
    "k5": {"session": "vp5", "cdp": "http://127.0.0.1:9305", "datadir": "/config/profiles/p5"},
    "k6": {"session": "vp6", "cdp": "http://127.0.0.1:9306", "datadir": "/config/profiles/p6"},
    "k7": {"session": "vp7", "cdp": "http://127.0.0.1:9307", "datadir": "/config/profiles/p7"},
    "k8": {"session": "vp8", "cdp": "http://127.0.0.1:9308", "datadir": "/config/profiles/p8"},
    "k9": {"session": "vp9", "cdp": "http://172.22.0.2:9309", "datadir": "/config/profiles/p9"},
}

CARD = {
    "number": "4889506029211533",
    "expiry": "1130",
    "cvc": "798",
    "name_on_card": "IQHFAR PUJHA ABIZAR H",   # huruf kapital semua
}

BILLING = {
    "country": "ID",
    "province": "Jawa Timur",
    "city": "Malang",
    "postal": "65141",
    "phone": "6285124164885",
    "address": "Dusun Krajan No. 42, RT 03/RW 02",
}

# Kode OTP semua akun diteruskan ke satu inbox ini dan dibaca lewat Composio.
# Tiap akun tetap dikenali dari field "to" pada emailnya.
OTP_INBOX = "gmail_soma-header"          # uchitasetiawan640@gmail.com
