# Platform Bot Telegram

Satu server gratis, empat bot Telegram milikmu sendiri:

| Bot | Fungsi |
| --- | --- |
| **Guard** | Menjaga grup: captcha anggota baru, anti-flood, anti-link, kata terlarang, warn/mute/ban, ban global |
| **Stiker** | Gambar/video jadi stiker, simpan ke pack pribadi, stiker + audio |
| **Music** | Memutar lagu dari link YouTube di voice chat grup dan channel |
| **File Store** | Kirim file ke bot, dapat link; siapa pun yang membuka link menerima filenya |

Pilih bot yang ingin diaktifkan; bot yang tidak diisi tidak dijalankan. Di plan gratis, satu owner bisa menjalankan **maksimal 1 bot per kategori**.

[![Deploy to Oracle Cloud](https://oci-resourcemanager-plugin.plugins.oci.oraclecloud.com/latest/deploy-to-oracle-cloud.svg)](https://cloud.oracle.com/resourcemanager/stacks/create?zipUrl=https://github.com/xzySukran/telegram-bot-platform/releases/latest/download/oracle-stack.zip)

[![Deploy ke Back4app](https://img.shields.io/badge/Deploy%20ke-Back4app%20Containers-1FBF73?style=for-the-badge&logo=docker&logoColor=white)](#alternatif-deploy-di-back4app-containers-tanpa-kartu)

| Tempat deploy | Cocok untuk |
| --- | --- |
| **Oracle Cloud** (tombol pertama) | Semua bot, berjalan terus 24 jam |
| **Back4app Containers** (tombol kedua) | Mencoba 1 bot; RAM hanya 256 MB dan data tidak tersimpan permanen |

> **Untuk pemilik repo:** tombol Oracle aktif setelah rilis pertama dibuat dengan `git tag v1.0.0 && git push origin v1.0.0`. Workflow "Rilis" otomatis membuat file `oracle-stack.zip` yang dipakai tombol ini.

---

## Langkah 1 — Siapkan bahan

Kerjakan ini dulu sebelum menekan tombol deploy. Simpan setiap nilai di catatan sementara.

**Wajib untuk semua:**

1. **`API_ID` dan `API_HASH`** — buka [my.telegram.org](https://my.telegram.org), login dengan nomor Telegram-mu, pilih *API development tools*, buat aplikasi (isian bebas), lalu salin *App api_id* dan *App api_hash*.
2. **`OWNER_ID`** — user ID Telegram-mu (angka). Cara cepat: kirim pesan ke bot penampil ID mana pun.
3. **Grup log privat (`BOTLOG_CHATID`)** — buat grup Telegram baru yang privat. Setelah langkah 4, masukkan semua bot yang akan diaktifkan ke grup ini dan jadikan admin. ID grup didapat dengan mengetik `/id` ke salah satu bot setelah bot menyala, atau lewat bot penampil ID. Bentuknya `-100...`.
4. **Token bot** — chat [@BotFather](https://t.me/BotFather), kirim `/newbot` sekali untuk **setiap** bot yang mau diaktifkan (Guard, Stiker, Music, File Store punya token sendiri-sendiri).

**Tambahan per bot:**

| Bot | Yang perlu disiapkan |
| --- | --- |
| Guard | Di @BotFather: `/setprivacy` → pilih bot Guard → **Disable**, agar bot bisa membaca semua pesan grup. |
| Music | **Akun Telegram kedua** (nomor lain) sebagai akun asisten, lalu **wajib** jalankan `python gen_session.py` untuk mengambil `STRING_SESSION`. Ikuti [Setting Bot Music](#setting-bot-music) di bawah. |
| File Store | **Channel privat** sebagai gudang file. Jadikan bot File Store admin channel itu, lalu catat ID channel (`-100...`). |

### Setting Bot Music

Bot dari @BotFather tidak bisa masuk obrolan suara. Karena itu Bot Music butuh **akun asisten**: akun Telegram biasa yang masuk ke obrolan suara dan memutar lagu. Akun ini dihubungkan lewat `STRING_SESSION`.

| Siapa | Akun | Tugas |
| --- | --- | --- |
| Owner (kamu) | Akun utama | Membuat bot di @BotFather, `OWNER_ID`, ikut obrolan suara untuk **mendengarkan** |
| Bot Music | Bot dari @BotFather (`MUSIC_BOT_TOKEN`) | Menerima `/play`, `/stop`, dst. |
| Asisten | **Akun Telegram kedua** (nomor lain) | Masuk obrolan suara dan **memutar lagu** (`STRING_SESSION`) |

**Aturan:**

1. **`STRING_SESSION` wajib diambil dengan `python gen_session.py`** di komputermu sendiri. Jangan memakai bot atau situs pembuat session orang lain, karena string ini memberi akses penuh ke akun.
   ```bash
   pip install hydrogram
   python gen_session.py
   ```
   - `API_ID` dan `API_HASH`: boleh sama dengan milik owner.
   - *Enter phone number or bot token*: isi **nomor HP akun asisten** (format `+62...`), **bukan** bot token dan **bukan** nomor owner.
   - Kode login dikirim lewat Telegram ke **akun asisten**. Jika akun itu memakai verifikasi dua langkah, isi juga password-nya.
   - Salin teks panjang yang muncul ke variabel `STRING_SESSION`, lalu bersihkan layar terminal. Jangan di-screenshot.
2. **Jangan memakai akun owner sebagai asisten.** Telegram tidak memperdengarkan suara akun sendiri, jadi lagu tidak akan terdengar olehmu, dan membuka obrolan suara dari HP/PC owner menendang sesi bot. Bot memberi peringatan di grup log jika ini terjadi.
3. **Satu `STRING_SESSION` untuk satu server.** Jika pindah server, buat session baru dan cabut yang lama di *Settings → Devices* akun asisten.
4. **Izin di grup:** jadikan bot Music admin dengan izin *Kelola obrolan video*, *Undang pengguna via tautan*, dan *Hapus pesan*. Akun asisten masuk otomatis lewat link undangan, atau tambahkan manual lalu jadikan admin dengan izin *Kelola obrolan video*.
5. **Mulai obrolan suara dulu**, baru kirim `/play <link YouTube>`. Panel obrolan suara harus menampilkan akun asisten sebagai peserta.
6. **Jika YouTube memblokir server**, kirim `cookies.txt` dari akun YouTube khusus ke chat pribadi bot Music, lalu balas file itu dengan `/setcookies`. Cara mengambilnya: pasang ekstensi Chrome *Get cookies.txt LOCALLY* dan izinkan di mode Samaran, login YouTube di jendela Samaran, putar video sebentar, **Export** (format Netscape), lalu langsung tutup jendela Samaran tanpa logout.

## Langkah 2 — Buat akun Oracle Cloud (gratis)

Lewati jika sudah punya.

1. Daftar di [Oracle Cloud Free Tier](https://www.oracle.com/cloud/free/). Oracle meminta kartu untuk verifikasi; selama dalam batas Always Free tidak ada tagihan.
2. Pilih **home region** dengan hati-hati: tidak bisa diganti, dan server gratis hanya bisa dibuat di region itu.
3. Tunggu sampai akun aktif (email dari Oracle), lalu kembali ke halaman ini.

## Langkah 3 — Deploy

1. Tekan tombol **Deploy to Oracle Cloud** di atas. Login jika diminta; kamu langsung masuk ke halaman *Create Stack*.
2. Centang persetujuan Oracle Terms of Use, lalu **Next**.
3. Isi form:
   - **Umum (wajib):** `API_ID`, `API_HASH`, `OWNER_ID`, `BOTLOG_CHATID`.
   - Centang **Aktifkan Bot ...** untuk setiap bot yang diinginkan, lalu isi kolom yang muncul.
   - Bagian **Server** biarkan apa adanya.
4. **Next** → centang **Run apply** → **Create**.
5. Tunggu job selesai (status *Succeeded*). Lalu tunggu 5–10 menit lagi sampai server selesai memasang bot.
6. Buka grup log: akan muncul ringkasan seperti *"Plan: Gratis. Aktif: Guard, Stiker..."*. Bot siap dipakai.

**Jika Apply gagal dengan "Out of host capacity":** kapasitas server gratis di zona itu sedang penuh. Buka stack → *Edit* → ganti **Availability domain** → *Apply* lagi, atau coba lagi beberapa jam kemudian.

## Alternatif: deploy di Back4app Containers (tanpa kartu)

[Back4app Containers](https://www.back4app.com/containers) membangun bot langsung dari `Dockerfile` di repo GitHub, dan paket gratisnya tidak meminta kartu kredit. Kerjakan dulu **Langkah 1**, lalu:

1. **Fork repo ini** ke akun GitHub-mu (tombol *Fork* di kanan atas). Back4app hanya bisa men-deploy repo yang ada di akun GitHub-mu sendiri, dan satu repo hanya bisa terhubung ke satu akun Back4app.
2. Buka [containers.back4app.com](https://containers.back4app.com/), daftar atau login (bisa dengan akun GitHub).
3. **New App** → **Containers as a Service** → **Import GitHub Repo**. Izinkan Back4app mengakses repo hasil fork tadi, lalu pilih repo itu.
4. Biarkan branch `main` dan path `Dockerfile` apa adanya. Jika ditawari *Start command* `python -m botplatform` dan *Port* `8080`, biarkan tercentang.
5. Buka **Environment Variables** → **Paste .env**, lalu isi (contoh untuk Bot Guard saja):
   ```
   PORT=8080
   API_ID=1234567
   API_HASH=isi_api_hash
   OWNER_ID=123456789
   BOTLOG_CHATID=-1001234567890
   GUARD_BOT_TOKEN=123456:token_dari_botfather
   ```
   `PORT=8080` **wajib** di Back4app: bot menjawab health check di port ini, tanpa itu deploy dianggap gagal. Untuk Bot Music, ganti `GUARD_BOT_TOKEN` dengan `MUSIC_BOT_TOKEN` dan `STRING_SESSION` hasil `python gen_session.py` (lihat [Setting Bot Music](#setting-bot-music)). Variabel bot lain dikosongkan saja.
6. Masukkan bot ke grup log dan jadikan admin **sebelum** deploy, lalu tekan **Create App** (atau **Action → Redeploy**).
7. Tunggu status **Available**. Grup log akan menerima *"✅ Bot ... terhubung."* dan ringkasan *"Plan: Gratis..."*.

**Batasan paket gratis Back4app** (wajib dibaca):

| Batasan | Akibat dan cara menyiasati |
| --- | --- |
| RAM 256 MB, CPU 0,25 | Jalankan **1 bot saja**. Mode hemat RAM menyala otomatis. Bot Music paling berat; jika container mati sendiri, pindah ke Oracle atau komputer sendiri. |
| URL sementara (60 menit) | Bot tidak memakai URL ini; jika bot berhenti, tekan **Action → Redeploy**. |
| Disk tidak permanen | Pengaturan grup Guard, data File Store, cookies YouTube, dan perubahan lewat `/setvar` **hilang** setiap deploy ulang. Ubah pengaturan lewat menu **Environment Variables**, bukan `/setvar`. |
| Tidak deploy otomatis saat push (paket gratis) | Setelah `git push`, tekan **Action → Redeploy**. `/update` tidak berlaku di Back4app. |
| IP server sering diblokir YouTube | Bot Music butuh cookies (`/setcookies`), dan cookies harus dikirim ulang setelah setiap deploy. |

Log bot ada di menu **Runtime Logs**; pemakaian RAM di **App Metrics**.

## Langkah 4 — Pakai bot

Kirim `/start` atau `/help` ke setiap bot untuk melihat perintahnya.

**Bot Guard** (jadikan admin grup dengan izin hapus pesan + batasi anggota):
`/settings` · `/warn` · `/unwarn` · `/mute 30m` · `/unmute` · `/ban` · `/unban` · `/kick` · `/blacklist add <kata>` · `/gban` (owner/sudo)

**Bot Stiker:**
`/stiker` (reply gambar/video/GIF) · `/kang [emoji]` · `/mypack` · `/audiostiker` (reply video) · `/addstiker` (kirim gambar, kirim audio, lalu `/addstiker` dalam 10 menit)

**Bot Music** (mulai voice chat dulu; jadikan bot Music dan akun asisten admin; lihat [Setting Bot Music](#setting-bot-music)):
`/play <link YouTube>` · `/queue` · `/pause` · `/resume` · `/skip` · `/stop` · `/volume 1-200` · `/loop`
Untuk channel, kirim di chat pribadi dengan bot: `/cplay @channel <link YouTube>`, `/skip @channel`, dst.

**Bot File Store** (di chat pribadi dengan bot):
kirim file → dapat link · `/batch` lalu `/done` · `/revoke <kode>` · `/stats`

**Perintah owner** (chat pribadi dengan bot mana pun):

| Perintah | Fungsi |
| --- | --- |
| `/bots` | Status semua bot dan plan |
| `/setvar NAMA nilai` · `/unsetvar NAMA` | Ubah pengaturan; lalu `/restart`. Pesan berisi token langsung dihapus. |
| `/restart` | Nyalakan ulang semua bot |
| `/update` | Pasang versi terbaru dari GitHub |
| `/logs` | 50 baris log terakhir (token disensor) |
| `/sudo add <id>` · `/sudo del <id>` | Kelola admin bantu |
| `/broadcast pesan` | Kirim pengumuman ke semua chat bot |
| `/setcookies` | (Bot Music) reply file `cookies.txt` jika YouTube memblokir server |

Mengaktifkan bot yang awalnya tidak dipilih: `/setvar STICKER_BOT_TOKEN <token>` lalu `/restart`. Tidak perlu deploy ulang.

## Masalah umum

| Gejala | Penyebab dan solusi |
| --- | --- |
| Back4app: *"no process is listening to the 8080 port"* | Variabel `PORT=8080` belum diisi di Environment Variables. Isi, lalu Redeploy. |
| Tidak ada pesan di grup log | Bot belum dimasukkan ke grup log sebagai admin, atau `BOTLOG_CHATID` salah. Perbaiki lalu `/restart` (atau tunggu restart otomatis). |
| Ringkasan menyebut "variabel kurang" | Isi variabel yang disebut dengan `/setvar`, lalu `/restart`. |
| Bot Guard tidak menghapus spam | Privacy mode belum dimatikan di @BotFather, atau bot belum admin dengan izin hapus pesan. |
| `/play` gagal: "YouTube menolak permintaan dari server ini" | YouTube memblokir IP server cloud. Ekspor cookies dari akun YouTube **khusus** (bukan akun pribadi) ke file `cookies.txt`, kirim ke bot Music, reply dengan `/setcookies`. Jika masih gagal, isi `YT_PROXY`. |
| Bot Music gagal menyala di server ARM | Library voice chat (py-tgcalls) mungkin belum tersedia untuk CPU ARM; lihat log. Bot lain tetap berjalan. |
| Bot Music bilang "Sedang diputar" tetapi tidak ada suara / asisten tidak muncul di obrolan suara | `STRING_SESSION` dibuat dari akun owner. Buat ulang dengan `python gen_session.py` memakai **akun kedua**, lalu cabut sesi lama di *Settings → Devices* akun owner. |
| Ringkasan: "akun asisten gagal login" | Sesi asisten dicabut atau server sedang sesak. Cek *Settings → Devices* akun asisten; jika sesi hilang, buat ulang `STRING_SESSION` dengan `python gen_session.py`. |
| Container mati sendiri / "Killed" di server RAM kecil (mis. 256 MB) | Jalankan Bot Music sendirian (kosongkan token bot lain). Di server ≤ 512 MB mode hemat RAM aktif otomatis: Music hanya di 1 voice chat dan update yt-dlp otomatis dimatikan (bisa dipaksa dengan `LOW_MEMORY=true`). Hindari playlist panjang. |
| `/kang` gagal: "tekan Start dulu" | Buka chat pribadi dengan bot Stiker dan tekan Start sekali. |

## Pasang manual (tanpa tombol)

Di server Linux mana pun dengan Docker:

```bash
git clone https://github.com/xzySukran/telegram-bot-platform.git && cd telegram-bot-platform
python3 setup.py                         # wizard pengisian Config Vars, membuat .env
mkdir -p data config && sudo chown -R 1000:1000 data config .env
docker compose up -d --build             # tambah --profile music jika Bot Music aktif
```

Daftar lengkap Config Vars dan keterangannya: [`.env.example`](.env.example). Pengaturan lanjutan (batas flood, panjang antrean, dll.): salin `config/config.example.yaml` menjadi `config/config.yaml`.

## Penting dibaca

- **Rahasia:** token bot, `API_HASH`, dan terutama `STRING_SESSION` memberi akses penuh. Jangan bagikan, jangan commit file `.env`. Jika bocor: cabut token di @BotFather (`/revoke`) dan putuskan sesi di *Settings → Devices* akun asisten.
- **YouTube dan hak cipta:** mengambil audio dari YouTube berada di luar fitur resmi YouTube, dan lagu yang diputar dilindungi hak cipta. Tanggung jawab pemakaian ada pada owner tiap instalasi.
- **File Store:** jangan dipakai menyebarkan konten ilegal atau bajakan; bot dan channel bisa diblokir Telegram. Secara bawaan hanya owner/sudo yang bisa membuat link.
- **Batas gratis:** Oracle dan Back4app bisa mengubah jatah gratisnya kapan saja. Plan berbayar (Heroku) direncanakan di versi berikutnya.

## Untuk developer

Struktur folder dan status tiap tahap: [docs/STRUKTUR.md](docs/STRUKTUR.md).

```bash
pip install -r requirements-dev.txt
pytest -q
ruff check .
```

Kontribusi: baca [CONTRIBUTING.md](CONTRIBUTING.md).

## Lisensi

[GNU AGPL-3.0-or-later](LICENSE). Siapa pun yang menjalankan versi modifikasi proyek ini sebagai layanan untuk orang lain wajib membuka kode sumbernya. Lisensi library pihak ketiga: [NOTICE](NOTICE).
