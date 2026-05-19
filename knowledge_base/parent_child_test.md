# Information Security and Compliance
Our organization maintains a comprehensive security posture across all departments.

## Logging and Monitoring
All access to production systems must be heavily audited.
Engineers must connect via the Bastion Host. 

### Data Retention Rules
The proxy logs and audit trails are kept for exactly 90 days in cold storage.
If any single log file exceeds 5GB, it is rotated automatically and an alert is sent.
