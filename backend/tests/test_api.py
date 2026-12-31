from datetime import datetime, timedelta, timezone
from uuid import uuid4
from fastapi.testclient import TestClient
from app.main import app
from app.main import SessionLocal, User
from eth_account import Account
from eth_account.messages import encode_defunct

client = TestClient(app)
def test_demo_catalog_and_filters():
    assert len(client.get('/listings').json()) >= 5
    assert all(x['location']=='Zone B' for x in client.get('/listings?location=Zone B').json())
def test_login_and_roles():
    token=client.post('/auth/login',json={'email':'buyer@demo.example.com','password':'demo1234'}).json()['access_token']
    assert client.get('/me',headers={'Authorization':f'Bearer {token}'}).json()['role']=='buyer'
    assert client.post('/listings',headers={'Authorization':f'Bearer {token}'},json={'frequency':3.5,'bandwidth':20,'location':'Zone A','price':50,'available_from':'2027-01-01T00:00:00Z','available_to':'2027-01-02T00:00:00Z'}).status_code==403
def test_analytics(): assert client.get('/analytics').json()['resources']>=5

def test_owner_buyer_controls_bids_and_lease_conflicts():
    def token(email):
        return client.post('/auth/login',json={'email':email,'password':'demo1234'}).json()['access_token']
    owner_token=token('owner@demo.example.com')
    buyer_token=token('buyer@demo.example.com')
    with SessionLocal() as session:
        buyer=session.query(User).filter_by(email='buyer@demo.example.com').one()
        buyer.wallet=Account.create().address.lower()
        session.commit()
    listing_response=client.post('/listings',headers={'Authorization':f'Bearer {owner_token}'},json={'frequency':3.7,'bandwidth':25,'location':'Test zone','price':10,'available_from':(datetime.now(timezone.utc)+timedelta(days=1)).isoformat(),'available_to':(datetime.now(timezone.utc)+timedelta(days=40)).isoformat()})
    assert listing_response.status_code==200
    listing=listing_response.json()
    listing_id=listing['id']
    headers={'Authorization':f'Bearer {buyer_token}'}
    assert client.post(f'/listings/{listing_id}/bids',headers=headers,json={'amount':listing['price']+1,'bidder':'forged-user'}).status_code==200
    first=client.get(f'/listings/{listing_id}/bids',headers=headers).json()[0]
    assert first['bidder']=='buyer@demo.example.com'
    assert client.post(f'/listings/{listing_id}/bids',headers=headers,json={'amount':listing['price']+2}).status_code==200
    now=datetime.now(timezone.utc)
    lease={'listing_id':listing_id,'start':(now+timedelta(days=2)).isoformat(),'end':(now+timedelta(days=3)).isoformat(),'amount':listing['price']+2}
    assert client.post('/leases',headers={'Authorization':f'Bearer {owner_token}'},json=lease).status_code==403
    assert client.post('/leases',headers=headers,json=lease).status_code==200
    assert client.post('/leases',headers=headers,json={**lease,'start':(now+timedelta(days=2,hours=1)).isoformat(),'end':(now+timedelta(days=3,hours=1)).isoformat()}).status_code==409
    assert client.get('/leases',headers=headers).json()[0]['status']=='Upcoming'

def test_registration_and_marketplace_filter_validation():
    response=client.post('/auth/register',json={'email':f'{uuid4()}@example.com','password':'long-demo-password','role':'buyer'})
    assert response.status_code==200
    rows=client.get('/listings?min_frequency=3.8&min_bandwidth=15&max_price=100').json()
    assert all(row['frequency']>=3.8 and row['bandwidth']>=15 and row['price']<=100 for row in rows)

def test_security_lab_replay_attack_cannot_reuse_wallet_proof_or_claim_linked_wallet():
    token=client.post('/auth/login',json={'email':'buyer@demo.example.com','password':'demo1234'}).json()['access_token']
    headers={'Authorization':f'Bearer {token}'}
    wallet=Account.create()
    challenge=client.post('/auth/wallet/challenge',headers=headers).json()['challenge']
    signature='0x'+Account.sign_message(encode_defunct(text=challenge),wallet.key).signature.hex()
    linked=client.post('/auth/wallet/link',headers=headers,json={'challenge':challenge,'wallet':wallet.address,'signature':signature})
    assert linked.status_code==200 and linked.json()['wallet']==wallet.address.lower()
    replay=client.post('/auth/wallet/link',headers=headers,json={'challenge':challenge,'wallet':wallet.address,'signature':signature})
    assert replay.status_code==400
    owner_token=client.post('/auth/login',json={'email':'owner@demo.example.com','password':'demo1234'}).json()['access_token']
    owner_headers={'Authorization':f'Bearer {owner_token}'}
    owner_challenge=client.post('/auth/wallet/challenge',headers=owner_headers).json()['challenge']
    owner_signature='0x'+Account.sign_message(encode_defunct(text=owner_challenge),wallet.key).signature.hex()
    duplicate=client.post('/auth/wallet/link',headers=owner_headers,json={'challenge':owner_challenge,'wallet':wallet.address,'signature':owner_signature})
    assert duplicate.status_code==409

def test_bidding_requires_verified_wallet():
    token=client.post('/auth/login',json={'email':'buyer2@demo.example.com','password':'demo1234'}).json()['access_token']
    rows=client.get('/listings').json()
    response=client.post(f"/listings/{rows[0]['id']}/bids",headers={'Authorization':f'Bearer {token}'},json={'amount':rows[0]['price']+1})
    assert response.status_code==403 and 'link a wallet' in response.json()['detail']
