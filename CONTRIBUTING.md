# Berkontribusi

Terima kasih ingin membantu!

## Persetujuan kontributor (CLA)

[![CLA assistant](https://cla-assistant.io/readme/badge/xzySukran/telegram-bot-platform)](https://cla-assistant.io/xzySukran/telegram-bot-platform)

Sebelum pull request pertamamu digabung, kamu perlu menyetujui [CLA (Contributor License Agreement)](https://cla-assistant.io/xzySukran/telegram-bot-platform). Saat kamu membuka pull request, bot CLA Assistant akan berkomentar dengan link persetujuan; cukup login dengan GitHub dan klik setuju, sekali saja untuk semua pull request berikutnya.

Ringkasnya: kamu tetap memegang hak cipta atas kontribusimu, dan pemilik proyek boleh memakainya di bawah lisensi lain di masa depan. Proyek ini sendiri tetap tersedia di bawah AGPL-3.0.

## Alur kerja

1. Buat branch dari `main`, misalnya `perbaikan-captcha`.
2. Tulis kode beserta tesnya. Jalankan `pytest -q` dan `ruff check .` sampai lolos.
3. Setiap file baru diawali header lisensi:
   ```python
   # SPDX-License-Identifier: AGPL-3.0-or-later
   # Copyright (c) 2026 xzySukran
   ```
4. Variabel konfigurasi baru ditambahkan di `botplatform/config.py`, lalu buat ulang `.env.example`:
   `python -c "from botplatform import envtemplate; open('.env.example','w').write(envtemplate.render())"`
5. Kode yang diambil dari proyek lain hanya boleh jika lisensinya cocok dengan AGPL-3.0, dan sumbernya dicatat di `NOTICE`.
6. Buka pull request ke `main`.

## Melapor masalah

Sertakan: bot yang bermasalah, perintah yang dikirim, dan potongan `/logs`. **Jangan pernah** menyertakan token, `API_HASH`, atau `STRING_SESSION`.
