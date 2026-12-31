// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

contract SpectrumMarketplace {
    struct Spectrum { address owner; uint64 frequencyMHz; uint32 bandwidthMHz; string location; bool registered; }
    struct Listing { uint256 spectrumId; uint256 minBid; uint64 auctionEnd; bool active; address highestBidder; uint256 highestBid; bool closed; uint64 availableFrom; uint64 availableTo; }
    struct Lease { uint256 spectrumId; address owner; address buyer; uint64 start; uint64 end; uint256 amount; bool active; bool released; }
    uint256 public nextListingId = 1;
    uint256 public nextLeaseId = 1;
    address public owner;
    mapping(address => bool) public authorizedOwners;
    mapping(uint256 => Spectrum) private spectra;
    mapping(uint256 => Listing) public listings;
    mapping(uint256 => Lease) public leases;
    mapping(uint256 => uint256[]) private spectrumLeases;
    mapping(uint256 => uint256) public winningListing;
    mapping(uint256 => bool) public listingConsumed;
    uint256 private lockState = 1;
    modifier nonReentrant() { require(lockState == 1, "reentrant call"); lockState = 2; _; lockState = 1; }
    event SpectrumRegistered(uint256 indexed id, address indexed owner);
    event SpectrumListed(uint256 indexed listingId, uint256 indexed spectrumId);
    event BidPlaced(uint256 indexed listingId, address indexed bidder, uint256 amount);
    event AuctionClosed(uint256 indexed listingId, address winner, uint256 amount);
    event LeaseCreated(uint256 indexed leaseId, uint256 indexed spectrumId, address buyer);
    event PaymentReleased(uint256 indexed leaseId, address owner, uint256 amount);
    event LeaseCancelled(uint256 indexed leaseId, uint256 refund);
    event OwnerAuthorizationUpdated(address indexed account, bool authorized);

    constructor() {
        owner = msg.sender;
        authorizedOwners[msg.sender] = true;
    }

    function contractVersion() external pure returns (uint256) { return 3; }

    function setOwnerAuthorization(address account, bool authorized) external {
        require(msg.sender == owner, "not administrator");
        require(account != address(0), "invalid account");
        authorizedOwners[account] = authorized;
        emit OwnerAuthorizationUpdated(account, authorized);
    }

    function registerSpectrum(uint256 id, uint64 frequencyMHz, uint32 bandwidthMHz, string calldata location) external {
        require(authorizedOwners[msg.sender], "owner not authorized");
        require(id != 0 && !spectra[id].registered, "invalid or duplicate spectrum");
        require(frequencyMHz > 0 && bandwidthMHz > 0 && bytes(location).length > 0, "invalid details");
        spectra[id] = Spectrum(msg.sender, frequencyMHz, bandwidthMHz, location, true);
        emit SpectrumRegistered(id, msg.sender);
    }
    function listSpectrum(uint256 spectrumId, uint256 minimumBid, uint64 auctionEnd, uint64 availableFrom, uint64 availableTo) external returns (uint256 id) {
        Spectrum storage s = spectra[spectrumId];
        require(s.registered && s.owner == msg.sender, "not spectrum owner");
        require(minimumBid > 0 && auctionEnd > block.timestamp && availableFrom > auctionEnd && availableTo > availableFrom, "invalid auction or availability");
        id = nextListingId++;
        listings[id] = Listing(spectrumId, minimumBid, auctionEnd, true, address(0), 0, false, availableFrom, availableTo);
        emit SpectrumListed(id, spectrumId);
    }
    function updateListing(uint256 id, uint256 minimumBid, uint64 auctionEnd) external {
        Listing storage l = listings[id];
        require(l.active && !l.closed && spectra[l.spectrumId].owner == msg.sender, "cannot update listing");
        require(l.highestBidder == address(0) && minimumBid > 0 && auctionEnd > block.timestamp, "invalid update");
        l.minBid = minimumBid; l.auctionEnd = auctionEnd;
    }
    function deactivateListing(uint256 id) external {
        Listing storage l = listings[id];
        require(l.active && !l.closed && spectra[l.spectrumId].owner == msg.sender, "cannot deactivate listing");
        require(l.highestBidder == address(0), "bids already placed"); l.active = false;
    }
    function verifyOwnership(uint256 id) external view returns (address) { require(spectra[id].registered, "unknown spectrum"); return spectra[id].owner; }
    function getSpectrumDetails(uint256 id) external view returns (address owner, uint64 frequencyMHz, uint32 bandwidthMHz, string memory location, bool registered) {
        Spectrum memory s = spectra[id]; return (s.owner, s.frequencyMHz, s.bandwidthMHz, s.location, s.registered);
    }
    function placeBid(uint256 id) external payable nonReentrant {
        Listing storage l = listings[id];
        require(l.active && !l.closed && block.timestamp < l.auctionEnd, "auction closed");
        require(msg.sender != spectra[l.spectrumId].owner && msg.value >= l.minBid && msg.value > l.highestBid, "invalid bid");
        address old = l.highestBidder; uint256 refund = l.highestBid;
        l.highestBidder = msg.sender; l.highestBid = msg.value;
        if (old != address(0)) { (bool ok,) = payable(old).call{value: refund}(""); require(ok, "refund failed"); }
        emit BidPlaced(id, msg.sender, msg.value);
    }
    function closeAuction(uint256 id) external {
        Listing storage l = listings[id]; require(l.active && !l.closed && block.timestamp >= l.auctionEnd, "not closable");
        l.closed = true; if (l.highestBidder != address(0)) winningListing[l.spectrumId] = id;
        emit AuctionClosed(id, l.highestBidder, l.highestBid);
    }
    function checkAvailability(uint256 spectrumId, uint64 start, uint64 end) public view returns (bool) {
        if (start <= block.timestamp || end <= start) return false;
        uint256[] storage ids = spectrumLeases[spectrumId];
        for (uint256 i; i < ids.length; ++i) { Lease storage x = leases[ids[i]]; if (x.active && start < x.end && end > x.start) return false; }
        return true;
    }
    function createLease(uint256 listingId, uint64 start, uint64 end) external payable returns (uint256 id) {
        Listing storage l = listings[listingId]; require(l.closed && !listingConsumed[listingId] && l.highestBidder == msg.sender && l.highestBid > 0 && msg.value == 0, "not winning bidder or unexpected payment");
        require(start >= l.availableFrom && end <= l.availableTo && checkAvailability(l.spectrumId, start, end), "unavailable or invalid period");
        listingConsumed[listingId] = true;
        id = nextLeaseId++; leases[id] = Lease(l.spectrumId, spectra[l.spectrumId].owner, msg.sender, start, end, l.highestBid, true, false);
        spectrumLeases[l.spectrumId].push(id); emit LeaseCreated(id, l.spectrumId, msg.sender);
    }
    function getLeaseDetails(uint256 id) external view returns (Lease memory) { return leases[id]; }
    function endLease(uint256 id) external { Lease storage x = leases[id]; require(x.active && (msg.sender == x.owner || msg.sender == x.buyer) && block.timestamp >= x.end, "cannot end lease"); x.active = false; }
    function expireLease(uint256 id) external { Lease storage x = leases[id]; require(x.active && block.timestamp >= x.end, "not expired"); x.active = false; }
    function releasePayment(uint256 id) external nonReentrant {
        Lease storage x = leases[id]; require(!x.released && block.timestamp >= x.end, "cannot release");
        x.released = true; x.active = false; (bool ok,) = payable(x.owner).call{value:x.amount}(""); require(ok, "transfer failed"); emit PaymentReleased(id, x.owner, x.amount);
    }
    function cancelLease(uint256 id) external nonReentrant {
        Lease storage x = leases[id]; require(msg.sender == x.owner && x.active && block.timestamp < x.start && !x.released, "cannot cancel");
        x.active = false; x.released = true; (bool ok,) = payable(x.buyer).call{value:x.amount}(""); require(ok, "refund failed"); emit LeaseCancelled(id, x.amount);
    }
}
