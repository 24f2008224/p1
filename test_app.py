import pytest
from unittest.mock import patch, MagicMock
from app import app
import requests

class MockResponse:
    def __init__(self, status_code):
        self.status_code = status_code

@pytest.fixture
def client():
    app.config['TESTING'] = True
    with app.test_client() as client:
        yield client

@patch.dict('os.environ', {'SECRET': 'my-super-secret-key'})
@patch('app.requests.get', return_value=MockResponse(200))
def test_handle_request_success_round1(mock_get, client, mocker):
    """Test the happy path for a round 1 request."""
    mocker.patch('app.create_or_update_repo', return_value=('http://repo.url', 'sha123', 'http://pages.url'))
    mocker.patch('app.notify_evaluation', return_value=True)
    
    response = client.post('/api-endpoint', json={
        "email": "student@example.com",
        "secret": "my-super-secret-key",
        "task": "test-task",
        "round": 1,
        "nonce": "abc-123",
        "brief": "Create a test app.",
        "evaluation_url": "http://example.com/evaluate"
    })
    
    assert response.status_code == 200
    assert response.json['status'] == 'success'
    assert response.json['repo_url'] == 'http://repo.url'

@patch.dict('os.environ', {'SECRET': 'my-super-secret-key'})
def test_handle_request_success_round2(client, mocker):
    """Test the happy path for a round 2 request."""
    mocker.patch('app.create_or_update_repo', return_value=('http://repo.url', 'sha123', 'http://pages.url'))
    mocker.patch('app.notify_evaluation', return_value=True)
    
    response = client.post('/api-endpoint', json={
        "email": "student@example.com",
        "secret": "my-super-secret-key",
        "task": "test-task",
        "round": 2,
        "nonce": "abc-123",
        "brief": "Update the test app.",
        "evaluation_url": "http://example.com/evaluate",
        "attachments": [{ "name": "sample.png", "url": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=" }]
    })
    
    assert response.status_code == 200
    assert response.json['status'] == 'success'
    assert response.json['repo_url'] == 'http://repo.url'

def test_handle_request_missing_secret(client):
    """Test that a request with a missing secret is rejected."""
    response = client.post('/api-endpoint', json={
        "email": "student@example.com",
        "task": "test-task",
        "round": 1,
        "nonce": "abc-123",
        "brief": "Create a test app.",
        "evaluation_url": "http://example.com/evaluate"
    })
    
    assert response.status_code == 400
    assert response.json['error'] == 'Missing required fields'

@patch.dict('os.environ', {'SECRET': 'my-super-secret-key'})
def test_handle_request_invalid_secret(client):
    """Test that a request with an invalid secret is rejected."""
    response = client.post('/api-endpoint', json={
        "email": "student@example.com",
        "secret": "wrong-secret",
        "task": "test-task",
        "round": 1,
        "nonce": "abc-123",
        "brief": "Create a test app.",
        "evaluation_url": "http://example.com/evaluate"
    })
    
    assert response.status_code == 401
    assert response.json['error'] == 'Invalid secret'
