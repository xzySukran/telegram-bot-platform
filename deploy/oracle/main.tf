# SPDX-License-Identifier: AGPL-3.0-or-later
# Stack Oracle Cloud untuk tombol Deploy to Oracle Cloud.
# Membuat jaringan + 1 VM Ampere A1 (Always Free: maks 2 OCPU + 12 GB),
# lalu cloud-init memasang Docker dan menjalankan semua bot.

terraform {
  required_version = ">= 1.2"
  required_providers {
    oci = {
      source = "oracle/oci"
    }
  }
}

provider "oci" {
  region = var.region
}

data "oci_identity_availability_domains" "ads" {
  compartment_id = var.tenancy_ocid
}

data "oci_core_images" "ubuntu" {
  compartment_id           = var.compartment_ocid
  operating_system         = "Canonical Ubuntu"
  operating_system_version = "24.04"
  shape                    = "VM.Standard.A1.Flex"
  sort_by                  = "TIMECREATED"
  sort_order               = "DESC"
}

locals {
  availability_domain = (
    var.availability_domain != "" ? var.availability_domain
    : data.oci_identity_availability_domains.ads.availability_domains[0].name
  )

  # Isi .env. Bot yang tidak dicentang dikosongkan agar tidak menyala.
  env = {
    API_ID                  = var.api_id
    API_HASH                = var.api_hash
    OWNER_ID                = var.owner_id
    BOTLOG_CHATID           = var.botlog_chatid
    SUDO_USERS              = var.sudo_users
    GUARD_BOT_TOKEN         = var.enable_guard ? var.guard_bot_token : ""
    STICKER_BOT_TOKEN       = var.enable_sticker ? var.sticker_bot_token : ""
    MUSIC_BOT_TOKEN         = var.enable_music ? var.music_bot_token : ""
    STRING_SESSION          = var.enable_music ? var.string_session : ""
    YT_PROXY                = var.enable_music ? var.yt_proxy : ""
    FILESTORE_BOT_TOKEN     = var.enable_filestore ? var.filestore_bot_token : ""
    FILESTORE_CHANNEL_ID    = var.enable_filestore ? var.filestore_channel_id : ""
    FILESTORE_FORCE_SUB     = var.enable_filestore ? var.filestore_force_sub : ""
    FILESTORE_AUTO_DELETE   = var.enable_filestore ? var.filestore_auto_delete : "0"
    FILESTORE_PUBLIC_UPLOAD = var.filestore_public_upload ? "true" : "false"
  }
  # Nilai diberi kutip tunggal: dibaca apa adanya oleh python-dotenv.
  env_file = join("\n", [for k, v in local.env : "${k}='${replace(trimspace(v), "'", "")}'"])

  user_data = templatefile("${path.module}/cloud-init.yaml", {
    env_b64     = base64encode(local.env_file)
    repo_url    = var.repo_url
    release_tag = var.release_tag
    music       = var.enable_music
  })
}

resource "oci_core_vcn" "bot" {
  compartment_id = var.compartment_ocid
  cidr_blocks    = ["10.0.0.0/16"]
  display_name   = "botplatform-vcn"
  dns_label      = "botvcn"
}

resource "oci_core_internet_gateway" "bot" {
  compartment_id = var.compartment_ocid
  vcn_id         = oci_core_vcn.bot.id
  display_name   = "botplatform-igw"
  enabled        = true
}

resource "oci_core_route_table" "bot" {
  compartment_id = var.compartment_ocid
  vcn_id         = oci_core_vcn.bot.id
  display_name   = "botplatform-rt"

  route_rules {
    destination       = "0.0.0.0/0"
    destination_type  = "CIDR_BLOCK"
    network_entity_id = oci_core_internet_gateway.bot.id
  }
}

# Semua bot hanya membuka koneksi keluar. Port masuk hanya SSH, dan itu pun
# hanya jika kunci SSH diisi.
resource "oci_core_security_list" "bot" {
  compartment_id = var.compartment_ocid
  vcn_id         = oci_core_vcn.bot.id
  display_name   = "botplatform-sl"

  egress_security_rules {
    destination = "0.0.0.0/0"
    protocol    = "all"
  }

  dynamic "ingress_security_rules" {
    for_each = var.ssh_public_key != "" ? [1] : []
    content {
      protocol = "6"
      source   = "0.0.0.0/0"
      tcp_options {
        min = 22
        max = 22
      }
    }
  }
}

resource "oci_core_subnet" "bot" {
  compartment_id             = var.compartment_ocid
  vcn_id                     = oci_core_vcn.bot.id
  cidr_block                 = "10.0.1.0/24"
  display_name               = "botplatform-subnet"
  dns_label                  = "botsub"
  route_table_id             = oci_core_route_table.bot.id
  security_list_ids          = [oci_core_security_list.bot.id]
  prohibit_public_ip_on_vnic = false
}

resource "oci_core_instance" "bot" {
  compartment_id      = var.compartment_ocid
  availability_domain = local.availability_domain
  display_name        = "botplatform"
  shape               = "VM.Standard.A1.Flex"

  shape_config {
    ocpus         = var.ocpus
    memory_in_gbs = var.memory_gb
  }

  source_details {
    source_type             = "image"
    source_id               = data.oci_core_images.ubuntu.images[0].id
    boot_volume_size_in_gbs = 50
  }

  create_vnic_details {
    subnet_id        = oci_core_subnet.bot.id
    assign_public_ip = true
  }

  metadata = merge(
    { user_data = base64encode(local.user_data) },
    var.ssh_public_key != "" ? { ssh_authorized_keys = var.ssh_public_key } : {},
  )

  # Mengubah isian form lalu Apply ulang TIDAK membuat VM baru (data bot
  # tetap aman). Ubah pengaturan bot lewat /setvar di Telegram.
  lifecycle {
    ignore_changes = [metadata, source_details]
  }
}
