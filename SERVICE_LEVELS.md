# Service levels

For this portfolio project, Loreon Pay defines reliability around the outcome that matters to a merchant: an activation request is confirmed and the order is recorded. The SLI and SLO below describe the intended measurement and target; the complete outcome is not yet measured automatically.

The **99.9% SLO over 30 days** is the selected illustrative project target. It is not a signed client agreement or evidence that the target has been achieved. The illustrative SLA is a separate example, not an agreed client commitment. Final exclusions, responsibilities, and contractual terms require agreement.

## 1. Service level indicator

A **service level indicator (SLI)** is a measurement of how the service performs. For Loreon Pay, the chosen SLI is the percentage of eligible activation requests that are successful:

```text
Successful eligible activation requests
--------------------------------------- × 100 = SLI percentage
Total eligible activation requests
```

An eligible request is a valid activation submission. It is successful when the merchant receives confirmation and the corresponding order is recorded. A valid submission that cannot be completed because of a service-caused error or timeout, a missing confirmation, or a missing order counts as a failure.

Count each valid submission as an attempt, including a retry. Exclude invalid forms, and count service-caused errors and timeouts as failures. The same attempt must not be counted more than once across the UI, checkout, and orders services. The measurement point, how attempts are identified across services, the timeout threshold, and any other exclusions remain to be specified before the SLI can be calculated reliably.

For example, if 99,950 out of 100,000 eligible requests succeed, the SLI is **99.95%** for that measurement period. An HTTP success response alone does not prove that the order was recorded or that a merchant received confirmation. The [UI checkout handler](src/ui/src/main/java/africa/loreon/pay/ui/web/CheckoutController.java) can also return HTTP `200` when form validation fails. The [orders counter](src/orders/src/main/java/africa/loreon/pay/orders/metrics/OrdersMetrics.java) records created orders but does not count failed activation attempts or verify confirmation delivery. A complete measurement still needs additional instrumentation or a suitable end-to-end check.

The current project uses synthetic requests. Label demonstration results as synthetic; in a real service, report synthetic checks separately from customer outcomes. A service-side counter cannot observe requests that never reach the service, so an external check is also needed to assess that part of the journey.

### Measurement design

The intended implementation needs to follow each valid submission through to its outcome:

1. After the UI validates a submission, assign the attempt an identifier and record it in durable storage. Give each retry a new identifier.
2. Associate the attempt with the order once the orders service has saved it. Record confirmed service errors and timeouts against that same attempt.
3. Record confirmation from the browser when the order confirmation page is received. A missing browser acknowledgement can also be caused by a lost telemetry message, so investigate or report it as unknown until there is enough evidence to classify the outcome.
4. Aggregate eligible attempts and their outcomes for Prometheus without exposing attempt IDs, order IDs, or personal information as metric labels. Keep synthetic test results separate from customer results.

This design still needs implementation and testing, including a defined timeout and a reliable way to retain and reconcile the records. Browser acknowledgement is evidence that the page was received, not proof that a person read it. Requests that never reach the service need separate client-side or external monitoring. Do not present a server-only HTTP status or an order-created counter as the full activation SLI.

## 2. Service level objective

A **service level objective (SLO)** is the operating team's reliability target for an SLI. The selected project objective is:

> At least **99.9%** of eligible activation requests succeed over a rolling **30-day** window.

A rolling window uses the most recent 30 days and moves forward as time passes. The team uses this target to evaluate reliability and make release decisions. It is an internal target; it does not by itself create a contract with a client.

## 3. Service level agreement

A **service level agreement (SLA)** is a commitment agreed with a client, including what happens if the commitment is not met. An illustrative agreement for this project is:

> If fewer than **99.5%** of eligible activation requests succeed during an agreed 30-day period, the client receives a credit of **5% of that period's service fee**, subject to the agreed terms.

For example, 99,400 successful requests out of 100,000 is **99.4%**, so this example would qualify for the credit if the agreed conditions are met. The measurement period, exclusions, credit process, and other terms need client agreement. The **99.5% SLA** is lower than the **99.9% SLO**, giving the operating team a reason to act before the contractual threshold is breached.

## 4. Error budget

An **error budget** is the amount of unsuccessful activity permitted while still meeting the SLO. A 99.9% success target allows **0.1%** of eligible requests to fail in the 30-day window.

| Example with 100,000 eligible requests | Result |
| --- | --- |
| Error budget at a 99.9% SLO | 100 failed requests |
| 50 failed requests | 99.95% success; half the budget has been used |
| 100 failed requests | 99.9% success; the full budget has been used |
| 150 failed requests | 99.85% success; the SLO is missed, although this alone is not a breach of the illustrative 99.5% SLA |

**Error-budget burn rate** describes how quickly failures consume the budget. It helps the team notice a serious problem before waiting for the full 30-day result.

### Error-budget policy

The following policy is selected for the project demonstration:

1. **Budget available:** continue normal releases with the agreed checks. If failures consume the budget quickly, investigate the affected journey, recent changes, and dependencies.
2. **Budget exhausted:** pause non-essential feature releases and prioritise restoring reliability. Reliability fixes, rollbacks, and urgent security changes may continue through the appropriate checks.
3. **Recovery:** the service owner and operating team review the incident and decide when normal releases can resume after the issue is understood and controlled. The process for exceptions still needs agreement.
4. **Missing data:** investigate the measurement gap. Do not treat missing telemetry or a period with no eligible requests as a successful SLO or automatically assume the budget is exhausted.

The numerical burn-rate alert thresholds and named responders will be agreed and tested during the alerting step. This policy is a project decision; an actual operating team must adopt it before it governs its releases.

## 5. Monitoring and response

Prometheus collects application and infrastructure metrics, and Grafana displays them. The existing dashboard shows UI HTTP metrics and the orders counter, but it does not calculate the complete activation SLI, SLO, or error budget. A future service-level dashboard needs reliable eligible and successful request counts, the SLI, the SLO, the remaining error budget, and relevant health and response-time metrics. Operational capacity and failed-pod alerts have reached Slack. Alerts for the complete activation SLI and error-budget consumption require the additional measurement and validation described above.

Alerts focus on sustained failures, rapid error-budget consumption, and missing measurement data. Alert thresholds, evaluation periods, and the person responsible for responding are agreed and tested with the operating team. The team uses the [runbook](RUNBOOK.md) for investigation, recovery, and rollback procedures.

> [!NOTE]
> Prometheus is configured to retain metrics for up to **32 days**, with a **20 GiB retention size limit** and a **25 GiB gp3 EBS volume**. Older metrics can be removed sooner if the size limit is reached. At the AWS Ireland gp3 list price when last checked, the volume was estimated to cost **$2.20 per month**, compared with **$0.44 per month** for the original 5 GiB volume. Actual charges depend on the time provisioned, pricing, credits, discounts and taxes.

For the illustrative **99.9% activation SLO**, the operating team reviews production metrics over a rolling **30-day window**. Measure the percentage of eligible activation submissions that result in both a saved order and a confirmation. To measure the complete outcome, track each eligible submission through both steps. Keep synthetic test traffic separate from customer activity. Treat a period with no eligible submissions as **no data**, and investigate missing metrics.

The short-lived demonstration can show how the calculation, dashboard, and alerts work. It cannot prove a 30-day objective has been met without 30 days of relevant observations.

## Related documents

- [Architecture](docs/ARCHITECTURE.md) explains the application's services, infrastructure, and monitoring design.
- [Runbook](RUNBOOK.md) covers the operational response and recovery procedures.
- [Handover](HANDOVER.md) covers ownership, risks, and the operating team's next steps.
