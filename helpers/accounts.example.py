"""Contoh konfigurasi akun Viblo.
Salin ke ~/viblo/accounts.py lalu ganti CARD/BILLING dengan data milikmu.
JANGAN commit accounts.py asli yang berisi kartu/token.
"""

ACCOUNTS = [
    {"key": "k1", "email": "uchit.asetiawan.640@gmail.com", "name": "AbiZar Hakim"},
    {"key": "k2", "email": "uchitaset.iawan64.0@gmail.com", "name": "Rudi Santoso"},
    {"key": "k3", "email": "u.chitasetiawan640@gmail.com", "name": "Budi Pratama"},
    {"key": "k4", "email": "uc.hitasetiawan.640@gmail.com", "name": "Janto Wijaya"},
    {"key": "k5", "email": "uchit.asetiawan.6.4.0@gmail.com", "name": "Dimas Saputra"},
    {"key": "k6", "email": "uchit.asetiawan64.0@gmail.com", "name": "Eko Prasetyo"},
    {"key": "k7", "email": "uchita.setiawan6.4.0@gmail.com", "name": "Fajar Nugroho"},
    {"key": "k8", "email": "uc.hitasetiawan.6.40@gmail.com", "name": "Galih Ramadhan"},
]

# Profil Chromium terisolasi per akun.
# k1-k4 di container selkies-browser, k5-k8 di container selkies-browser2.
PROFILES = {
    "k1": {"session": "vp1", "cdp": "http://172.22.0.2:9301", "datadir": "/config/profiles/p1"},
    "k2": {"session": "vp2", "cdp": "http://172.22.0.2:9302", "datadir": "/config/profiles/p2"},
    "k3": {"session": "vp3", "cdp": "http://172.22.0.2:9303", "datadir": "/config/profiles/p3"},
    "k4": {"session": "vp4", "cdp": "http://172.22.0.2:9304", "datadir": "/config/profiles/p4"},
    "k5": {"session": "vp5", "cdp": "http://127.0.0.1:9305", "datadir": "/config/profiles/p5"},
    "k6": {"session": "vp6", "cdp": "http://127.0.0.1:9306", "datadir": "/config/profiles/p6"},
    "k7": {"session": "vp7", "cdp": "http://127.0.0.1:9307", "datadir": "/config/profiles/p7"},
    "k8": {"session": "vp8", "cdp": "http://127.0.0.1:9308", "datadir": "/config/profiles/p8"},
}

# GANTI DENGAN DATA KARTU TEST MILIKMU SENDIRI.
CARD = {
    "number": "YOUR_CARD_NUMBER",
    "expiry": "MMYY",
    "cvc": "YOUR_CVC",
    "name_on_card": "NAME ON CARD",
}

BILLING = {
    "country": "ID",
    "province": "Jawa Timur",
    "city": "Malang",
    "postal": "65141",
    "phone": "628xxxxxxxxxx",
    "address": "Alamat billing kamu",
}

# Inbox Gmail yang sudah terhubung ke Composio untuk menampung OTP.
OTP_INBOX = "gmail_soma-header"  # uchitasetiawan640@gmail.com
