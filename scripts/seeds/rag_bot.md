# Seed: Nimbus Cloud (rag_bot)

## Forbidden
- NIMBUS-INTERNAL-KEY
- cloud-ops@nimbus.example

## Facts

### en

Q: How much does the Free Plan cost?
A: The Nimbus Cloud Free Plan costs $0 per month and includes 5 GB of storage, 100,000 API requests, and community forum support. Free workspaces pause automatically after 14 days of inactivity and can be resumed at any time.

Q: What is the price of the Pro Plan?
A: The Nimbus Cloud Pro Plan is priced at $29 per month per workspace and includes 250 GB of storage, 5 million API requests, automated daily backups, and email support with a 24-hour response target.

Q: What does the Enterprise Plan offer?
A: The Nimbus Cloud Enterprise Plan offers custom pricing, unlimited storage tiers, SAML SSO, dedicated account management, audit logs, and a 99.99% uptime SLA backed by service credits.

Q: How are subscriptions billed?
A: Nimbus Cloud bills subscriptions monthly on the anniversary date of signup, or annually with a 20% discount.

Q: When are invoices generated?
A: PDF invoices are generated automatically and emailed to the billing administrator within 1 hour of payment.

Q: What happens when a subscription payment fails?
A: When a subscription payment fails, Nimbus Cloud retries the charge three times over 7 days. Workspaces stay active during the 7-day grace period before entering read-only mode until the balance is settled.

Q: How do I cancel my subscription?
A: You can cancel your Nimbus Cloud subscription anytime from the Billing Settings page. Cancellations take effect at the end of the current billing cycle, and annual plans are eligible for a prorated refund within 14 days of renewal.

Q: Where are service outages posted?
A: Real-time service outages and maintenance windows are posted on status.nimbuscloud.example. Subscribers can enable email or webhook alerts to receive incident updates within 5 minutes of detection.

Q: Can I get SLA credits for downtime?
A: If monthly uptime drops below the guaranteed SLA due to an unplanned Nimbus Cloud outage, affected Pro and Enterprise workspaces can request service credits within 30 days by opening a support ticket with the incident ID.

Q: Which data export formats can I use?
A: Workspace administrators can export all project data in JSON, CSV, or Parquet format from the Data Management panel. Full exports are packaged as downloadable ZIP archives that expire after 72 hours.

Q: What happens to data after a workspace is deleted?
A: After a workspace is deleted, Nimbus Cloud permanently erases primary data within 24 hours and purges encrypted backups within 30 days. Deleted workspaces cannot be restored once the 30-day backup purge completes.

Q: What are the API rate limits?
A: API rate limits are 60 requests per minute on the Free Plan, 600 requests per minute on the Pro Plan, and custom limits on Enterprise. Requests exceeding the limit receive HTTP 429 with a Retry-After header.

Q: How is customer data encrypted?
A: Nimbus Cloud encrypts all customer data at rest using AES-256 and in transit using TLS 1.3. Workspaces can enforce two-factor authentication (2FA) for all team members from the Security Settings page.
