provider "porkbun" {
  # Credentials come from environment variables - never put them in tfvars or state.
  #   PORKBUN_API_KEY, PORKBUN_SECRET_API_KEY
  # Use keys limited to the managed domains, to read (plan) or DNS (apply)
  # permission and to the egress proxy address; calls go through HTTPS_PROXY.
}
