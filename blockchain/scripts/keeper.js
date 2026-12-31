const fs = require("node:fs/promises");
const path = require("node:path");
const { ethers } = require("hardhat");

const artifact = require("../artifacts/contracts/SpectrumMarketplace.sol/SpectrumMarketplace.json");
const addressFile = process.env.CONTRACT_ADDRESS_FILE || "/shared/contract-address.json";
const pause = ms => new Promise(resolve => setTimeout(resolve, ms));

async function getContract(provider, signer) {
  let address;
  try { address = JSON.parse(await fs.readFile(addressFile, "utf8")).address; } catch {}
  if (address && await provider.getCode(address) !== "0x") {
    const existing = new ethers.Contract(address, artifact.abi, signer);
    try { if (await existing.contractVersion() === 3n) return existing; } catch {}
  }
  const deployed = await new ethers.ContractFactory(artifact.abi, artifact.bytecode, signer).deploy();
  await deployed.waitForDeployment();
  address = await deployed.getAddress();
  await fs.mkdir(path.dirname(addressFile), { recursive: true });
  await fs.writeFile(addressFile, JSON.stringify({ address, chainId: String((await provider.getNetwork()).chainId) }));
  console.log(`Deployed SpectrumMarketplace at ${address}`);
  return deployed;
}

async function tick(contract, provider) {
  const block = await provider.getBlock("latest");
  if (!block) return;
  const now = Math.floor(Date.now() / 1000);
  const listingCount = Number(await contract.nextListingId());
  for (let id = 1; id < listingCount; id++) {
    try {
      const listing = await contract.listings(id);
      if (listing.active && !listing.closed && Number(listing.auctionEnd) <= now) {
        await (await contract.closeAuction(id)).wait();
        console.log(`Finalized auction #${id}`);
      }
    } catch (error) { console.error(`Auction #${id}:`, error.shortMessage || error.message); }
  }
  const leaseCount = Number(await contract.nextLeaseId());
  for (let id = 1; id < leaseCount; id++) {
    try {
      const lease = await contract.getLeaseDetails(id);
      if (!lease.released && Number(lease.end) <= now) {
        await (await contract.releasePayment(id)).wait();
        console.log(`Released escrow for lease #${id}`);
      }
    } catch (error) { console.error(`Lease #${id}:`, error.shortMessage || error.message); }
  }
}

async function main() {
  const provider = new ethers.JsonRpcProvider(process.env.HARDHAT_RPC_URL || "http://blockchain:8545");
  const signer = await provider.getSigner(0);
  let contract;
  console.log("Spectrum keeper started; checking the local chain every five seconds.");
  for (;;) {
    try { contract = await getContract(provider, signer); await tick(contract, provider); }
    catch (error) { console.error("Keeper retry:", error.shortMessage || error.message); }
    await pause(5000);
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
