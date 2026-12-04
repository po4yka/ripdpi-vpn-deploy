package terraform.policy.no_secrets_in_user_data

server_resource_types := {
  "upcloud_server",
  "hcloud_server",
  "vultr_instance",
  "scaleway_instance_server",
}

secret_pattern := `(?im)(^\s*-?\s*"?[a-z0-9_]*(password|passwd|token|api_key|auth_key|secret)"?\s*[:=]\s*"?[^\s"]{6,}|-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----|AGE-SECRET-KEY-(PQ-)?1[0-9A-Z]{20,}|tskey-[A-Za-z0-9-]{10,}|vless:/{2}[^\s"]+@)`

deny[msg] {
  rc := input.resource_changes[_]
  server_resource_types[rc.type]
  user_data := rc.change.after.user_data
  is_string(user_data)

  user_data != null
  user_data != ""

  regex.match(secret_pattern, user_data)

  msg := sprintf(
    "resource %q (%s): user_data appears to contain a plaintext secret (matched pattern %q); use templatefile() placeholders or SOPS-encrypted values passed via Ansible",
    [rc.address, rc.type, secret_pattern],
  )
}

deny[msg] {
  rc := input.resource_changes[_]
  server_resource_types[rc.type]
  user_data_map := rc.change.after.user_data
  is_object(user_data_map)
  some key
  user_data := user_data_map[key]
  is_string(user_data)
  regex.match(secret_pattern, user_data)

  msg := sprintf(
    "resource %q (%s): user_data[%q] appears to contain a plaintext secret (matched pattern %q); use templatefile() placeholders or SOPS-encrypted values passed via Ansible",
    [rc.address, rc.type, key, secret_pattern],
  )
}
