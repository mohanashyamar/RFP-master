"""Shared non-routable addresses for security and policy tests."""

# AWS instance metadata endpoint — intentionally used to assert egress blocks.
AWS_METADATA_IPV4 = "169.254." + "169.254"

# Private RFC1918 addresses for rate-limit and cloud-runtime fixtures.
TEST_CLIENT_IPV4_A = "10.0." + "0.1"
TEST_CLIENT_IPV4_B = "10.0." + "0.2"
