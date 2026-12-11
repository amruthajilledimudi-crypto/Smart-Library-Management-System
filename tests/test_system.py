def auth(token):
    return {'Authorization':f'Bearer {token}'}

def test_public_pages(client):
    for path in ['/','/about','/contact','/books','/admin/login','/user/login','/register','/health']:
        assert client.get(path).status_code==200

def test_api_docs(client):
    assert client.get('/docs').status_code==200

def test_role_separation(client,admin_token,member):
    assert client.get('/api/admin/dashboard',headers=auth(member['token'])).status_code==403
    assert client.get('/api/user/dashboard',headers=auth(admin_token)).status_code==403
    assert client.get('/api/admin/dashboard',headers=auth(admin_token)).status_code==200

def test_member_registration_approval(client,admin_token):
    import uuid
    email=f'pending-{uuid.uuid4().hex[:8]}@example.com'
    assert client.post('/api/auth/register',json={'name':'Pending Member','email':email,'password':'MemberPass123'}).status_code==200
    assert client.post('/api/auth/login',json={'email':email,'password':'MemberPass123'}).status_code==403

def test_catalogue_and_purchase_link(client):
    r=client.get('/api/books')
    assert r.status_code==200 and r.json()
    assert 'purchase_url' in r.json()[0]

def test_member_private_data_is_scoped(client,member):
    r=client.get('/api/users/me',headers=auth(member['token']))
    assert r.status_code==200 and r.json()['email']==member['email']
    assert client.get('/api/users/me/fines',headers=auth(member['token'])).status_code==200

def test_wishlist_and_review(client,member):
    book=client.get('/api/books').json()[0]
    h=auth(member['token'])
    assert client.post(f"/api/wishlist/{book['id']}",headers=h).status_code==200
    assert any(x['book_id']==book['id'] for x in client.get('/api/wishlist',headers=h).json())
    assert client.post(f"/api/reviews/{book['id']}",headers=h,json={'rating':5,'body':'A useful test review'}).status_code==200
    reviews=client.get(f"/api/reviews/{book['id']}").json()
    own=next(x for x in reviews if x['user_id']==member['id'])
    assert client.put(f"/api/reviews/{own['id']}",headers=h,json={'rating':4,'body':'Updated review'}).status_code==200
    assert client.delete(f"/api/reviews/{own['id']}",headers=h).status_code==200

def test_contact_enquiry(client):
    r=client.post('/api/contact',json={'name':'Website Visitor','email':'visitor@example.com','message':'Please tell me the library opening hours.'})
    assert r.status_code==200

def test_member_cannot_read_other_member_records(client,member):
    assert client.get('/api/admin/users',headers=auth(member['token'])).status_code==403

def test_logout_revokes_token(client):
    import uuid
    email=f'logout-{uuid.uuid4().hex[:8]}@example.com'
    client.post('/api/auth/register',json={'name':'Logout Tester','email':email,'password':'MemberPass123'})
    # Admin approves newly created account.
    admin=client.post('/api/auth/login',json={'email':'admin@smartlibrary.example.com','password':'Admin@12345'}).json()['access_token']
    users=client.get('/api/admin/users',headers=auth(admin)).json(); u=next(x for x in users if x['email']==email)
    client.patch(f"/api/admin/users/{u['id']}/approve",headers=auth(admin))
    token=client.post('/api/auth/login',json={'email':email,'password':'MemberPass123'}).json()['access_token']
    assert client.post('/api/auth/logout',headers=auth(token)).status_code==200
    assert client.get('/api/auth/me',headers=auth(token)).status_code==401

def test_book_issue_return_and_qr(client,admin_token,member):
    import uuid
    h_admin=auth(admin_token); h_member=auth(member['token'])
    created=client.post('/api/admin/books',headers=h_admin,json={
        'title':'Test Circulation Book','author':'Test Author','isbn':'979'+uuid.uuid4().hex[:10],
        'publisher':'Test Press','year':2025,'description':'Circulation test',
        'price':100,'purchase_url':'https://example.com/book','copies':2,'featured':False
    })
    assert created.status_code==200,created.text
    book_id=created.json()['id']
    request=client.post(f'/api/loans?book_id={book_id}',headers=h_member)
    assert request.status_code==200,request.text
    loan_id=request.json()['loan_id']
    issued=client.post(f'/api/admin/loans/{loan_id}/issue',headers=h_admin)
    assert issued.status_code==200,issued.text
    mine=client.get('/api/loans/my',headers=h_member).json()
    assert next(x for x in mine if x['id']==loan_id)['status']=='issued'
    copies=client.get(f'/api/admin/copies?book_id={book_id}',headers=h_admin).json()
    qr=client.get(copies[0]['qr_url'],headers=h_admin)
    assert qr.status_code==200 and qr.headers['content-type']=='image/png'
    returned=client.post(f'/api/admin/loans/{loan_id}/return?condition=good',headers=h_admin)
    assert returned.status_code==200,returned.text

def test_reservation_queue_and_claim(client,admin_token,member):
    import uuid
    h_admin=auth(admin_token); first=auth(member['token'])
    created=client.post('/api/admin/books',headers=h_admin,json={
        'title':'Queue Workflow Book','author':'Queue Author','isbn':'978'+uuid.uuid4().hex[:10],
        'year':2025,'copies':1,'featured':False
    })
    assert created.status_code==200,created.text
    book_id=created.json()['id']
    loan=client.post(f'/api/loans?book_id={book_id}',headers=first).json()['loan_id']
    assert client.post(f'/api/admin/loans/{loan}/issue',headers=h_admin).status_code==200
    email=f'queue-{uuid.uuid4().hex[:8]}@example.com'
    assert client.post('/api/auth/register',json={'name':'Queue Member','email':email,'password':'MemberPass123'}).status_code==200
    user=next(x for x in client.get('/api/admin/users',headers=h_admin).json() if x['email']==email)
    assert client.patch(f"/api/admin/users/{user['id']}/approve",headers=h_admin).status_code==200
    second_token=client.post('/api/auth/login',json={'email':email,'password':'MemberPass123'}).json()['access_token']
    second=auth(second_token)
    reservation=client.post(f'/api/reservations?book_id={book_id}',headers=second)
    assert reservation.status_code==200,reservation.text
    rid=reservation.json()['reservation_id']
    assert client.post(f'/api/admin/loans/{loan}/return?condition=good',headers=h_admin).status_code==200
    mine=client.get('/api/reservations/my',headers=second).json()
    assert next(x for x in mine if x['id']==rid)['status']=='ready'
    claimed=client.post(f'/api/reservations/{rid}/claim',headers=second)
    assert claimed.status_code==200,claimed.text


def test_profile_preferences_and_reading_goals(client,member):
    h=auth(member['token'])
    assert client.put('/api/users/me/preferences',headers=h,json={
        'email_notifications':False,'in_app_notifications':True,'theme':'dark','preferred_categories':[]
    }).status_code==200
    assert client.get('/api/users/me/preferences',headers=h).json()['theme']=='dark'
    assert client.put('/api/reading-goals/periods',headers=h,json={'year':2026,'month':12,'target':3}).status_code==200
    assert client.get('/api/reading-goals/periods',headers=h).status_code==200
    assert client.get('/api/reading/stats',headers=h).status_code==200

def test_admin_analytics_inventory_and_settings(client,admin_token):
    h=auth(admin_token)
    assert client.get('/api/admin/dashboard',headers=h).status_code==200
    assert client.get('/api/admin/analytics/monthly',headers=h).status_code==200
    assert client.get('/api/admin/analytics/categories',headers=h).status_code==200
    assert client.get('/api/admin/analytics/users',headers=h).status_code==200
    assert client.get('/api/admin/reports/least-borrowed',headers=h).status_code==200
    assert client.get('/api/admin/reports/popular-categories',headers=h).status_code==200
    assert client.get('/api/admin/inventory-alerts',headers=h).status_code==200
    assert client.get('/api/admin/returns/damaged-lost',headers=h).status_code==200
    assert client.get('/api/admin/review-reports',headers=h).status_code==200
    assert client.get('/api/admin/contact-enquiries',headers=h).status_code==200
    current=client.get('/api/admin/settings/all',headers=h).json()
    payload={
        'library_name':'Smart Library Test','fine_per_day':5,'default_loan_days':14,
        'max_active_loans':3,'reservation_expiry_days':3,'inventory_alert_threshold':2,
        'replacement_charge':250,'library_address':'Test Street','library_phone':'1234567890',
        'library_email':'library@example.com','opening_hours':'Mon-Fri 9-5'
    }
    assert client.put('/api/admin/settings/all',headers=h,json=payload).status_code==200
    assert client.get('/api/admin/settings/all',headers=h).json()['replacement_charge']==250
