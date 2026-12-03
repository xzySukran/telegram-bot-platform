# SPDX-License-Identifier: AGPL-3.0-or-later

output "public_ip" {
  description = "IP publik server bot"
  value       = oci_core_instance.bot.public_ip
}

output "ssh_command" {
  description = "Perintah SSH (hanya jika kunci SSH diisi)"
  value       = var.ssh_public_key != "" ? "ssh ubuntu@${oci_core_instance.bot.public_ip}" : "SSH tidak diaktifkan"
}

output "next_step" {
  description = "Langkah berikutnya"
  value       = "Tunggu 5-10 menit, lalu cek ringkasan bot aktif di grup log (BOTLOG_CHATID)."
}
