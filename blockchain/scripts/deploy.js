const fs = require("node:fs");
async function main() {
  const c = await (await ethers.getContractFactory("SpectrumMarketplace")).deploy();
  await c.waitForDeployment();
  const address = await c.getAddress();
  const file = process.env.CONTRACT_ADDRESS_FILE || "/shared/contract-address.json";
  try { fs.writeFileSync(file, JSON.stringify({ address, chainId: (await ethers.provider.getNetwork()).chainId.toString() })); } catch (error) { if (process.env.CONTRACT_ADDRESS_FILE) throw error; }
  console.log("SpectrumMarketplace:", address);
}
main().catch(e => { console.error(e); process.exitCode = 1; });
