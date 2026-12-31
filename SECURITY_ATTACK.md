# Security attack demonstrations

The lab contains four local attack scenarios. One deliberately vulnerable escrow demonstrates a successful exploit; the other three send attacker actions against the real app/contract defenses and confirm they are rejected.

## Attack and effect

The lab reproduces a reentrancy attack against a deliberately vulnerable escrow. The escrow sends funds to the caller before clearing the caller's recorded balance. The attacker's receiver calls `withdraw` again during that payment, repeatedly collecting the same deposit. In the automated local test, the victim deposits 5 ETH and the attacker deposits 1 ETH; the attack drains all 6 ETH into the attacker contract.

This vulnerable escrow is isolated in `blockchain/contracts/security-lab/ReentrancyLab.sol`. It is not referenced by the app, Compose keeper, or deployment script, and must never be deployed.

## Unauthorized spectrum claim

An unapproved wallet tries to register spectrum under its own name and tries to authorize itself as an owner. Without access control, it could publish a false listing and mislead bidders. The test confirms both calls revert and the attacker remains unauthorized. The contract restricts owner registration to administrator-approved wallets.

## Auction bid manipulation

The test attacker tries to self-bid as the owner, bid below the reserve, and bid after the deadline. If accepted, self-bids could distort the price, low bids could bypass the reserve, and late bids could undermine the auction deadline. All three attempts revert; the buyer’s valid bid remains the recorded winner. The contract checks bidder identity, reserve/highest bid, and the deadline.

## Wallet-signature replay

The API test submits an already-used signed wallet challenge again, then tries to claim the same wallet from a second account. A vulnerable link flow could reuse captured proof or associate one wallet with conflicting accounts. The replay is rejected with HTTP 400 and the duplicate claim with HTTP 409. Challenges are one-time, short-lived, and tied to the signed-in account.

## Fix and verification

The marketplace's real `releasePayment` marks the lease as released before transferring funds and uses a reentrancy guard. The companion test makes the lease owner a receiver that attempts the same recursive call. The reentry fails, the owner receives exactly the escrow amount once, and a second release is rejected.

From the project root, run `cd blockchain; npm test` for the three contract-side demonstrations, then `cd backend; .\\.venv\\Scripts\\python.exe -m pytest -q` for the wallet-signature replay test. The vulnerable exploit's drain and each rejected attack are asserted by tests.

## Resolution plan

Keep checks-effects-interactions ordering and the reentrancy guard on every escrow withdrawal/refund path. Keep the regression test in the contract test suite, review any future external-call changes, and obtain an independent audit before considering real funds. This lab demonstrates the bug locally; no public deployment is needed.

For a production release, also replace the resettable local chain with a supported network, preserve chain events in a durable indexer/database, add HTTPS and monitored operations, and complete an independent contract audit. Those steps are not part of this local attack lab.

## Scope

This attack concerns smart-contract escrow only. The local test uses Hardhat development ETH, not real assets. Spectrum listings still do not enforce regulatory rights or control physical radio equipment.
