# Struktur repo dan tahap pengembangan

Semua tahap ada di satu repo ini.

## Status tahap

| Tahap | Isi | Status |
| --- | --- | --- |
| 1. Fondasi | Config Vars, aktivasi bot, plan, launcher, grup log, perintah owner, wizard, Docker, CI | Kode selesai |
| 2. Bot Stiker | `/stiker`, `/kang`, `/mypack` | Kode selesai |
| 3. Bot File Store | File jadi link `/start`, `/batch`, `/revoke`, `/stats`, force-sub, auto-delete | Kode selesai |
| 4. Bot Guard | Captcha, anti-flood, anti-link, anti-forward, kata terlarang, warn/mute/ban/kick, gban, `/settings` | Kode selesai |
| 5. Stiker + audio | `/audiostiker`, `/addstiker` | Kode selesai |
| 6. Bot Music | `/play` link YouTube di voice chat grup dan channel, antrean, `/setcookies`, update yt-dlp | Kode selesai |
| 7. Tombol deploy gratis | Terraform + `schema.yaml` (Oracle Resource Manager), cloud-init, layanan `/update`, workflow rilis | Kode selesai |
| 8. README dan lisensi | Panduan pengguna, CONTRIBUTING (CLA), NOTICE | Selesai; `LICENSE` ditambahkan lewat template GitHub |
| 9. Plan berbayar | Pemeriksaan Heroku, tombol Tambah bot, `app.json`, `heroku.yml`, Postgres | Belum |

"Kode selesai" = logika sudah dites otomatis (termasuk konversi stiker dengan FFmpeg sungguhan dan alur bot dengan Hydrogram tiruan). Semua bot tetap wajib diuji dengan akun Telegram sungguhan sebelum rilis pertama; lihat daftar uji di bawah.

## Peta folder

```
telegram-bot-platform/
├── botplatform/                  Program utama (Python)
│   ├── __main__.py               python -m botplatform
│   ├── launcher.py               Nyalakan bot, jalankan hook, laporan ke grup log
│   ├── config.py                 Daftar Config Vars + validasi
│   ├── activation.py             Bot mana yang menyala; batas per plan
│   ├── plan.py                   Plan gratis/berbayar  [9] cek Heroku
│   ├── context.py                Keadaan bersama, hook start/stop, tugas latar
│   ├── db.py                     Database SQLite  [9] Postgres
│   ├── botapi.py                 Klien Bot API HTTP (pack stiker)
│   ├── utils.py                  Durasi, rate limit, format waktu
│   ├── envfile.py · envtemplate.py · settings.py · logbuffer.py · report.py
│   ├── handlers/
│   │   ├── common.py             /id di semua bot
│   │   └── owner.py              /bots /setvar /logs /sudo /broadcast /restart /update
│   └── bots/
│       ├── sticker/              handlers, convert (Pillow/FFmpeg), packs, audio (/addstiker)
│       ├── filestore/            handlers, codes, forcesub, autodelete
│       ├── guard/                handlers, rules, antiflood, captcha
│       └── music/                handlers, youtube (yt-dlp), player (py-tgcalls), playqueue
├── deploy/oracle/                main.tf, variables.tf, outputs.tf, schema.yaml, cloud-init.yaml
├── config/config.example.yaml    Pengaturan lanjutan opsional
├── docs/                         Dokumen ini; images/ untuk gambar panduan
├── tests/                        Tes otomatis (+ Hydrogram tiruan di tests/fakes)
├── .github/workflows/            ci.yml (lint, tes, build Docker) · release.yml (oracle-stack.zip)
├── setup.py                      Wizard Config Vars
├── gen_session.py                Pembuat STRING_SESSION akun asisten Music
├── .env.example                  Daftar Config Vars (dibuat otomatis dari config.py)
├── Dockerfile · docker-compose.yml
├── requirements.txt · requirements-music.txt · requirements-dev.txt
├── README.md · CONTRIBUTING.md · NOTICE
└── LICENSE                       Tambahkan lewat template GitHub (AGPL-3.0)
```

## Daftar uji sebelum rilis pertama

- [ ] Docker image ter-build di CI (x86) dan di VM Oracle A1 (ARM), termasuk py-tgcalls.
- [ ] Keempat bot login dan melapor ke grup log; ringkasan start benar.
- [ ] Stiker: gambar, video, GIF jadi stiker; `/kang` membuat dan mengisi pack; `/audiostiker` dan `/addstiker`.
- [ ] File Store: simpan file, buka link dari akun lain, `/batch`, `/revoke`, force-sub, auto-delete setelah restart.
- [ ] Guard: captcha (tekan dan tidak tekan), flood, link, kata terlarang, warn sampai ban, `/settings`, `/gban`.
- [ ] Music: `/play` di grup dan `/cplay` di channel dari server Oracle; `/skip`, `/stop`, keluar otomatis; `/setcookies`.
- [ ] Tombol Deploy to Oracle Cloud dari akun Oracle baru; `/update` memasang rilis baru.

## Aturan kerja

- Kerjakan perubahan di branch sendiri lalu gabungkan ke `main` lewat pull request setelah CI lolos.
- Rilis = tag versi (`v1.0.0`, `v1.0.1`, ...). Tombol deploy dan `/update` mengambil tag terbaru, bukan isi `main`.
- Variabel baru selalu ditambahkan di `botplatform/config.py`, lalu `.env.example` dibuat ulang.
