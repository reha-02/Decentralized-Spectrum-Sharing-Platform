const { expect } = require("chai");
const { ethers } = require("hardhat");

describe("SpectrumMarketplace", function () {
  async function setup() { const [owner, buyer, other] = await ethers.getSigners(); const c = await (await ethers.getContractFactory("SpectrumMarketplace")).deploy(); await c.waitForDeployment(); await c.registerSpectrum(1, 3500, 20, "Zone A"); return { c, owner, buyer, other }; }
  async function listing(c, buyer) { const now = (await ethers.provider.getBlock("latest")).timestamp; await c.listSpectrum(1, 100, now + 100, now + 200, now + 10000); await c.connect(buyer).placeBid(1, { value: 100 }); await ethers.provider.send("evm_setNextBlockTimestamp", [now + 101]); await ethers.provider.send("evm_mine"); await c.closeAuction(1); }
  it("registers owner and rejects unauthorized listing", async () => { const { c, owner, other } = await setup(); expect(await c.verifyOwnership(1)).eq(owner.address); await expect(c.connect(other).listSpectrum(1, 10, 9999999999, 9999999999, 99999999999)).revertedWith("not spectrum owner"); });
  it("rejects unauthorized spectrum claims until the administrator approves the account", async () => {
    const [admin, owner, attacker] = await ethers.getSigners();
    const c = await (await ethers.getContractFactory("SpectrumMarketplace")).deploy();
    await c.waitForDeployment();
    await expect(c.connect(attacker).registerSpectrum(7, 3500, 20, "Zone A")).revertedWith("owner not authorized");
    await expect(c.connect(attacker).setOwnerAuthorization(attacker.address, true)).revertedWith("not administrator");
    await c.setOwnerAuthorization(owner.address, true);
    await c.connect(owner).registerSpectrum(7, 3500, 20, "Zone A");
    expect(await c.verifyOwnership(7)).eq(owner.address);
    await expect(c.connect(attacker).registerSpectrum(7, 3500, 20, "Zone A")).revertedWith("owner not authorized");
    expect(await c.owner()).eq(admin.address);
  });
  it("selects highest bidder; owner cannot bid and closed auctions reject bids", async () => { const { c, owner, buyer, other } = await setup(); const now = (await ethers.provider.getBlock("latest")).timestamp; await c.listSpectrum(1, 100, now + 100, now + 200, now + 10000); await expect(c.connect(owner).placeBid(1, { value: 100 })).revertedWith("invalid bid"); await c.connect(buyer).placeBid(1, { value: 100 }); await c.connect(other).placeBid(1, { value: 150 }); await ethers.provider.send("evm_setNextBlockTimestamp", [now + 101]); await ethers.provider.send("evm_mine"); await c.closeAuction(1); expect((await c.listings(1)).highestBidder).eq(other.address); await expect(c.connect(buyer).placeBid(1, { value: 200 })).revertedWith("auction closed"); });
  it("escrows lease payment, rejects overlap only for same resource, releases once", async () => {
    const { c, owner, buyer, other } = await setup();
    await c.registerSpectrum(2, 3700, 10, "Zone B");
    await listing(c, buyer);
    const now = (await ethers.provider.getBlock("latest")).timestamp;
    await expect(c.connect(other).createLease(1, now + 500, now + 600)).revertedWith("not winning bidder or unexpected payment");
    await expect(c.connect(buyer).createLease(1, now + 500, now + 600, { value: 1 })).revertedWith("not winning bidder or unexpected payment");
    const balanceBeforeLease=await ethers.provider.getBalance(await c.getAddress());
    await c.connect(buyer).createLease(1, now + 500, now + 600);
    expect(await ethers.provider.getBalance(await c.getAddress())).eq(balanceBeforeLease);
    expect((await c.getLeaseDetails(1)).amount).eq(100);
    await expect(c.connect(buyer).createLease(1, now + 550, now + 650)).revertedWith("not winning bidder or unexpected payment");
    await c.listSpectrum(1, 100, now + 100, now + 200, now + 10000);
    await c.connect(other).placeBid(2, { value: 100 });
    await ethers.provider.send("evm_setNextBlockTimestamp", [now + 101]); await ethers.provider.send("evm_mine"); await c.closeAuction(2);
    await expect(c.connect(other).createLease(2, now + 550, now + 580)).revertedWith("unavailable or invalid period");
    await c.listSpectrum(2, 100, now + 200, now + 300, now + 10000); await c.connect(other).placeBid(3, { value: 100 });
    await ethers.provider.send("evm_setNextBlockTimestamp", [now + 201]); await ethers.provider.send("evm_mine"); await c.closeAuction(3);
    await c.connect(other).createLease(3, now + 550, now + 580);
    await expect(c.releasePayment(1)).revertedWith("cannot release");
    await ethers.provider.send("evm_setNextBlockTimestamp", [now + 601]); await ethers.provider.send("evm_mine"); await c.connect(other).releasePayment(1);
    await expect(c.releasePayment(1)).revertedWith("cannot release");
    await expect(c.connect(buyer).releasePayment(1)).revertedWith("cannot release");
    expect((await c.getLeaseDetails(1)).released).eq(true);
  });
  it("rejects an availability window ending before it starts", async () => { const { c } = await setup(); const now = (await ethers.provider.getBlock("latest")).timestamp; await expect(c.listSpectrum(1, 100, now + 100, now + 200, now + 199)).revertedWith("invalid auction or availability"); });
});
