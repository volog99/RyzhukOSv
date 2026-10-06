# Remote Training Governance

RyzhukOS recognises remote_gpu as a Model Lab executor. Recognition does not grant execution.

## Required controls
1. Training recipe must be remote_gpu.
2. Dataset must pass existing Model Lab preflight.
3. Compute routing must select remote capacity when local capacity is insufficient.
4. A valid RemoteComputeLease is mandatory.
5. The lease controls provider, instance, expiry, budget and allowlisted operations.
6. SSH requires known-host verification; RunPod requires an explicit API endpoint/token.
7. Remote execution must return a structured result containing a SHA-256 artifact hash before an artifact can become Candidate.
8. Candidate still follows golden evaluation, independent review, Release Gate and owner approval.
9. Production remains read-only; remote compute cannot mutate production.

## Current boundary
The recipe contract and governance layer are enabled. Arbitrary remote command execution is deliberately not exposed through the public Model Lab API. Provider execution remains behind the existing RemoteExecutor/provider adapters and explicit leases.

## Cost
No additional infrastructure cost is introduced. Remote GPU costs occur only when an explicit provider lease is created and used.
