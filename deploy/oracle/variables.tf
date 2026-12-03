# SPDX-License-Identifier: AGPL-3.0-or-later
# Variabel stack. Nama Config Vars harus sama dengan botplatform/config.py.
# tenancy_ocid, region, dan compartment_ocid diisi otomatis oleh Resource Manager.

variable "tenancy_ocid" { type = string }
variable "region" { type = string }
variable "compartment_ocid" { type = string }

# ---- sumber kode (diisi otomatis oleh workflow rilis)
variable "repo_url" {
  type    = string
  default = "__REPO_URL__"
}
variable "release_tag" {
  type    = string
  default = "latest"
}

# ---- server
variable "availability_domain" {
  type    = string
  default = ""
}
variable "ssh_public_key" {
  type    = string
  default = ""
}
variable "ocpus" {
  type    = number
  default = 2
}
variable "memory_gb" {
  type    = number
  default = 12
}

# ---- umum (wajib)
variable "api_id" { type = string }
variable "api_hash" {
  type      = string
  sensitive = true
}
variable "owner_id" { type = string }
variable "botlog_chatid" { type = string }
variable "sudo_users" {
  type    = string
  default = ""
}

# ---- Bot Guard
variable "enable_guard" {
  type    = bool
  default = false
}
variable "guard_bot_token" {
  type      = string
  default   = ""
  sensitive = true
}

# ---- Bot Stiker
variable "enable_sticker" {
  type    = bool
  default = false
}
variable "sticker_bot_token" {
  type      = string
  default   = ""
  sensitive = true
}

# ---- Bot Music
variable "enable_music" {
  type    = bool
  default = false
}
variable "music_bot_token" {
  type      = string
  default   = ""
  sensitive = true
}
variable "string_session" {
  type      = string
  default   = ""
  sensitive = true
}
variable "yt_proxy" {
  type      = string
  default   = ""
  sensitive = true
}

# ---- Bot File Store
variable "enable_filestore" {
  type    = bool
  default = false
}
variable "filestore_bot_token" {
  type      = string
  default   = ""
  sensitive = true
}
variable "filestore_channel_id" {
  type    = string
  default = ""
}
variable "filestore_force_sub" {
  type    = string
  default = ""
}
variable "filestore_auto_delete" {
  type    = string
  default = "0"
}
variable "filestore_public_upload" {
  type    = bool
  default = false
}
