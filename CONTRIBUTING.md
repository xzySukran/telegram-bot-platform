# Berkontribusi

Terima kasih ingin membantu!

## Persetujuan kontributor (CLA)

Sebelum pull request pertamamu digabung, kamu perlu menyetujui CLA (Contributor License Agreement) lewat [CLA Assistant](https://cla-assistant.io/). Bot CLA Assistant akan mengomentari pull request-mu dengan link persetujuan. CLA memberi pemilik proyek hak memakai kontribusimu di bawah lisensi lain di masa depan, sementara proyek ini tetap tersedia di bawah AGPL-3.0.

> Untuk pemilik repo: pasang CLA Assistant di https://cla-assistant.io/ untuk repo ini dan pilih teks CLA yang akan dipakai.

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
