import hashlib
import hmac
import os
import secrets
import json
from pathlib import Path
from datetime import datetime, timedelta, timezone

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from jose import JWTError, jwt
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import DateTime, Float, ForeignKey, String, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker
from eth_account import Account
from eth_account.messages import encode_defunct

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./spectrum.db")
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {})
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
APP_ENV = os.getenv("APP_ENV", "development").lower()
SECRET = os.getenv("JWT_SECRET", "local-demo-secret-change-before-deployment")
if APP_ENV == "production" and ("JWT_SECRET" not in os.environ or len(SECRET) < 32):
    raise RuntimeError("Set JWT_SECRET to a random value with at least 32 characters before deployment.")


def hash_password(raw: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", raw.encode(), salt.encode(), 240_000).hex()
    return f"{salt}${digest}"


def verify_password(raw: str, saved: str) -> bool:
    try:
        salt, digest = saved.split("$", 1)
        candidate = hashlib.pbkdf2_hmac("sha256", raw.encode(), salt.encode(), 240_000).hex()
        return hmac.compare_digest(candidate, digest)
    except ValueError:
        return False


def utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String, unique=True, index=True)
    password: Mapped[str] = mapped_column(String)
    role: Mapped[str] = mapped_column(String)
    wallet: Mapped[str] = mapped_column(String, default="")


class Listing(Base):
    __tablename__ = "listings"
    id: Mapped[int] = mapped_column(primary_key=True)
    owner: Mapped[str] = mapped_column(String)
    frequency: Mapped[float] = mapped_column(Float)
    bandwidth: Mapped[float] = mapped_column(Float)
    location: Mapped[str] = mapped_column(String)
    price: Mapped[float] = mapped_column(Float)
    available_from: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    available_to: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String, default="Open")


class Bid(Base):
    __tablename__ = "bids"
    id: Mapped[int] = mapped_column(primary_key=True)
    listing_id: Mapped[int] = mapped_column(ForeignKey("listings.id"), index=True)
    bidder: Mapped[str] = mapped_column(String)
    amount: Mapped[float] = mapped_column(Float)
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class Lease(Base):
    __tablename__ = "leases"
    id: Mapped[int] = mapped_column(primary_key=True)
    listing_id: Mapped[int] = mapped_column(ForeignKey("listings.id"), index=True)
    buyer: Mapped[str] = mapped_column(String)
    start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    amount: Mapped[float] = mapped_column(Float)


class WalletChallenge(Base):
    __tablename__ = "wallet_challenges"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    challenge: Mapped[str] = mapped_column(String, unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


def db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


class Register(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)
    role: str


class Login(BaseModel):
    email: EmailStr
    password: str


class ListingIn(BaseModel):
    frequency: float = Field(gt=0)
    bandwidth: float = Field(gt=0)
    location: str = Field(min_length=2, max_length=100)
    price: float = Field(gt=0)
    available_from: datetime
    available_to: datetime


class BidIn(BaseModel):
    amount: float = Field(gt=0)


class LeaseIn(BaseModel):
    listing_id: int
    start: datetime
    end: datetime
    amount: float = Field(gt=0)


class WalletLinkIn(BaseModel):
    challenge: str
    wallet: str = Field(pattern=r"^0x[0-9a-fA-F]{40}$")
    signature: str = Field(pattern=r"^0x[0-9a-fA-F]{130}$")


app = FastAPI(title="Spectrum Sharing API", version="1.1")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"], allow_methods=["*"], allow_headers=["*"])
Base.metadata.create_all(engine)


def seed():
    with SessionLocal() as session:
        for role, name in [("owner", "owner"), ("buyer", "buyer"), ("buyer", "buyer2"), ("owner", "owner2"), ("admin", "admin")]:
            email = f"{name}@demo.example.com"
            demo_user = session.query(User).filter_by(email=email).first()
            if not demo_user:
                session.add(User(email=email, password=hash_password("demo1234"), role=role))
            else:
                demo_user.role = role
                if not verify_password("demo1234", demo_user.password):
                    demo_user.password = hash_password("demo1234")
        if session.query(Listing).count() == 0:
            start = datetime.now(timezone.utc) + timedelta(hours=1)
            for index in range(10):
                owner_email = "owner@demo.example.com" if index < 5 else "owner2@demo.example.com"
                session.add(Listing(owner=owner_email, frequency=3.5 + (index % 5) * .2, bandwidth=10 + (index % 3) * 5, location=f"Zone {chr(65 + index % 4)}", price=35 + index * 5, available_from=start, available_to=start + timedelta(days=30), status="Open"))
        # Older local databases used placeholder wallet strings instead of demo owner emails.
        # Reassign only those known seed rows so the documented owner login has listings.
        seeded_rows = session.query(Listing).filter(Listing.owner.like("0xDEMO%")).order_by(Listing.id).all()
        for index, row in enumerate(seeded_rows):
            row.owner = "owner@demo.example.com" if index < 5 else "owner2@demo.example.com"
        session.commit()


if APP_ENV != "production":
    seed()


def current(authorization: str | None = Header(default=None), session: Session = Depends(db)) -> User:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Login required")
    try:
        data = jwt.decode(authorization[7:], SECRET, algorithms=["HS256"])
        user = session.get(User, int(data["sub"]))
    except (JWTError, ValueError, KeyError):
        user = None
    if not user:
        raise HTTPException(401, "Invalid session")
    return user


def listing_json(row: Listing, session: Session) -> dict:
    bids = session.query(Bid).filter_by(listing_id=row.id).all()
    return {"id": row.id, "owner": row.owner, "frequency": row.frequency, "bandwidth": row.bandwidth, "location": row.location,
            "price": row.price, "available_from": utc(row.available_from), "available_to": utc(row.available_to), "status": row.status,
            "bid_count": len(bids), "highest_bid": max((bid.amount for bid in bids), default=None)}


def lease_json(lease: Lease, listing: Listing) -> dict:
    start, end, now = utc(lease.start), utc(lease.end), datetime.now(timezone.utc)
    status = "Upcoming" if now < start else "Active" if now < end else "Expired"
    return {"id": lease.id, "listing_id": lease.listing_id, "buyer": lease.buyer, "owner": listing.owner,
            "start": start, "end": end, "amount": lease.amount, "status": status,
            "frequency": listing.frequency, "bandwidth": listing.bandwidth, "location": listing.location}


@app.get("/health")
def health():
    return {"status": "ok", "mode": "simulated resources"}


@app.get("/chain/config")
def chain_config():
    file = Path(os.getenv("CONTRACT_ADDRESS_FILE", "/shared/contract-address.json"))
    try:
        data = json.loads(file.read_text())
        return {"address": data.get("address", ""), "chain_id": data.get("chainId", "31337")}
    except (OSError, ValueError):
        return {"address": "", "chain_id": "31337"}


@app.post("/auth/register")
def register(data: Register, session: Session = Depends(db)):
    if data.role not in ("owner", "buyer"):
        raise HTTPException(400, "Role must be owner or buyer")
    if session.query(User).filter_by(email=data.email).first():
        raise HTTPException(409, "Email already registered")
    user = User(email=data.email, password=hash_password(data.password), role=data.role)
    session.add(user)
    session.commit()
    return {"id": user.id, "email": user.email, "role": user.role}


@app.post("/auth/login")
def login(data: Login, session: Session = Depends(db)):
    user = session.query(User).filter_by(email=data.email).first()
    if not user or not verify_password(data.password, user.password):
        raise HTTPException(401, "Email or password incorrect")
    access_token = jwt.encode({"sub": str(user.id), "exp": datetime.now(timezone.utc) + timedelta(hours=8)}, SECRET, algorithm="HS256")
    return {"access_token": access_token, "user": {"email": user.email, "role": user.role}}


@app.get("/me")
def me(user: User = Depends(current)):
    return {"email": user.email, "role": user.role, "wallet": user.wallet}


@app.post("/auth/wallet/challenge")
def wallet_challenge(user: User = Depends(current), session: Session = Depends(db)):
    challenge = f"Spectrum Sharing wallet link\nAccount: {user.email}\nNonce: {secrets.token_urlsafe(32)}"
    session.query(WalletChallenge).filter_by(user_id=user.id).delete()
    session.add(WalletChallenge(user_id=user.id, challenge=challenge, expires_at=datetime.now(timezone.utc) + timedelta(minutes=5)))
    session.commit()
    return {"challenge": challenge}


@app.post("/auth/wallet/link")
def link_wallet(data: WalletLinkIn, user: User = Depends(current), session: Session = Depends(db)):
    challenge = session.query(WalletChallenge).filter_by(user_id=user.id, challenge=data.challenge).first()
    if not challenge or utc(challenge.expires_at) <= datetime.now(timezone.utc):
        raise HTTPException(400, "Wallet verification expired. Request a new challenge.")
    try:
        recovered = Account.recover_message(encode_defunct(text=data.challenge), signature=data.signature)
    except Exception as error:
        raise HTTPException(400, "Wallet signature could not be verified.") from error
    wallet = data.wallet.lower()
    if recovered.lower() != wallet:
        raise HTTPException(400, "Signature does not match that wallet address.")
    claimed = session.query(User).filter(User.wallet == wallet, User.id != user.id).first()
    if claimed:
        raise HTTPException(409, "This wallet is already linked to another account.")
    user.wallet = wallet
    session.delete(challenge)
    session.commit()
    return {"email": user.email, "role": user.role, "wallet": user.wallet}


@app.get("/listings")
def listings(q: str = "", location: str = "", min_frequency: float = 0, max_frequency: float = 1e9,
             min_bandwidth: float = 0, max_bandwidth: float = 1e9, max_price: float = 1e9,
             available_after: datetime | None = None, available_before: datetime | None = None,
             status: str = "Open", session: Session = Depends(db)):
    query = session.query(Listing)
    if q:
        query = query.filter(Listing.frequency.cast(String).contains(q))
    if location:
        query = query.filter(Listing.location.ilike(f"%{location}%"))
    query = query.filter(Listing.frequency >= min_frequency, Listing.frequency <= max_frequency,
                         Listing.bandwidth >= min_bandwidth, Listing.bandwidth <= max_bandwidth, Listing.price <= max_price)
    if status:
        query = query.filter(Listing.status == status)
    query = query.filter(Listing.available_to >= datetime.now(timezone.utc))
    if available_after:
        query = query.filter(Listing.available_to >= available_after)
    if available_before:
        query = query.filter(Listing.available_from <= available_before)
    return [listing_json(row, session) for row in query.order_by(Listing.id).all()]


@app.post("/listings")
def create_listing(data: ListingIn, user: User = Depends(current), session: Session = Depends(db)):
    if user.role != "owner":
        raise HTTPException(403, "Owner role required")
    if utc(data.available_to) <= utc(data.available_from) or utc(data.available_from) <= datetime.now(timezone.utc):
        raise HTTPException(400, "Availability must start in the future and end after it")
    row = Listing(owner=user.wallet or user.email, **data.model_dump())
    session.add(row)
    session.commit()
    session.refresh(row)
    return listing_json(row, session)


@app.get("/listings/{listing_id}/bids")
def get_bids(listing_id: int, user: User = Depends(current), session: Session = Depends(db)):
    row = session.get(Listing, listing_id)
    if not row:
        raise HTTPException(404, "Listing not found")
    bids = session.query(Bid).filter_by(listing_id=listing_id).order_by(Bid.amount.desc(), Bid.created).all()
    return [{"id": bid.id, "bidder": bid.bidder, "amount": bid.amount, "created": utc(bid.created)} for bid in bids]


@app.post("/listings/{listing_id}/bids")
def bid(listing_id: int, data: BidIn, user: User = Depends(current), session: Session = Depends(db)):
    row = session.get(Listing, listing_id)
    if not row:
        raise HTTPException(404, "Listing not found")
    if user.role != "buyer":
        raise HTTPException(403, "Buyer role required")
    if not user.wallet:
        raise HTTPException(403, "Verify and link a wallet before bidding")
    if row.status != "Open" or utc(row.available_to) <= datetime.now(timezone.utc):
        raise HTTPException(409, "This offer is no longer active")
    if user.email.lower() == row.owner.lower() or (user.wallet and user.wallet.lower() == row.owner.lower()):
        raise HTTPException(403, "Spectrum owner cannot bid on their own resource")
    previous = session.query(Bid).filter_by(listing_id=listing_id).order_by(Bid.amount.desc()).first()
    minimum = max(row.price, previous.amount if previous else 0)
    if data.amount <= minimum:
        raise HTTPException(400, f"Bid must be greater than the current minimum ({minimum:g})")
    bid_row = Bid(listing_id=listing_id, bidder=user.email, amount=data.amount)
    session.add(bid_row)
    session.commit()
    return {"id": bid_row.id, "status": "recorded off-chain demo bid", "bidder": user.email, "amount": bid_row.amount}


@app.get("/leases")
def get_leases(user: User = Depends(current), session: Session = Depends(db)):
    query = session.query(Lease).join(Listing, Lease.listing_id == Listing.id)
    if user.role == "owner":
        query = query.filter(Listing.owner == (user.wallet or user.email))
    elif user.role == "buyer":
        query = query.filter(Lease.buyer == user.email)
    return [lease_json(lease, session.get(Listing, lease.listing_id)) for lease in query.order_by(Lease.start.desc()).all()]


@app.post("/leases")
def create_lease(data: LeaseIn, user: User = Depends(current), session: Session = Depends(db)):
    if user.role != "buyer":
        raise HTTPException(403, "Buyer role required")
    row = session.get(Listing, data.listing_id)
    if not row:
        raise HTTPException(400, "A valid listing_id is required")
    if utc(data.end) <= utc(data.start) or utc(data.start) <= datetime.now(timezone.utc):
        raise HTTPException(400, "Choose a future start and an end after the start")
    if utc(data.start) < utc(row.available_from) or utc(data.end) > utc(row.available_to):
        raise HTTPException(400, "Lease period must fit inside the listed availability window")
    conflict = session.query(Lease).filter(Lease.listing_id == row.id, Lease.start < data.end, Lease.end > data.start).first()
    if conflict:
        raise HTTPException(409, "This resource already has an overlapping lease")
    highest = session.query(Bid).filter_by(listing_id=row.id).order_by(Bid.amount.desc()).first()
    if not highest or highest.bidder != user.email or data.amount != highest.amount:
        raise HTTPException(403, "Only the current highest bidder can create this demo lease, using the winning bid amount")
    lease = Lease(listing_id=row.id, buyer=user.email, start=data.start, end=data.end, amount=data.amount)
    session.add(lease)
    session.commit()
    session.refresh(lease)
    return {**lease_json(lease, row), "mode": "simulated; not an on-chain lease"}


@app.get("/dashboard")
def dashboard(user: User = Depends(current), session: Session = Depends(db)):
    if user.role == "owner":
        rows = session.query(Listing).filter_by(owner=user.wallet or user.email).all()
        ids = [row.id for row in rows]
        bids = session.query(Bid).filter(Bid.listing_id.in_(ids)).all() if ids else []
        leases = session.query(Lease).filter(Lease.listing_id.in_(ids)).all() if ids else []
        return {"role": "owner", "listings": [listing_json(row, session) for row in rows], "bids": [{"listing_id": b.listing_id, "bidder": b.bidder, "amount": b.amount, "created": utc(b.created)} for b in bids], "leases": [lease_json(l, session.get(Listing, l.listing_id)) for l in leases], "earnings": sum(l.amount for l in leases)}
    bids = session.query(Bid).filter_by(bidder=user.email).order_by(Bid.created.desc()).all()
    leases = session.query(Lease).filter_by(buyer=user.email).all()
    return {"role": "buyer", "bids": [{"listing_id": b.listing_id, "amount": b.amount, "created": utc(b.created)} for b in bids], "leases": [lease_json(l, session.get(Listing, l.listing_id)) for l in leases], "available": session.query(Listing).filter_by(status="Open").count()}


@app.get("/analytics")
def analytics(session: Session = Depends(db)):
    listings = session.query(Listing).all()
    leases = session.query(Lease).all()
    bids = session.query(Bid).all()
    total_window = sum(max(0.0, (utc(row.available_to) - utc(row.available_from)).total_seconds()) for row in listings)
    leased_window = sum(max(0.0, (utc(lease.end) - utc(lease.start)).total_seconds()) for lease in leases)
    utilization = min(100.0, leased_window / total_window * 100) if total_window else 0.0
    per_buyer: dict[str, int] = {}
    for lease in leases:
        per_buyer[lease.buyer] = per_buyer.get(lease.buyer, 0) + 1
    counts = list(per_buyer.values())
    fairness = (sum(counts) ** 2 / (len(counts) * sum(n * n for n in counts))) if counts else 1.0
    return {"resources": len(listings), "available": sum(row.status == "Open" for row in listings), "bids": len(bids),
            "leases": len(leases), "successful_allocations": len(leases), "utilization_percent": round(utilization, 2),
            "revenue": round(sum(lease.amount for lease in leases), 2), "average_price": round(sum(row.price for row in listings) / len(listings), 2) if listings else 0,
            "fairness_index": round(fairness, 3), "by_location": [{"location": location, "resources": sum(row.location == location for row in listings), "bandwidth": sum(row.bandwidth for row in listings if row.location == location), "average_price": round(sum(row.price for row in listings if row.location == location) / sum(row.location == location for row in listings), 2)} for location in sorted({row.location for row in listings})], "simulated": True}


@app.get("/admin/overview")
def admin(user: User = Depends(current), session: Session = Depends(db)):
    if user.role != "admin":
        raise HTTPException(403, "Administrator role required")
    return {"users": session.query(User).count(), "listings": session.query(Listing).count(), "bids": session.query(Bid).count(), "leases": session.query(Lease).count()}
