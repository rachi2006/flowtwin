def test_demo_access_starts_temporary_sample_session(client, app):
    app.config['DEMO_MODE_ENABLED'] = True

    login_page = client.get('/auth/login')
    assert login_page.status_code == 200
    assert b'Try the sample store' in login_page.data

    response = client.post('/auth/demo')
    assert response.status_code == 302
    assert response.headers['Location'].endswith('/dashboard/')

    with client.session_transaction() as session:
        assert session['_user_id'] == 'demo-user'

    dashboard = client.get('/dashboard/')
    assert dashboard.status_code == 200
    assert b'Demo Mode' in dashboard.data


def test_demo_access_is_hidden_and_rejected_when_disabled(client, app):
    app.config['DEMO_MODE_ENABLED'] = False

    login_page = client.get('/auth/login')
    assert b'Try the sample store' not in login_page.data

    response = client.post('/auth/demo', follow_redirects=True)
    assert response.status_code == 200
    assert b'Demo access is disabled' in response.data

    with client.session_transaction() as session:
        assert '_user_id' not in session
