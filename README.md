# Decentralized Spectrum Sharing Platform

A spectrum exchange web application for managing offers, buyer bids, leases, analytics, and blockchain escrow workflows. Spectrum listings are software records; they do **not** grant licensed radio-frequency rights or control physical transmission.

## Deploy the web application

The Docker Compose setup runs the web app, API, PostgreSQL database, a local Hardhat network, and a keeper service on one machine. The keeper deploys the current contract if needed, finalizes ended auctions, and releases escrow after lease end. Create a `.env` file from `.env.example`, replace both placeholder secrets with private random values, then run:

```powershell
docker compose up --build -d
```

Open `http://localhost:8080`, create owner and buyer accounts, and link each to its MetaMask wallet by signing the verification message in **Dashboard**. The keeper deploys the current contract on first start and publishes its address to the app. In **Blockchain**, authorize the owner wallet, register spectrum, and create a listing. Buyers filter auctions, bid, and winning buyers create leases from **Marketplace**. The local keeper handles auction finalization and escrow release while Docker Compose is running. Listing availability dates are enforced by the contract.

To deploy manually while running the services outside Docker Compose:

```powershell
docker compose exec blockchain npx hardhat compile
docker compose exec blockchain npx hardhat run scripts/deploy.js --network localhost
```

In this manual setup, paste the printed address into **Blockchain → Deployed contract address**. This manual deployment does not start the keeper. The Hardhat chain is bound to this computer only and resets if its container is recreated. The Compose keeper uses a local development account and is for demonstration only. A public site needs HTTPS, protected secrets, backups, monitored keeper operations, an external production blockchain RPC, and independent contract review before real funds or spectrum services are considered.

## Quick start (Windows PowerShell)

Requirements: Node.js 20+, Python 3.11+. Open four PowerShell windows in this folder.

1. Blockchain: `cd blockchain; npm install; npx hardhat compile; npx hardhat node`
2. Deploy in another window: `cd blockchain; npx hardhat run scripts/deploy.js --network localhost` and paste the printed address into the Blockchain page.
3. API: `cd backend; py -m venv .venv; .\.venv\Scripts\Activate.ps1; pip install -r requirements.txt; uvicorn app.main:app --reload`
4. Web app: `cd frontend; npm install; npm run dev` then open the shown Vite URL.

The development API uses SQLite and seeds sample owner/buyer accounts (`owner@demo.example.com` or `buyer@demo.example.com`, password `demo1234`). The Docker deployment uses PostgreSQL and starts without sample accounts; create owner and buyer accounts from the sign-up page. For MetaMask, add Hardhat Local with chain ID 31337 and RPC `http://127.0.0.1:8545`, then import a local account printed by Hardhat. In the Compose setup, the keeper deploys the contract and the app loads its address automatically; in the manual setup, paste the address printed by the deployment command into the Blockchain page. Hardhat ETH has no monetary value.

## What works

- Account registration and login with owner and buyer roles; dashboards read auction, bid, spectrum, and lease activity from the contract.
- Marketplace filters for frequency, location, bandwidth, minimum/maximum ETH bid, and listing availability duration. The marketplace shows minimum bids, current top bids, and bid counts.
- Owner registration/listing and buyer bid/lease forms call the Solidity contract; wallet roles, bid amounts, winner identity, availability, and lease overlap are checked.
- Lease pages show on-chain leases for the linked wallet, including dates, counterparties, escrow, and payment state.
- Analytics show on-chain auction, bid, lease, availability schedule, escrow release, and buyer fairness data.
- A chain-history page that reads registration, listing, bid, auction, lease, release, and cancellation events from the connected local contract.
- Solidity owner authorization, owner-controlled listings with availability windows, highest-bid settlement, per-resource overlap checks, winner-only escrow leases funded by the already-locked winning bid (no second charge), permissionless post-expiry payment release to the owner, and cancellation refunds.
- Wallets are linked to app accounts through signed one-time challenges. Security tests cover unauthorized claims/listing, owner self-bids, auction deadlines, lease overlap, incorrect winner/payment, wallet-signature replay, duplicate wallet linking, and unauthorized payment release.

Account credentials and profiles are stored in the application database. Marketplace auctions, bids, leases, and escrow use the Solidity contract. The keeper triggers finalization and release, protected by contract time checks. If the keeper stops, a participant can finalize after the deadline and anyone can trigger payment release after expiry. Hardhat ETH is a development token with no monetary value.

## Architecture

```mermaid
flowchart LR
  UI[React + Vite] -->|REST| API[FastAPI]
  API --> DB[(SQLite / PostgreSQL)]
  UI -->|MetaMask / ethers| EVM[Local Hardhat EVM]
  EVM --> C[Solidity marketplace + leases + escrow]
```

```mermaid
sequenceDiagram
  participant O as Owner wallet
  participant C as Contract
  participant B as Buyer wallet
  participant K as Local keeper
  O->>C: registerSpectrum, listSpectrum
  B->>C: placeBid
  K->>C: closeAuction after deadline
  B->>C: createLease with winning bid value
  C->>C: reject overlapping interval for same spectrum
  K->>C: releasePayment after lease ends
```

## API and demo

Swagger UI: `http://127.0.0.1:8000/docs`. Endpoints include `/auth/register`, `/auth/login`, `/me`, `/listings`, `/listings/{id}/bids`, `/leases`, `/analytics`. Reset the SQLite demo database by stopping the API and deleting `backend/spectrum.db`; seeded records are recreated on start.

## Tests

`cd blockchain; npm test`

`cd backend; py -m pip install -r requirements.txt; py -m pytest`

`cd simulation; py -m pytest`

## Security attack demonstration

`SECURITY_ATTACK.md` explains four local attack scenarios, their impact, and the mitigations. Run `cd blockchain; npm test` for reentrancy, unauthorized-claim, and bid-manipulation demonstrations; run `cd backend; .\.venv\Scripts\python.exe -m pytest -q` for wallet-signature replay and duplicate-claim checks. The vulnerable escrow is not used by the app or deployed by Docker Compose.

## Limits

This single-host deployment runs the application, API, PostgreSQL, a local Hardhat chain, and an automated keeper. Chain history reads events from that node directly; it is not a durable indexer, and recreating the Hardhat container resets its history. App login uses password/JWT sessions; linking a wallet proves account control for marketplace actions. The keeper relies on the local development account and must be monitored in a real production deployment. Smart contracts have not been independently audited. Spectrum records do not grant regulatory rights or control radio equipment or transmission.

The contract allows only the deploying administrator and wallet addresses explicitly authorized by that administrator to register spectrum. To add an owner, connect the deployer account in the Blockchain page, authorize that owner wallet, then switch MetaMask to the authorized wallet before registering. The Compose keeper deploys the current contract version automatically when the local chain starts without a saved deployment address. Recreating the Hardhat container resets its history and requires new local owner authorization and listings.

## Screenshots

Run the web app locally to capture screenshots.
