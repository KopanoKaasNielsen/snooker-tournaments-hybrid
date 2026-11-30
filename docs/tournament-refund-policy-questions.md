# Refund policy questions — no execution authorised

Approved direction: support explicit full/partial refund review requests, recommend full remaining principal for organiser cancellation before commencement, and cap cumulative refunds/reservations by original posted fee principal. These are design constraints, not automatic eligibility or a refund authorisation. Existing Task 04C review amounts consume conservative review headroom only; no money is reserved or paid by those records.

Unresolved decisions:

- Player withdrawal before/after registration deadline or commencement: eligibility, evidence, exact amounts and approving authority.
- Late/partial tournament cancellation, abandoned matches and force majeure.
- Exact partial percentages or amounts for each reason. No default percentage is selected here.
- Administrative/provider charges, whether fees are deductible, and who bears them. No deduction is inferred.
- Chargebacks, payment reversals, insufficient custody after prior payouts, external settlement delays, losses and recovery. No negative player/custody balance or forced debit is permitted to conceal a shortfall.
- Internal wallet return versus external original-payment-method refund, authentication of the destination and provider/custodian confirmation.
- Whether settled refunds can be reversed, who approves disputes, and how duplicate provider callbacks are reconciled.
- When a reviewed refund becomes an approved reservation/liability, when failed/rejected requests release headroom, and how exact original principal is tracked across concurrent operations.
- How sponsorship, prizes and future token allocations affect cancellation liabilities without double allocation.

The proposed contract always names reason, original balanced fee receipt, remaining principal, explicit integer-thebe amount, owner, registration/policy, independent approval, verified source availability, destination, idempotency key and complete audit. It cannot infer these from legacy currency-unknown fees or a standalone debit. Reconciliation reports shortfalls and contradictions; it must not repair balances, create credits or select an unapproved business rule.
