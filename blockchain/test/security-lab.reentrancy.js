const { expect } = require("chai");
const { ethers } = require("hardhat");

describe("Security lab: reentrancy", function () {
  it("shows the vulnerable escrow losing its full balance to a recursive withdrawal", async function () {
    const [victim, attacker] = await ethers.getSigners();
    const escrow = await (await ethers.getContractFactory("VulnerableEscrow")).deploy();
    const exploit = await (await ethers.getContractFactory("ReentrancyExploit")).deploy(await escrow.getAddress());
    await escrow.connect(victim).deposit({ value: ethers.parseEther("5") });
    await exploit.connect(attacker).attack({ value: ethers.parseEther("1") });

    expect(await ethers.provider.getBalance(await escrow.getAddress())).eq(0n);
    expect(await ethers.provider.getBalance(await exploit.getAddress())).eq(ethers.parseEther("6"));
  });

  it("blocks the same reentry attempt against SpectrumMarketplace escrow", async function () {
    const [admin, buyer] = await ethers.getSigners();
    const market = await (await ethers.getContractFactory("SpectrumMarketplace")).deploy();
    const probe = await (await ethers.getContractFactory("MarketplaceReentrancyProbe")).deploy(await market.getAddress());
    await market.setOwnerAuthorization(await probe.getAddress(), true);

    const now = (await ethers.provider.getBlock("latest")).timestamp;
    const auctionEnd = now + 100;
    const availableFrom = now + 200;
    const leaseEnd = now + 300;
    await probe.registerAndList(1, auctionEnd, availableFrom, now + 1000);
    await market.connect(buyer).placeBid(1, { value: ethers.parseEther("1") });
    await ethers.provider.send("evm_setNextBlockTimestamp", [auctionEnd + 1]);
    await ethers.provider.send("evm_mine");
    await market.closeAuction(1);
    await market.connect(buyer).createLease(1, availableFrom, leaseEnd);
    await ethers.provider.send("evm_setNextBlockTimestamp", [leaseEnd + 1]);
    await ethers.provider.send("evm_mine");

    await probe.attackRelease(1);
    expect(await probe.reentryRejected()).eq(true);
    expect(await ethers.provider.getBalance(await market.getAddress())).eq(0n);
    expect(await ethers.provider.getBalance(await probe.getAddress())).eq(ethers.parseEther("1"));
    expect((await market.getLeaseDetails(1)).released).eq(true);
    await expect(market.connect(admin).releasePayment(1)).revertedWith("cannot release");
  });
});
