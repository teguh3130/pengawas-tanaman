import network
import time
import urequests
import utime
from machine import Pin, ADC
import dht

# ================= WIFI =================
SSID = "t"
PASSWORD = "88888888"
#SSID = "Free Wifi"
#PASSWORD = "podokoyokwingi"

wifi = network.WLAN(network.STA_IF)
wifi.active(True)
wifi.connect(SSID, PASSWORD)

print("Menghubungkan WiFi...")
while not wifi.isconnected():
    time.sleep(1)
print("WiFi OK:", wifi.ifconfig())

# ================= FIREBASE =================
BASE_URL = "https://pengawas-tanaman-default-rtdb.firebaseio.com"

# ================= SENSOR =================
dht11 = dht.DHT11(Pin(27))

soil = ADC(Pin(34))
soil.atten(ADC.ATTN_11DB)
soil.width(ADC.WIDTH_12BIT)

ldr = ADC(Pin(35))
ldr.atten(ADC.ATTN_11DB)
ldr.width(ADC.WIDTH_12BIT)

# ================= RELAY =================
relay = Pin(14, Pin.OUT)
relay.value(1)  # pompa mati (relay aktif LOW)

# ================= CAHAYA =================
AMBANG_TERANG = 1500
detik_cahaya = 0
menit_cahaya = 0
jam_cahaya = 0

# ================= OTOMATIS =================
BATAS_TANAH = 60            # %
WAKTU_KERING = 4 * 60 * 60  # 5 jam (detik)
waktu_kering = 14395

# ================= MANUAL TIMER =================
manual_start = None
manual_running = False
MANUAL_DURASI = 3  # detik

# ================= TANGGAL =================
def tanggal_hari_ini():
    t = utime.localtime()
    return "%04d-%02d-%02d" % (t[0], t[1], t[2])

tanggal_sebelumnya = tanggal_hari_ini()

# ================= LOOP =================
while True:
    try:
        # ==== SENSOR ====
        dht11.measure()
        suhu = dht11.temperature()
        kelembapan_udara = dht11.humidity()

        nilai_adc = soil.read()
        kelembapan_tanah = 100 - int((nilai_adc / 4095) * 100)
        kelembapan_tanah = max(0, min(100, kelembapan_tanah))

        nilai_ldr = ldr.read()

        # ==== HITUNG CAHAYA ====
        if nilai_ldr < AMBANG_TERANG:
            detik_cahaya += 1
            if detik_cahaya >= 60:
                detik_cahaya = 0
                menit_cahaya += 1
            if menit_cahaya >= 60:
                menit_cahaya = 0
                jam_cahaya += 1

        # ==== RESET CAHAYA JIKA GANTI HARI ====
        tanggal_sekarang = tanggal_hari_ini()
        if tanggal_sekarang != tanggal_sebelumnya:
            jam_cahaya = 0
            menit_cahaya = 0
            detik_cahaya = 0
            tanggal_sebelumnya = tanggal_sekarang

        # ==== AMBIL AKSI ====
        aksi = urequests.get(f"{BASE_URL}/aksi.json").json() or {}
        mode = aksi.get("mode", "manual")
        pompa_manual = aksi.get("pompa", False)

        # ==== LOGIKA POMPA ====
        if mode == "manual":
            if pompa_manual:
                # mulai hitung kalau baru dinyalakan
                if not manual_running:
                    manual_running = True
                    manual_start = utime.time()
                    relay.value(0)  # pompa ON

                # auto off setelah 4 detik
                if utime.time() - manual_start >= MANUAL_DURASI:
                    relay.value(1)  # pompa OFF
                    manual_running = False
                    manual_start = None

                    # reset pompa di firebase biar UI ikut mati
                    try:
                        urequests.put(f"{BASE_URL}/aksi/pompa.json", json=False).close()
                    except:
                        pass
            else:
                # manual OFF
                relay.value(1)
                manual_running = False
                manual_start = None

        elif mode == "otomatis":
            # bersihin state manual
            manual_running = False
            manual_start = None

            if kelembapan_tanah < BATAS_TANAH:
                waktu_kering += 1
            else:
                waktu_kering = 0
                relay.value(1)

            if waktu_kering >= WAKTU_KERING:
                relay.value(0)
                time.sleep(3)   # siram 3 detik
                relay.value(1)
                waktu_kering = 0

        status_pompa = "NYALA" if relay.value() == 0 else "MATI"

        # ==== KIRIM DATA REALTIME ====
        data_realtime = {
            "suhu": suhu,
            "kelembapan_udara": kelembapan_udara,
            "kelembapan_tanah": kelembapan_tanah,
            "nilai_ldr": nilai_ldr,
            "pompa": status_pompa,
            "mode_pompa": mode,
            "lama_cahaya": {
                "jam": jam_cahaya,
                "menit": menit_cahaya,
                "detik": detik_cahaya
            }
        }

        urequests.put(f"{BASE_URL}/data.json", json=data_realtime).close()

        # ==== SIMPAN DATA HARIAN (GRAFIK 7 HARI) ====
        data_harian = {
            "kelembapan_tanah": kelembapan_tanah,
            "suhu": suhu,
            "kelembapan_udara": kelembapan_udara,
            "lama_cahaya": {
                "jam": jam_cahaya,
                "menit": menit_cahaya
            }
        }

        urequests.put(
            f"{BASE_URL}/data_harian/{tanggal_sekarang}.json",
            json=data_harian
        ).close()

        # ==== MONITOR SERIAL ====
        print("Tanggal :", tanggal_sekarang)
        print("Tanah   :", kelembapan_tanah, "%")
        print("Suhu    :", suhu, "°C")
        print("Udara   :", kelembapan_udara, "%")
        print("Cahaya  :", jam_cahaya, "jam", menit_cahaya, "menit")
        print("Pompa   :", status_pompa, "| Mode:", mode)
        print()
        print("-" * 40)

    except Exception as e:
        print("Error:", e)

    time.sleep(1)