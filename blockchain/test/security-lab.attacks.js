const { expect } = require("chai");
const { ethers } = require("hardhat");

describe("Security lab: unauthorized access and auction manipulation", function () {
  it("blocks an unapproved wallet from claiming spectrum or authorizing itself", async function () {
    const [admin, attacker] = await ethers.getSigners();
    const market = await (await ethers.getContractFactory("SpectrumMarketplace")).deploy();
    await market.waitForDeployment();

    await expect(market.connect(attacker).registerSpectrum(1, 3500, 20, "Zone A"))
      .revertedWith("owner not authorized");
    await expect(market.connect(attacker).setOwnerAuthorization(attacker.address, true))
      .revertedWith("not administrator");
    expect(await market.owner()).eq(admin.address);
    expect(await market.authorizedOwners(attacker.address)).eq(false);
  });

  it("blocks owner self-bids, below-minimum bids, and bids after the deadline", async function () {
    const [owner, buyer, attacker] = await ethers.getSigners();
    const market = await (await ethers.getContractFactory("SpectrumMarketplace")).deploy();
    await market.waitForDeployment();
    await market.registerSpectrum(1, 3500, 20, "Zone A");
    const now = (await ethers.provider.getBlock("latest")).timestamp;
    const deadline = now + 100;
    await market.listSpectrum(1, 100, deadline, deadline + 100, deadline + 1000);

    await expect(market.connect(owner).placeBid(1, { value: 100 })).revertedWith("invalid bid");
    await expect(market.connect(attacker).placeBid(1, { value: 99 })).revertedWith("invalid bid");
    await market.connect(buyer).placeBid(1, { value: 100 });
    await ethers.provider.send("evm_setNextBlockTimestamp", [deadline + 1]);
    await ethers.provider.send("evm_mine");
    await expect(market.connect(attacker).placeBid(1, { value: 200 })).revertedWith("auction closed");

    expect((await market.listings(1)).highestBidder).eq(buyer.address);
    expect((await market.listings(1)).highestBid).eq(100n);
  });
});
