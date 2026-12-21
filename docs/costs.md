# Single-host CPU demo budget

These are **projections in USD**, checked on 2026-12-21. Hosting remains pending.
There is no hosted run, provider invoice, observed charge, billing-lag measurement
or deletion receipt. No credits or discounts were applied. Tax, staff time,
registry storage and CI minutes are outside these host estimates.

The example uses one DigitalOcean Basic bundled Droplet in
[Singapore, SGP1](https://docs.digitalocean.com/platform/regional-availability/),
running PostgreSQL and the educational CPU provider. Confirm inventory and
current prices before approval. The [published 4 GiB plan](https://www.digitalocean.com/pricing/droplets)
includes two shared vCPUs, 80 GiB SSD and 4,000 GiB monthly outbound transfer.
[Bundled CPU billing](https://docs.digitalocean.com/products/droplets/details/pricing/)
caps compute at 672 hours per billing month. The monthly estimate assumes
730 hours within one billing cycle.

| Component | Four-hour demo, then deletion | Always on for one month |
| --- | ---: | ---: |
| Compute | 4 × $0.03571 = $0.14284 | min(730 × $0.03571, $24) = $24 |
| Boot disk | 1 × 80 GiB included = $0 extra | 1 × 80 GiB included = $0 extra |
| [Weekly backup](https://docs.digitalocean.com/products/backups/details/pricing/) | Disabled, 0 × 20% = $0 | 20% × $24 = $4.80 |
| [Reserved IPv4](https://docs.digitalocean.com/products/networking/reserved-ips/details/pricing/) | 1 assigned × $0 = $0 | 1 assigned × $0 = $0 |
| [Egress](https://docs.digitalocean.com/platform/billing/bandwidth/) | 1 GiB within 4,000 × 4/672 = 23.81 GiB, 0 excess × $0.01 = $0 | 25 GiB within 4,000 GiB, 0 excess × $0.01 = $0 |
| External model calls | 0 calls, no provider = $0 | 0 calls, no provider = $0 |
| Logs | Local rotation on included disk, 0 GiB exported = $0 extra | Same, 0 GiB exported = $0 extra |
| **Projected host total** | **$0.14**, rounded at the end | **$28.80** |

For **10,000 successful demo searches**, $0.14284 ÷ 10 = about **$0.0143
per 1,000**. At **1,000,000 successful monthly searches**, $28.80 ÷ 1,000 =
**$0.0288 per 1,000**. These are assumed workloads. No capacity on that host
has been demonstrated. The outbound allowance is pooled across the team.
Other resources may consume it.

A retained [Droplet snapshot](https://docs.digitalocean.com/products/snapshots/details/pricing/)
of 10 GB adds 10 × $0.06 = **$0.60 per month** after deletion. An unassigned
reserved IPv4 can add $5 per month, subject to the provider's $1 threshold.
Remove both if no longer authorized. Powering down a VM does not delete it.
For any approved test, retain UTC start and deletion times, resource IDs,
transfer, backups, snapshots, release of IPs, final inventory, delayed billing
updates and invoice totals. Reconcile the later invoice separately.

## Local measurements

Use the run directory for measured throughput, memory and any board telemetry.
GPU Wh per 1,000 successful operations is sampled board energy divided by
validated completions and multiplied by 1,000. Record the sample interval,
idle treatment, missing samples and any competing load. Without an electricity
tariff there is no currency conversion. Measuring the entire workstation
requires a separate meter. These readings do not change the CPU hosting estimate.
