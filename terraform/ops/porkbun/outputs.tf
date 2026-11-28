output "record_ids" {
  description = "Porkbun record ID for each managed record key; adoption compares them with the reviewed import set."
  value       = { for key, record in porkbun_dns_record.this : key => record.id }
}
