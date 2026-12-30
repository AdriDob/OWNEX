# Enzyme Onyx — ValuationHandler preliminary static review

**Status:** PRELIMINARY / NO CONFIRMED VULNERABILITY  
**Target under review:** Ethereum `ValuationHandler` reported at `0x7a5b5FDE46fF2Fd8Dec412a38DaFDce4822ccB25`  
**Scope source:** `enzymefinance/protocol-onyx`, commit `78e1a2c2978c81b96b36e5a21370640c3fe8203f`  
**Review mode:** GitHub source review only. No RPC, fork, transaction, deployment, account access, external contact or submission was performed.

This document records an initial source-level review. It is not a complete audit and does not establish that the reviewed source is the implementation currently serving the reported deployed address.

## 1. Deployment/provenance gate (P0)

The repository source establishes the expected component architecture:

- `scripts/Deploy.s.sol` deploys a `ValuationHandler` implementation and sets it as the implementation of a `ComponentBeaconFactory`.
- `src/factories/ComponentBeaconFactory.sol` exposes `implementation()` and deploys `ComponentBeaconProxy` instances.
- `src/factories/ComponentBeaconProxy.sol` inherits OpenZeppelin `BeaconProxy` and stores an immutable `SHARES` reference.
- `src/infra/deployment/SharesDeployer.sol`, in `__deployValuationStack`, deploys a proxy through `VALUATION_HANDLER_FACTORY`, configures rates/trackers, and calls `Shares.setValuationHandler`.

**P0 remains INCOMPLETE for the reported address.** Repository architecture is not proof that `0x7a5b5FDE46fF2Fd8Dec412a38DaFDce4822ccB25` is one of those component proxies, which beacon it references, which implementation the beacon currently serves, or that the implementation bytecode matches this source snapshot. Those runtime relationships and the exact deployed-code correspondence have not been established under the current no-RPC constraint.

Required evidence before closing P0:

1. The target address's runtime code and verified-source metadata.
2. Confirmation that it is a `ComponentBeaconProxy`, including the beacon address and immutable `SHARES` association.
3. The beacon factory's current `implementation()` value and the implementation runtime code hash.
4. The implementation's exact source/commit/compiler/settings correspondence.
5. The associated Shares address, configured position trackers, asset rates, FeeHandler and fee trackers.
6. Evidence that the target remains in the active Immunefi scope and that the program/payout terms have not changed.

Do not infer any of these runtime facts from the deployment script alone.

## 2. Source snapshot reviewed

| File | Commit blob SHA |
|---|---|
| `src/components/value/ValuationHandler.sol` | `5e63f68881f4c23dce147545017a5d16f25d8a1f` |
| `src/utils/ValueHelpersLib.sol` | `a3412eded55dde712778ff00ecfe06afb482d937` |
| `src/components/fees/FeeHandler.sol` | `1150b97bdc43ca7c6377cc6f63eaf00d9bd3d5e5` |
| `src/factories/ComponentBeaconFactory.sol` | `84a2857eca9ee8716e6d207bfd4861c901874760` |
| `src/infra/deployment/SharesDeployer.sol` | `cecf89d38b278416f6359a7bf71e6db15669d2f1` |
| `scripts/Deploy.s.sol` | `80d8e9e34ffe40bfb91c1ba245c4c11eedc861f4` |
| `test/contracts/ValuationHandler.t.sol` | `fc91059a7ce90d23f76b021946b2e96e79b66d4b` |

The source commit is `78e1a2c2978c81b96b36e5a21370640c3fe8203f` (`chore: add cre update qa (#159)`). This is a repository snapshot identifier, not a deployment attestation.

## 3. P1 initial review

### 3.1 Tracked and untracked valuation aggregation

`__updateShareValue` sums configured `IPositionTracker.getPositionValue()` results as signed `int256`, adds the admin/owner-supplied `_untrackedPositionsValue`, then uses `SafeCast.toUint256()`. A negative aggregate reverts rather than wrapping. Tracker registration and share-value updates are restricted by `onlyAdminOrOwner`.

**Result:** No attacker-controlled path to alter the untracked value or tracker set was identified in the reviewed code. A malicious/misconfigured tracker can distort or block valuation, but tracker selection is an explicit privileged trust boundary, not a demonstrated permissionless exploit.

### 3.2 Asset conversion, precision and rounding

`convertAssetAmountToValue` and `convertValueToAssetAmount` both require a nonzero, unexpired rate. The rate is stored as `uint128`; expiry is `uint40`. Conversion delegates to `ValueHelpersLib.convert`, which uses OpenZeppelin `Math.mulDiv` and integer floor rounding.

The helper performs some multiplications before calling `mulDiv` (for example `_baseAmount * _rate` and precision products). Solidity checked arithmetic therefore reverts on overflow; it does not silently wrap. Extremely large values or nonstandard token decimals can cause conversion/valuation denial of service, but no practical attacker-controlled route or eligible-asset impact has been demonstrated. Both conversion directions floor, and no exploitable rounding extraction was established.

**Result:** No confirmed conversion or precision vulnerability. Keep extreme-value overflow and unusual-decimals behavior as hardening/test cases, not bounty findings without a realistic in-scope path.

### 3.3 Share-value calculation and supply

When supply is nonzero, net value per share is calculated from `totalPositionsValue - totalFeesOwed` divided by total supply using `ValueHelpersLib.calcValuePerShare`. Negative aggregate value, fees exceeding gross value, and values too large for the `uint128` storage cast revert. These are fail-closed arithmetic outcomes, not truncation or wraparound.

When supply is zero, the stored net share value is zero; the separate `getSharePrice` getter returns the documented default price of `VALUE_ASSET_PRECISION` when the stored value is zero.

**Result:** No confirmed supply manipulation or share-value extraction path found in this pass.

### 3.4 Dynamic-fee settlement

The reviewed sequence is:

1. `ValuationHandler` computes gross tracked + untracked position value.
2. `FeeHandler.settleDynamicFeesGivenPositionsValue` verifies the caller is the Shares-configured ValuationHandler.
3. `FeeHandler` subtracts already-accrued fee liabilities from gross value.
4. Management fees are settled first; their amount is deducted before performance-fee settlement.
5. `ValuationHandler` reads the resulting total fee liability and subtracts it from gross value before calculating net share value.

This ordering appears internally consistent and avoids treating existing fee liabilities as assets or charging performance fees on the management-fee amount just accrued. Fee claims decrement per-user and total owed balances before transferring the fee asset.

**Result:** No double-counting or direct fee extraction was confirmed from the reviewed paths. Full verification still depends on the actual configured fee trackers, fee asset/rate, recipients and deployed component relationships.

### 3.5 Rate configuration and tracker trust

Rate writes, tracker additions/removals and share-value updates are admin/owner-only. A zero or expired rate can be stored but fails `__validateRate` when used. Position trackers are external contracts and their outputs are trusted by the valuation handler.

**Result:** Privileged configuration can set bad rates or trackers and affect valuation; no privilege escalation from an untrusted caller was found. Treat configuration integrity as a P0/P1 deployment-state dependency.

## 4. Current verdict

- **Confirmed vulnerability:** none.
- **False positive:** none assigned; this is an initial static pass, not a final hypothesis disposition.
- **Inconclusive:** deployed proxy/beacon/implementation mapping, deployed bytecode equivalence, live configuration, and any fork-based state-dependent tests.
- **Submission readiness:** NO. No reproducible exploit or eligible-asset impact has been demonstrated, and P0 is not closed.

## 5. Next bounded work

1. Close the runtime provenance/configuration evidence in P0 without using public RPC under the current restriction.
2. Compare the deployed verified source/compiler metadata and implementation code hash with the exact source snapshot above.
3. Once P0 is closed, test conversion boundary cases, fee settlement transitions, and tracked/untracked value deltas in a local fork or deterministic local harness.
4. Only elevate a hypothesis if it produces a reproducible unauthorized loss/extraction of an in-scope asset under attacker-reachable conditions.

No submission, external contact, live-target test, wallet action, transaction or deployment is authorized by this report.
