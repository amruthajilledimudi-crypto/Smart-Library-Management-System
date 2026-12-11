import os, uuid, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
os.environ['DATABASE_URL']='sqlite:///./data/test_library.db'
os.environ['SECRET_KEY']='test-secret-key-for-pytest-only'
from fastapi.testclient import TestClient
from app.main import app
import pytest

@pytest.fixture(scope='module')
def client():
    with TestClient(app) as c:
        yield c

@pytest.fixture(scope='module')
def admin_token(client):
    r=client.post('/api/auth/login',json={'email':'admin@smartlibrary.example.com','password':'Admin@12345'})
    assert r.status_code==200, r.text
    return r.json()['access_token']

@pytest.fixture(scope='module')
def member(client,admin_token):
    email=f'member-{uuid.uuid4().hex[:8]}@example.com'
    r=client.post('/api/auth/register',json={'name':'Test Member','email':email,'password':'MemberPass123','phone':'1234567890'})
    assert r.status_code==200, r.text
    users=client.get('/api/admin/users',headers={'Authorization':f'Bearer {admin_token}'}).json()
    user=next(x for x in users if x['email']==email)
    r=client.patch(f"/api/admin/users/{user['id']}/approve",headers={'Authorization':f'Bearer {admin_token}'})
    assert r.status_code==200, r.text
    login=client.post('/api/auth/login',json={'email':email,'password':'MemberPass123'})
    assert login.status_code==200, login.text
    return {'id':user['id'],'email':email,'token':login.json()['access_token']}
